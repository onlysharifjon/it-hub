"""Meta Page leadgen webhook and retry worker. No Graph calls in the HTTP handler."""
import hashlib
import hmac
import json
import logging
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from . import branching, facebook_leads, models, schemas
from .database import SessionLocal, get_db
from .models import MetaLeadEvent as Event

router = APIRouter(tags=["facebook-leads"])
log = logging.getLogger("meta_leads")
PATH = "/leads/facebook"


def _now():
    # CRM DateTime columns store naive UTC.
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _id(value):
    return str(value) if re.fullmatch(r"[0-9]{1,32}", str(value)) else None


def _page():
    page = _id(os.getenv("META_PAGE_ID"))
    if not page:
        raise HTTPException(503, "Meta Page is not configured")
    return page


def _routes():
    # A single Page can advertise multiple branches. Never guess from the
    # campaign name or send unrecognised forms to the default branch.
    try:
        routes = json.loads(os.getenv("META_FORM_BRANCHES", "{}"))
    except ValueError:
        raise LeadError("routing_config") from None
    if not isinstance(routes, dict) or not routes or not all(
        _id(form) and type(branch) is int and 0 < branch < 2**31
        for form, branch in routes.items()
    ):
        raise LeadError("routing_config")
    return routes


@router.get(PATH, response_class=PlainTextResponse)
def verify(request: Request):
    params = request.query_params
    token = os.getenv("META_VERIFY_TOKEN", "")
    supplied = params.get("hub.verify_token", "")
    challenge = params.get("hub.challenge", "")
    if (not token or not hmac.compare_digest(token.encode(), supplied.encode())
            or params.get("hub.mode") != "subscribe" or not challenge):
        raise HTTPException(403, "Verification failed")
    return PlainTextResponse(challenge, headers={"Cache-Control": "no-store"})


def _events(payload, page):
    if not isinstance(payload, dict) or payload.get("object") != "page" or not isinstance(payload.get("entry"), list):
        raise ValueError
    for entry in payload["entry"]:
        for change in entry.get("changes", []):
            if change.get("field") != "leadgen":
                continue
            value = change["value"]
            entry_id = _id(entry["id"])
            if not entry_id or _id(value.get("page_id", entry_id)) != entry_id:
                raise ValueError
            if entry_id != page:
                log.warning("Ignoring a leadgen event for another Page")
                continue
            lead_id = _id(value["leadgen_id"])
            if not lead_id:
                raise ValueError
            yield dict(leadgen_id=lead_id, page_id=page,
                       form_id=_id(value.get("form_id")), ad_id=_id(value.get("ad_id")),
                       next_attempt=_now())


def _store_events(db, events):
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
    ordered = sorted(events, key=lambda x: x["leadgen_id"])
    if not ordered:
        return 0
    stmt = insert(Event).values(ordered).on_conflict_do_nothing(index_elements=["leadgen_id"])
    return db.execute(stmt).rowcount


def _enqueue(db, body):
    page = _page()
    try:
        events = list(_events(json.loads(body), page))
    except (ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(400, "Invalid Page event") from None
    if not events:
        return {"status": "ok"}
    try:
        _store_events(db, events)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        log.error("Failed to persist Meta webhook batch")
        raise HTTPException(503, "Inbox unavailable") from None
    return {"status": "ok"}


@router.post(PATH)
async def receive(request: Request, db: Session = Depends(get_db)):
    signature = request.headers.get("X-Hub-Signature-256")
    if signature is None:
        # Only the original, separately authenticated Make contract accepts flat fields.
        facebook_leads._require_webhook_token(request.headers.get("X-Webhook-Token"))
        try:
            data = await request.json()
            if not isinstance(data, dict) or "entry" in data or "object" in data:
                raise ValueError
            payload = schemas.FacebookLeadIn.parse_obj(data)
        except ValueError:
            raise HTTPException(422, "Invalid legacy payload") from None
        return await run_in_threadpool(facebook_leads.receive_facebook_lead, payload, db)

    secret = os.getenv("META_APP_SECRET", "")
    if not secret:
        raise HTTPException(503, "Meta webhook disabled")
    body = await request.body()
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature.encode(), expected.encode()):
        raise HTTPException(403, "Invalid signature")
    return await run_in_threadpool(_enqueue, db, body)


class LeadError(Exception):
    """Only fixed diagnostic labels may be persisted or logged."""


