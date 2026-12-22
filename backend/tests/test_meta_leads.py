"""Synthetic Meta deliveries only. No access to the network or real contacts."""
import hashlib
import hmac
import json
from datetime import datetime, timedelta

import httpx
import pytest
from sqlalchemy.exc import OperationalError

from backend import facebook_leads, meta_leads, models
from backend.models import MetaLeadEvent as Event

PATH = "/leads/facebook"


@pytest.fixture(autouse=True)
def setup_meta(db, monkeypatch):
    for key, value in {
        "META_APP_SECRET": "test-secret",
        "META_VERIFY_TOKEN": "test-verify",
        "META_PAGE_ID": "123",
        "META_FORM_BRANCHES": json.dumps({"999": 2}),
        "META_PAGE_ACCESS_TOKEN": "test-page-token",
        "META_GRAPH_VERSION": "v27.0",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(facebook_leads, "FACEBOOK_WEBHOOK_TOKEN", "test-make")
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: pytest.fail("unexpected request"))
    db.add_all([models.Branch(id=1, name="One", is_default=True),
                models.Branch(id=2, name="Two")])
    db.flush()
    db.add_all([models.User(username="test-admin", role="admin", hashed_password="!"),
                models.User(username="test-other", role="call_center", branch_id=1, hashed_password="!")])
    db.commit()


def delivery(*ids, page="123"):
    return {"object": "page", "entry": [{"id": page, "changes": [
        {"field": "leadgen", "value": {"page_id": page, "leadgen_id": i,
                                       "ad_id": "555", "form_id": "999"}}
        for i in ids
    ]}]}


def send(client, data, secret=b"test-secret", extra=None):
    body = json.dumps(data, indent=1).encode()
    signature = "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()
    return client.post(PATH, content=body, headers={
        "Content-Type": "application/json", "X-Hub-Signature-256": signature, **(extra or {})
    })


def graph_reply(url, **kwargs):
    assert kwargs["headers"]["Authorization"] == "Bearer test-page-token"
    assert kwargs["params"]["fields"] == "id,form_id,created_time,field_data"
    assert url.startswith("https://graph.facebook.com/v27.0/")
    assert "test-page-token" not in url
    return httpx.Response(200, json={
        "id": url.rsplit("/", 1)[1], "form_id": "999", "created_time": "2026-12-01T09:30:00+0500",
        "field_data": [
            {"name": "first_name", "values": ["Test"]}, {"name": "last_name", "values": ["Lead"]},
            {"name": "phone_number", "values": ["+998 00 000 00 01"]},
            {"name": "Qaysi yo‘nalish sizni qiziqtiradi?", "values": ["Dizayn"]},
        ],
    })


def test_challenge_plain_text_exact_and_fail_closed(client, monkeypatch):
    params = {"hub.mode": "subscribe", "hub.verify_token": "test-verify", "hub.challenge": "00102"}
    response = client.get(PATH, params=params)
    assert response.status_code == 200 and response.content == b"00102"
    assert response.headers["content-type"].startswith("text/plain")
    for key in params:
        assert client.get(PATH, params={**params, key: ""}).status_code == 403
    monkeypatch.delenv("META_VERIFY_TOKEN")
    assert client.get(PATH, params=params).status_code == 403


def test_reject_unsigned_tampered_and_invalid_batch(db, client):
    payload = delivery(1)
    assert client.post(PATH, json=payload).status_code == 401
    legacy = {"X-Webhook-Token": "test-make"}
    assert client.post(PATH, json=payload, headers=legacy).status_code == 422
    assert send(client, payload, secret=b"bad", extra=legacy).status_code == 403
    assert send(client, delivery(1, "../path")).status_code == 400
    assert send(client, delivery(1, page="444")).status_code == 200
    assert send(client, {"object": "page", "entry": [{"id": 123, "changes": [{"field": "feed"}]}]}).status_code == 200
    assert not db.query(Event).count()
    assert not db.query(models.Lead).count()


