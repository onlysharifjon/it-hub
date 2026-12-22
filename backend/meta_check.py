"""Read-only readiness check. Run in the worker environment, never with tokens on the CLI."""
import logging
import os
import sys

from sqlalchemy import inspect, select
from sqlalchemy.exc import SQLAlchemyError

from . import meta_leads as meta, models
from .database import SessionLocal


def check():
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        page, routes = meta._page(), meta._routes()
    except (meta.HTTPException, meta.LeadError):
        print("CHECK META_PAGE_ID and META_FORM_BRANCHES")
        return 1
    if not os.getenv("META_PAGE_ACCESS_TOKEN"):
        print("MISSING META_PAGE_ACCESS_TOKEN")
        return 1
    with SessionLocal() as db:
        if not inspect(db.get_bind()).has_table("meta_lead_events"):
            print("MISSING meta_lead_events migration")
            return 1
        for idx, branch in enumerate(routes.values(), 1):
            if not db.scalar(select(models.Branch.id).filter_by(id=branch, is_active=True)):
                print(f"CHECK active branch for form #{idx}")
                return 1
            owner = db.scalar(select(models.User.id).where(
                (models.User.branch_id == branch) | models.User.branch_id.is_(None)).limit(1))
            if not owner:
                print(f"CHECK CRM users for form #{idx}")
                return 1
    if meta._id(meta._graph("me", {"fields": "id"}).get("id")) != page:
        print("CHECK Page token belongs to the configured Page")
        return 1
    for idx, form in enumerate(routes, 1):
        preview = meta._graph(f"{form}/leads", {"fields": "id,form_id", "limit": 1})
        items = preview.get("data")
        if not isinstance(items, list):
            print(f"CHECK Graph form #{idx} response")
            return 1
        if not items:
            print(f"OK form #{idx}, no visible leads to test contact retrieval")
            continue
        lead = items[0]
        if meta._id(lead.get("form_id")) != form or not meta._id(lead.get("id")):
            print(f"CHECK form #{idx} identity")
            return 1
        data = meta._fetch(meta._id(lead["id"]))
        if meta._id(data.get("form_id")) != form:
            print(f"CHECK form #{idx} lead identity")
            return 1
        meta._contact(data)
        print(f"OK form #{idx}, sample contact readable")
    print("OK database, routes and Graph access. No records changed.")
    if os.getenv("META_FORM_SYNC", "true").lower() != "true":
        print("WARNING automatic form scan is disabled")
    return 0


def main():
    try:
        return check()
    except meta.LeadError as exc:
        print(f"CHECK Graph access and form fields ({exc})")
    except SQLAlchemyError:
        print("CHECK database connection and schema")
    except Exception as exc:
        print(f"CHECK worker configuration ({type(exc).__name__})")
    return 1


if __name__ == "__main__":
    sys.exit(main())