def _graph(path, params):
    token = os.getenv("META_PAGE_ACCESS_TOKEN", "")
    version = os.getenv("META_GRAPH_VERSION", "v27.0")
    if not token or not re.fullmatch(r"v[0-9]{1,2}\.[0-9]", version) or not re.fullmatch(r"me|[0-9]{1,32}(?:/leads)?", path):
        raise LeadError("graph_config")
    try:
        response = httpx.get(
            f"https://graph.facebook.com/{version}/{path}",
            headers={"Authorization": f"Bearer {token}"},
            params=params,
            timeout=10.0, follow_redirects=False,
        )
        if response.status_code != 200:
            raise LeadError(f"graph_http_{response.status_code}")
        data = response.json()
    except (httpx.HTTPError, ValueError):
        raise LeadError("graph_transport") from None
    if not isinstance(data, dict) or "error" in data:
        raise LeadError("invalid_graph_response")
    return data


def _fetch(lead_id):
    if not _id(lead_id):
        raise LeadError("invalid_graph_lead")
    data = _graph(lead_id, {"fields": "id,form_id,created_time,field_data"})
    if _id(data.get("id")) != lead_id:
        raise LeadError("invalid_graph_lead")
    return data


def _contact(data):
    fields = {}
    for item in data.get("field_data") or []:
        if not isinstance(item, dict) or not isinstance(item.get("values"), list):
            continue
        name = re.sub(r"[^a-z0-9]+", "_", str(item.get("name", "")).lower()).strip("_")
        values = [v.strip() for v in item["values"] if isinstance(v, str) and v.strip()]
        if name and values:
            fields[name] = ", ".join(values)

    def first(*names):
        return next((fields[key] for key in names if key in fields), "")

    full = first("full_name", "name", "ism_familiya", "ism_familiyangiz", "ismingiz", "ism", "to_liq_ism")
    full = full or " ".join(filter(None, (first("first_name"), first("last_name"))))
    phone = first("phone_number", "phone", "mobile_phone", "telefon", "telefon_raqami",
                  "telefon_raqamingiz", "telefon_raqam", "telefon_raqamingizni_kiriting")
    email = first("email", "email_address")
    course = first("course", "course_interest", "kurs", "yo_nalish", "qaysi_yo_nalish_sizni_qiziqtiradi",
                   "qaysi_yonalish_sizni_qiziqtiradi")
    if not (phone or email):
        raise LeadError("missing_contact")
    if len(phone) > 30 or len(email) > 200:
        raise LeadError("invalid_contact")
    return full[:200] or None, phone or None, email or None, course[:100] or None


def _save(db, event, data, routes):
    form = _id(data.get("form_id"))
    if event.form_id and form and event.form_id != form:
        raise LeadError("form_mismatch")
    event.form_id = event.form_id or form
    target_branch = routes.get(event.form_id)
    if not target_branch:
        raise LeadError("unmapped_form")
    full, phone, email, course = _contact(data)
    # Serialize the phone lookup + insert for distinct events in the same branch.
    branch = db.scalar(select(models.Branch.id).filter_by(
        id=target_branch, is_active=True).with_for_update())
    if not branch:
        raise LeadError("branch_unavailable")
    event.branch_id = branch
    db.info[branching.INFO_KEY] = {"branch_id": branch, "bound": True, "user_id": None}
    raw_time = data.get("created_time")
    created = facebook_leads._parse_created_time(raw_time)
    if created and created.tzinfo:
        created = created.astimezone(timezone.utc).replace(tzinfo=None)
    label = f"Meta #{event.form_id}"
    if event.ad_id:
        label += f" · ad #{event.ad_id}"
    capture = models.FacebookLead(
        full_name=full, phone=phone, email=email, form_name=label,
        created_time=created, received_at=event.received_at, source="facebook",
    )
    facebook_leads.save_application(db, capture, raw_time, direct=True, course=course)
    event.capture_id = capture.id
    event.processed_at = _now()
    event.next_attempt = None
    event.last_error = None