def test_batch_retries_and_branch_isolation(client, db, monkeypatch):
    db.add(models.Lead(full_name="Another branch", branch_id=1, phone="000000001",
                       phone_key="000000001", created_by_id=db.query(models.User.id).first()[0]))
    db.commit()
    assert send(client, delivery("1", 1, 2)).status_code == 200
    assert db.query(Event).count() == 2 and db.query(models.FacebookLead).count() == 0
    monkeypatch.setattr(httpx, "get", graph_reply)
    assert meta_leads.process_one()
    lead = db.query(models.Lead).filter_by(branch_id=2).one()
    assert lead.full_name == "Test Lead" and lead.course_interest == "Dizayn"
    assert lead.phone_key == "000000001" and lead.is_shared
    assert "Make.com" not in lead.notes and "999" in lead.notes
    lead.status = "called"
    lead.notes = "Staff note"
    db.commit()
    assert meta_leads.process_one()
    assert send(client, delivery(1, 2)).status_code == 200
    assert not meta_leads.process_one()
    db.expire_all()
    assert lead.notes.startswith("Staff note") and lead.status == "called"
    assert db.query(models.Lead).count() == 2
    assert db.query(models.FacebookLead).filter_by(lead_id=lead.id).count() == 2
    assert db.query(models.FacebookLead).first().created_time == datetime(2026, 12, 1, 4, 30)
    assert db.query(models.LeadActivity).filter_by(action="duplicate").count() == 1
    assert db.query(models.Notification).count() == 2
    assert all(e.processed_at and e.capture_id and not e.next_attempt for e in db.query(Event))


def test_transient_failure_then_email_only(client, db, monkeypatch, caplog):
    assert send(client, delivery(8)).status_code == 200
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: httpx.Response(429, text="private body"))
    assert meta_leads.process_one()
    event = db.get(Event, "8")
    assert event.last_error == "graph_http_429" and event.attempts == 1
    assert "private body" not in caplog.text and "test-page-token" not in caplog.text
    assert not meta_leads.process_one()
    event.next_attempt = datetime.utcnow() - timedelta(seconds=1)
    db.commit()
    monkeypatch.setattr(meta_leads, "_fetch", lambda i: {
        "id": i, "field_data": [{"name": "email", "values": ["test@example.invalid"]}],
    })
    assert meta_leads.process_one()
    db.expire_all()
    assert event.attempts == 2 and event.last_error is None
    assert db.query(models.Lead).one().phone.startswith("no-phone-")


@pytest.mark.parametrize("data,reason", [
    ({"id": "3"}, "missing_contact"),
    ({"id": "3", "form_id": "12345"}, "form_mismatch"),
    ({"id": "4"}, "invalid_graph_lead"),
])
def test_no_empty_or_mismatched_leads(client, db, monkeypatch, data, reason):
    assert send(client, delivery(3)).status_code == 200
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: httpx.Response(200, json=data))
    assert meta_leads.process_one()
    assert db.get(Event, "3").last_error == reason
    assert not db.query(models.Lead).count()


def test_db_failure_rolls_back_capture(client, db, monkeypatch):
    assert send(client, delivery(5)).status_code == 200
    monkeypatch.setattr(httpx, "get", graph_reply)

    def fail(db, *args, **kwargs):
        db.add(models.FacebookLead())
        db.flush()
        raise OperationalError("unavailable", None, None)

    monkeypatch.setattr(facebook_leads, "save_application", fail)
    assert meta_leads.process_one()
    assert not db.query(models.FacebookLead).count()
    assert db.get(Event, "5").last_error == "OperationalError"


def test_unconfigured_or_inactive_branch_never_falls_back(client, db, monkeypatch):
    monkeypatch.setenv("META_FORM_BRANCHES", '{"999": 50}')
    monkeypatch.setattr(httpx, "get", graph_reply)
    assert send(client, delivery(1)).status_code == 200
    assert meta_leads.process_one()
    assert db.get(Event, "1").last_error == "branch_unavailable"
    monkeypatch.delenv("META_FORM_BRANCHES")
    assert send(client, delivery(2)).status_code == 200
    assert meta_leads.process_one()
    assert db.get(Event, "2").last_error == "routing_config"
    assert not db.query(models.Lead).count()


