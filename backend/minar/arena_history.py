"""Personal Arena results and lesson review. All writes originate in game engines."""

import hashlib
import json

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    literal,
    select,
    union_all,
)

from .. import models, tz
from ..database import Base, get_db
from ..wallet import account_transaction
from . import achievements, auth, service, study
from .models import MinarAccount, MinarBattle

router = APIRouter()
current_account = Depends(auth.current_account)
database = Depends(get_db)


class ArenaHistoryEntry(Base):
    __tablename__ = "minar_arena_history"
    __table_args__ = (
        UniqueConstraint("account_id", "mode", "match_id", name="uq_arena_history_player_round"),
        Index("ix_arena_history_player_time", "account_id", "finished_at", "id"),
    )
    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey("minar_accounts.id", ondelete="CASCADE"), nullable=False)
    match_id = Column(String(96), nullable=False)
    mode = Column(String(12), nullable=False)
    outcome = Column(String(12), nullable=False)
    own_score = Column(Integer, nullable=False)
    opponent_score = Column(Integer)
    opponents = Column(Text, nullable=False)
    mistakes = Column(Text, nullable=False)
    finished_at = Column(DateTime, nullable=False)


def write_entry(
    db, account_id, *, match_id, mode, outcome, own_score, opponent_score, opponents, review, finished_at
):
    """Record an engine-confirmed result inside its transaction, including eligible multiplayer rewards."""
    account = db.get(MinarAccount, account_id)
    with account_transaction(db, account):
        existing = (
            db.query(ArenaHistoryEntry.id)
            .filter_by(account_id=account_id, mode=mode, match_id=match_id)
            .first()
        )
        if existing:
            return
        db.add(
            ArenaHistoryEntry(
                account_id=account_id,
                match_id=match_id,
                mode=mode,
                outcome=outcome,
                own_score=own_score,
                opponent_score=opponent_score,
                opponents=json.dumps(opponents, ensure_ascii=False),
                mistakes=json.dumps(review, ensure_ascii=False),
                finished_at=finished_at,
            )
        )
        if mode in {"series", "relay", "classroom"}:
            result_id = hashlib.sha256(f"arena/{mode}/{match_id}".encode()).hexdigest()
            payload = {
                "game": "battle",
                "mode": mode,
                "matchId": match_id,
                "won": outcome == "win",
                "draw": outcome == "draw",
                "score": own_score,
                "practice": False,
            }
            service.store_game_result(db, account, result_id, payload, outcome == "win")
            db.flush()
            achievements.evaluate(db, account)
        db.flush()


def _legacy_query(account_id):
    saved = (
        select(ArenaHistoryEntry.id)
        .where(
            ArenaHistoryEntry.account_id == account_id,
            ArenaHistoryEntry.match_id == MinarBattle.match_id,
            ArenaHistoryEntry.mode == MinarBattle.mode,
        )
        .exists()
    )
    return select(
        literal("legacy").label("source"), MinarBattle.id.label("key"), MinarBattle.finished_at.label("date")
    ).where(
        (MinarBattle.host_account_id == account_id) | (MinarBattle.guest_account_id == account_id),
        MinarBattle.status == "finished",
        MinarBattle.finished_at.isnot(None),
        ~saved,
    )


def list_history(db, acc, offset=0, limit=15):
    from .arena_classroom import settle_for_history

    settle_for_history(db, acc)
    current = select(
        literal("entry").label("source"),
        ArenaHistoryEntry.id.label("key"),
        ArenaHistoryEntry.finished_at.label("date"),
    ).where(ArenaHistoryEntry.account_id == acc.id)
    both = union_all(current, _legacy_query(acc.id)).subquery()
    page = db.execute(
        select(both)
        .order_by(both.c.date.desc(), both.c.source, both.c.key.desc())
        .offset(offset)
        .limit(limit + 1)
    ).all()
    items, legacy_ids, entry_ids = {}, [], []
    for source, key, _ in page[:limit]:
        (legacy_ids if source == "legacy" else entry_ids).append(key)
    if legacy_ids:
        pairs = db.query(MinarBattle).filter(MinarBattle.id.in_(legacy_ids)).all()

        def rival(b):
            return b.guest_account_id if b.host_account_id == acc.id else b.host_account_id

        names = dict(
            db.query(MinarAccount.id, models.Student.full_name)
            .join(models.Student, models.Student.id == MinarAccount.student_id)
            .filter(MinarAccount.id.in_([rival(b) for b in pairs]))
            .all()
        )
        for b in pairs:
            score = (b.host_score or 0, b.guest_score or 0)
            mine, theirs = score if b.host_account_id == acc.id else score[::-1]
            items["legacy", b.id] = {
                "id": f"legacy-{b.id}",
                "mode": b.mode,
                "outcome": "draw" if b.draw else "win" if b.winner_account_id == acc.id else "loss",
                "ownScore": mine,
                "opponentScore": theirs,
                "opponents": [service.public_name(names.get(rival(b)))],
                "finishedAt": tz.isoformat(b.finished_at),
                "mistakes": [],
                "reviewAvailable": False,
            }
    if entry_ids:
        rows = (
            db.query(ArenaHistoryEntry)
            .filter(ArenaHistoryEntry.id.in_(entry_ids), ArenaHistoryEntry.account_id == acc.id)
            .all()
        )
        reviews = {row.id: json.loads(row.mistakes) for row in rows}
        content_ids = {m["contentId"] for review in reviews.values() for m in review if m.get("contentId")}
        allowed = set()
        if content_ids:
            from .models import MinarContent

            allowed = {
                cid
                for (cid,) in study.visible_query(db, acc)
                .with_entities(MinarContent.id)
                .filter(MinarContent.id.in_(content_ids))
                .all()
            }
        for row in rows:
            mistakes = [
                {**m, "contentId": m.get("contentId") if m.get("contentId") in allowed else None}
                for m in reviews[row.id]
            ]
            items["entry", row.id] = {
                "id": f"entry-{row.id}",
                "mode": row.mode,
                "outcome": row.outcome,
                "ownScore": row.own_score,
                "opponentScore": row.opponent_score,
                "opponents": json.loads(row.opponents),
                "finishedAt": tz.isoformat(row.finished_at),
                "mistakes": mistakes,
                "reviewAvailable": True,
            }
    return {
        "items": [items[source, key] for source, key, _ in page[:limit]],
        "nextOffset": offset + limit if len(page) > limit else None,
    }


@router.get("/arena/history")
def history(
    response: Response, offset: int = Query(0, ge=0), acc=current_account, db=database
):
    response.headers["Cache-Control"] = "private, no-store"
    return list_history(db, acc, offset)