def process_one():
    """Claim one ID with a short lease. A crash leaves it eligible for retry."""
    page = _page()
    now = _now()
    with SessionLocal.begin() as db:
        event = db.scalar(
            select(Event).where(Event.page_id == page, Event.next_attempt <= now)
            .order_by(Event.next_attempt, Event.leadgen_id).limit(1)
            .with_for_update(skip_locked=True)
        )
        if event is None:
            return False
        event.next_attempt = now + timedelta(minutes=2)
        event.attempts += 1
        lead_id, attempt, form = event.leadgen_id, event.attempts, event.form_id

    # Never hold a DB connection open during a Graph request.
    try:
        routes = _routes()
        if form and form not in routes:
            raise LeadError("unmapped_form")
        data = _fetch(lead_id)
        with SessionLocal.begin() as db:
            current = db.scalar(select(Event).where(
                Event.leadgen_id == lead_id, Event.attempts == attempt,
                Event.processed_at.is_(None)).with_for_update())
            if current is not None:
                _save(db, current, data, routes)
        return True
    except LeadError as exc:
        reason = str(exc)
    except Exception as exc:
        # SQL and HTTP errors can include names, phones and tokens.
        reason = type(exc).__name__[:64]
    delay = min(3600, 15 * 2 ** min(attempt - 1, 8))
    with SessionLocal.begin() as db:
        db.execute(update(Event).where(
            Event.leadgen_id == lead_id, Event.attempts == attempt,
            Event.processed_at.is_(None),
        ).values(last_error=reason, next_attempt=_now() + timedelta(seconds=delay)))
    log.warning("Meta lead retry in %ss (attempt %s, %s)", delay, attempt, reason)
    return True


def _form_batches(page, form):
    # Follow cursor values on the original Graph host only. The next URL
    # itself can contain a token and must never be followed or logged.
    query = {"fields": "id,form_id,ad_id", "limit": 100}
    seen = set()
    while True:
        response = _graph(f"{form}/leads", query.copy())
        if not isinstance(response.get("data"), list):
            raise LeadError("invalid_form_response")
        batch = []
        for row in response["data"]:
            if (not isinstance(row, dict) or _id(row.get("form_id")) != form
                    or not _id(row.get("id"))):
                raise LeadError("invalid_form_lead")
            batch.append(dict(leadgen_id=_id(row["id"]), page_id=page, form_id=form,
                              ad_id=_id(row.get("ad_id")), next_attempt=_now()))
        yield batch
        paging = response.get("paging") or {}
        if not paging.get("next"):
            return
        cursor = (paging.get("cursors") or {}).get("after")
        if not isinstance(cursor, str) or not cursor or cursor in seen:
            raise LeadError("invalid_cursor")
        seen.add(cursor)
        query["after"] = cursor


def reconcile_forms():
    """Pull available IDs from each configured form, including older submissions."""
    page = _page()
    routes = _routes()
    if _id(_graph("me", {"fields": "id"}).get("id")) != page:
        raise LeadError("wrong_page_token")
    count = failed = 0
    for form in routes:
        try:
            for batch in _form_batches(page, form):
                with SessionLocal.begin() as db:
                    added = _store_events(db, batch)
                count += added
        except Exception as exc:
            failed += 1
            reason = str(exc) if isinstance(exc, LeadError) else type(exc).__name__
            log.error("Meta form scan failed (%s)", reason)
    log.info("Meta form scan added %d IDs, %d forms failed", count, failed)
    return count, failed


def _reconcile_loop():
    while True:
        try:
            _, failed = reconcile_forms()
            time.sleep(300 if failed else 900)
        except Exception as exc:
            reason = str(exc) if isinstance(exc, LeadError) else type(exc).__name__
            log.error("Meta reconciliation unavailable (%s)", reason)
            time.sleep(300)


def _loop():
    while True:
        try:
            if not process_one():
                time.sleep(5)
        except Exception as exc:
            log.error("Meta inbox unavailable (%s)", type(exc).__name__)
            time.sleep(30)


def start_schedulers():
    if not os.getenv("META_PAGE_ID"):
        return []
    try:
        _page()
        _routes()
    except (HTTPException, LeadError):
        log.error("Check META_PAGE_ID and META_FORM_BRANCHES before enabling the worker")
        return []
    if not os.getenv("META_PAGE_ACCESS_TOKEN"):
        log.error("META_PAGE_ACCESS_TOKEN missing, queued Meta leads will wait")
        return []
    threads = [threading.Thread(target=_loop, name="meta_leads", daemon=True)]
    # Keep delivery running even during a slow historical import or Graph outage.
    if os.getenv("META_FORM_SYNC", "true").lower() == "true":
        threads.append(threading.Thread(target=_reconcile_loop, name="meta_form_sync", daemon=True))
    for thread in threads:
        thread.start()
    return threads