def test_two_forms_one_page_do_not_mix_branches(client, db, monkeypatch):
    monkeypatch.setenv("META_FORM_BRANCHES", '{"999": 2, "888": 1}')
    payload = delivery(1, 2, 3)
    changes = payload["entry"][0]["changes"]
    changes[1]["value"]["form_id"] = "888"
    changes[2]["value"]["form_id"] = "777"
    assert send(client, payload).status_code == 200

    def fetch(i):
        assert i != "3"
        return {"form_id": "999" if i == "1" else "888",
                "field_data": [{"name": "phone", "values": ["000000001"]}]}

    monkeypatch.setattr(meta_leads, "_fetch", fetch)
    for _ in range(3):
        assert meta_leads.process_one()
    assert db.get(Event, "1").branch_id == 2
    assert db.get(Event, "2").branch_id == 1
    pending = db.get(Event, "3")
    assert pending.last_error == "unmapped_form" and not pending.processed_at
    assert {lead.branch_id for lead in db.query(models.Lead)} == {1, 2}
    assert not db.query(models.LeadActivity).filter_by(action="duplicate").count()
    monkeypatch.setenv("META_FORM_BRANCHES", '{"999": 2, "888": 1, "777": 2}')
    monkeypatch.setattr(meta_leads, "_fetch", lambda i: {
        "form_id": "777", "field_data": [{"name": "phone", "values": ["000000003"]}]})
    pending.next_attempt = datetime.utcnow() - timedelta(seconds=1)
    db.commit()
    assert meta_leads.process_one()
    db.expire_all()
    assert pending.branch_id == 2 and pending.processed_at


def test_form_can_be_resolved_from_graph(client, db, monkeypatch):
    payload = delivery(20)
    del payload["entry"][0]["changes"][0]["value"]["form_id"]
    assert send(client, payload).status_code == 200
    monkeypatch.setattr(httpx, "get", graph_reply)
    assert meta_leads.process_one()
    event = db.get(Event, "20")
    assert event.branch_id == 2 and event.form_id == "999"


def test_legacy_still_uses_distinct_token(client, db):
    payload = {"phone": "+998 00 000 00 02", "full_name": "Legacy"}
    assert client.post(PATH, json=payload).status_code == 401
    for _ in range(2):
        assert client.post(PATH, json=payload, headers={"X-Webhook-Token": "test-make"}).status_code == 200
    assert db.query(models.Lead).one().full_name == "Legacy"
    assert db.query(models.FacebookLead).count() == 1
    assert not db.query(Event).count()


def test_crash_lease_and_multi_entry_batch(client, db, monkeypatch):
    data = delivery(7)
    data["entry"].extend(delivery(8, page="444")["entry"])
    data["entry"].extend(delivery(9)["entry"])
    assert send(client, data).status_code == 200
    assert db.get(Event, "8") is None
    event = db.get(Event, "7")
    event.next_attempt = datetime.utcnow() + timedelta(minutes=2)
    event.attempts = 1
    db.commit()
    monkeypatch.setattr(httpx, "get", graph_reply)
    assert meta_leads.process_one()
    assert not meta_leads.process_one()
    assert db.get(Event, "9").processed_at and not event.processed_at
    event.next_attempt = datetime.utcnow() - timedelta(minutes=1)
    db.commit()
    assert meta_leads.process_one()
    db.expire_all()
    assert event.processed_at and event.attempts == 2


def test_inbox_commit_failure_is_not_acknowledged(client, db, monkeypatch):
    def fail(*args):
        raise OperationalError("no database", None, None)

    monkeypatch.setattr(meta_leads.Session, "commit", fail)
    assert send(client, delivery(77)).status_code == 503
    assert db.get(Event, "77") is None


def test_wrong_or_missing_secret_does_not_fall_back(client, db, monkeypatch):
    monkeypatch.delenv("META_APP_SECRET")
    assert send(client, delivery(6), extra={"X-Webhook-Token": "test-make"}).status_code == 503
    assert db.get(Event, "6") is None


def test_recovery_walks_pages_and_shares_webhook_inbox(client, db, monkeypatch):
    assert send(client, delivery(1)).status_code == 200
    calls = []

    def reply(url, **kwargs):
        assert kwargs["headers"]["Authorization"] == "Bearer test-page-token"
        assert url.startswith("https://graph.facebook.com/v27.0/")
        assert not kwargs["follow_redirects"]
        if url.endswith("/me"):
            return httpx.Response(200, json={"id": "123"})
        if url.endswith("/999/leads"):
            cursor = kwargs["params"].get("after")
            calls.append(cursor)
            if not cursor:
                return httpx.Response(200, json={
                    "data": [{"id": "1", "form_id": "999"}, {"id": "2", "form_id": "999"}],
                    "paging": {"next": "https://example.invalid/next", "cursors": {"after": "next-batch"}},
                })
            return httpx.Response(200, json={"data": [{"id": "3", "form_id": "999"}]})
        return graph_reply(url, **kwargs)

    monkeypatch.setattr(httpx, "get", reply)
    assert meta_leads.reconcile_forms() == (2, 0)
    assert calls == [None, "next-batch"]
    for _ in range(3):
        assert meta_leads.process_one()
    assert meta_leads.reconcile_forms() == (0, 0)
    assert send(client, delivery(3)).status_code == 200
    assert not meta_leads.process_one()
    assert db.query(Event).count() == db.query(models.FacebookLead).count() == 3
    assert db.query(models.Lead).count() == 1
    assert db.query(models.LeadActivity).filter_by(action="duplicate").count() == 2


def test_recovery_refuses_wrong_page(db, monkeypatch):
    monkeypatch.setattr(meta_leads, "_graph", lambda path, params: {"id": "404"})
    with pytest.raises(meta_leads.LeadError, match="wrong_page_token"):
        meta_leads.reconcile_forms()
    assert not db.query(Event).count()


def test_bad_form_does_not_break_other_branch(db, monkeypatch):
    monkeypatch.setenv("META_FORM_BRANCHES", '{"999": 2, "888": 1}')

    def graph(path, params):
        if path == "me":
            return {"id": "123"}
        if path == "999/leads":
            return {"data": [{"id": "12", "form_id": "888"}]}
        assert path == "888/leads"
        return {"data": [{"id": "13", "form_id": "888"}]}

    monkeypatch.setattr(meta_leads, "_graph", graph)
    assert meta_leads.reconcile_forms() == (1, 1)
    assert db.query(Event).one().leadgen_id == "13"


def test_pagination_repeated_cursor_stops(db, monkeypatch):
    def graph(path, params):
        if path == "me":
            return {"id": "123"}
        return {"data": [], "paging": {"next": "next", "cursors": {"after": "repeated"}}}

    monkeypatch.setattr(meta_leads, "_graph", graph)
    assert meta_leads.reconcile_forms() == (0, 1)


def test_short_phone_kept_for_review_without_false_merge(client, db, monkeypatch):
    assert send(client, delivery(41, 42)).status_code == 200
    phones = {"41": "+998 80 000 00 01", "42": "+998 00000001"}

    def fetch(lead_id):
        return {"id": lead_id, "form_id": "999", "field_data": [
            {"name": "phone_number", "values": [phones[lead_id]]},
        ]}

    monkeypatch.setattr(meta_leads, "_fetch", fetch)
    assert meta_leads.process_one() and meta_leads.process_one()
    assert db.query(models.Lead).count() == 2
    short = db.query(models.Lead).filter_by(phone=phones["42"]).one()
    assert short.phone_key is None and 'tekshiring' in short.notes


def test_worker_readiness_check_is_read_only(db, monkeypatch, capsys):
    from backend import meta_check

    def graph(path, params):
        if path == "me":
            return {"id": "123"}
        if path == "999/leads":
            return {"data": [{"id": "37", "form_id": "999"}]}
        return {"id": "37", "form_id": "999", "field_data": [
            {"name": "phone_number", "values": ["+998000000001"]},
        ]}

    monkeypatch.setattr(meta_leads, "_graph", graph)
    assert meta_check.main() == 0
    output = capsys.readouterr().out
    assert "contact readable" in output
    assert "+998000000001" not in output and "test-page-token" not in output
    assert not db.query(Event).count() and not db.query(models.Lead).count()
    monkeypatch.setenv("META_FORM_BRANCHES", '{"999": 999}')
    assert meta_check.main() == 1


def test_worker_detects_page_auth_error_without_credentials_in_output(db, monkeypatch, capsys):
    from backend import meta_check

    monkeypatch.setattr(httpx, "get", lambda *args, **kwargs: httpx.Response(401, text="private response"))
    assert meta_check.main() == 1
    output = capsys.readouterr().out
    assert "graph_http_401" in output
    assert "private response" not in output and "test-page-token" not in output


def test_scheduler_starts_both_tasks_and_can_disable_scan(monkeypatch):
    monkeypatch.setattr(meta_leads.threading.Thread, "start", lambda self: None)
    monkeypatch.setenv("META_FORM_SYNC", "true")
    assert [t.name for t in meta_leads.start_schedulers()] == ["meta_leads", "meta_form_sync"]
    monkeypatch.setenv("META_FORM_SYNC", "false")
    assert [t.name for t in meta_leads.start_schedulers()] == ["meta_leads"]
    monkeypatch.delenv("META_PAGE_ACCESS_TOKEN")
    assert meta_leads.start_schedulers() == []
