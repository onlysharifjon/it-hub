"""Chatbot suhbatlarini filiallarga ajratish.

Telegram bot bitta (bitta token, bitta `bot.db`), lekin uning suhbatlari filiallarga
tegishli: Toshkent xodimi faqat Toshkent suhbatlarini, Buxoro xodimi faqat Buxoro
suhbatlarini ko'radi.

Suhbat (chat_id) filiali quyidagi tartibda aniqlanadi:
  1. CRM talabasi (`students.telegram_user_id`)        → talabaning filiali
  2. CRM guruhi  (`groups.telegram_chat_id`)            → guruhning filiali
  3. Filialga biriktirilgan xodim (`users.telegram_chat_id`)
  4. Bot ota-onasi (`employees` → `parent_links` → talaba) → farzandining filiali
  5. `bot_messages.branch_id` — xabar yozilgan paytda saqlangan qiymat
  6. Asosiy (default) filial — bot tarixan asosiy filialniki

1–4 har safar jonli hisoblanadi (talaba boshqa filialga o'tsa, suhbati ham o'tadi);
`bot_messages.branch_id` esa yozilish paytidagi qiymatni bazada saqlaydi.
"""
from __future__ import annotations

import logging
from typing import Dict, Iterable, Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from . import bot_client, branching, models

log = logging.getLogger("ithub.bot_branches")


def _norm(v) -> Optional[int]:
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def _crm_branches(db: Session, bdb: Session, chat_ids: set) -> Dict[int, int]:
    """1–4-manbalar bo'yicha chat_id → branch_id (CRM filial filtrisiz)."""
    found: Dict[int, int] = {}
    if not chat_ids:
        return found
    str_ids = [str(c) for c in chat_ids]
    with branching.unscoped(db):
        # 1. Talabalar — arxivlanmagan va eng yangisi ustun
        rows = (
            db.query(models.Student.telegram_user_id, models.Student.branch_id)
            .filter(models.Student.telegram_user_id.in_(str_ids))
            .order_by(models.Student.is_archived.desc(), models.Student.id)
            .all()
        )
        for tid, bid in rows:  # oxirgisi (arxivlanmagan, eng yangi) qoladi
            c = _norm(tid)
            if c is not None and bid:
                found[c] = bid
        # 2. Guruh chatlari
        for tid, bid in (
            db.query(models.Group.telegram_chat_id, models.Group.branch_id)
            .filter(models.Group.telegram_chat_id.in_(str_ids)).all()
        ):
            c = _norm(tid)
            if c is not None and bid and c not in found:
                found[c] = bid
        # 3. Filialga biriktirilgan xodimlar (global xodim — filialsiz, keyingi manbaga)
        for tid, bid in (
            db.query(models.User.telegram_chat_id, models.User.branch_id)
            .filter(models.User.telegram_chat_id.in_(str_ids), models.User.branch_id.isnot(None)).all()
        ):
            c = _norm(tid)
            if c is not None and c not in found:
                found[c] = bid
        # 4. Ota-onalar (bot bazasidagi parent_links)
        rest = [c for c in chat_ids if c not in found]
        if rest:
            try:
                links = bdb.execute(
                    text(
                        "SELECT e.telegram_id, pl.crm_student_id FROM parent_links pl "
                        "JOIN employees e ON e.id = pl.employee_id "
                        f"WHERE e.telegram_id IN ({','.join(str(int(c)) for c in rest)}) "
                        "ORDER BY pl.id"
                    )
                ).all()
            except Exception:  # eski bot bazasida jadval bo'lmasligi mumkin
                links = []
            if links:
                sids = {sid for _, sid in links}
                sb = dict(
                    db.query(models.Student.id, models.Student.branch_id)
                    .filter(models.Student.id.in_(sids)).all()
                )
                for tid, sid in links:
                    if sb.get(sid):
                        found[int(tid)] = sb[sid]
    return found


def resolve_chat_branches(db: Session, bdb: Session, chat_ids: Iterable[int],
                          stored: Optional[Dict[int, Optional[int]]] = None) -> Dict[int, int]:
    """Har bir chat_id uchun filial (har doim qiymat qaytadi)."""
    ids = {int(c) for c in chat_ids if c is not None}
    out = _crm_branches(db, bdb, ids)
    stored = stored or {}
    default = None
    for c in ids:
        if c in out:
            continue
        if stored.get(c):
            out[c] = stored[c]
            continue
        if default is None:
            with branching.unscoped(db):
                default = branching.default_branch_id(db)
        out[c] = default
    return out


def resolve_chat_branch(chat_id) -> Optional[int]:
    """Yozish paytida bitta chat filiali (o'z sessiyalari bilan). Xato — None."""
    c = _norm(chat_id)
    if c is None:
        return None
    from .database import SessionLocal

    db = SessionLocal()
    bdb = bot_client.BotSessionLocal()
    try:
        return resolve_chat_branches(db, bdb, [c]).get(c)
    except Exception:
        log.exception("chat %s filialini aniqlab bo'lmadi", c)
        return None
    finally:
        bdb.close()
        db.close()


def ensure_bot_branch_column() -> None:
    """`bot_messages.branch_id` ustunini qo'shadi (idempotent) va bo'sh qatorlarni
    to'ldiradi. Bot bazasi SQLite — Alembic'siz, startup'da."""
    try:
        with bot_client.bot_engine.begin() as conn:
            cols = [r[1] for r in conn.exec_driver_sql("PRAGMA table_info(bot_messages)").all()]
            if not cols:
                return  # bot bazasi hali yaratilmagan
            if "branch_id" not in cols:
                try:
                    conn.exec_driver_sql("ALTER TABLE bot_messages ADD COLUMN branch_id INTEGER")
                except Exception as e:  # ikkinchi uvicorn worker allaqachon qo'shgan
                    if "duplicate column" not in str(e).lower():
                        raise
            conn.exec_driver_sql(
                "CREATE INDEX IF NOT EXISTS ix_bot_messages_branch_id ON bot_messages (branch_id)"
            )
        backfill_bot_branches()
    except Exception:
        log.exception("bot_messages.branch_id ustunini tayyorlab bo'lmadi")


def backfill_bot_branches() -> int:
    """branch_id bo'sh xabarlarga suhbat filialini yozadi. Yangilangan qatorlar soni."""
    from .database import SessionLocal

    db = SessionLocal()
    bdb = bot_client.BotSessionLocal()
    try:
        chat_ids = [r[0] for r in bdb.execute(
            text("SELECT DISTINCT chat_id FROM bot_messages WHERE branch_id IS NULL")
        ).all()]
        if not chat_ids:
            return 0
        mapping = resolve_chat_branches(db, bdb, chat_ids)
        n = 0
        for c, b in mapping.items():
            n += bdb.execute(
                text("UPDATE bot_messages SET branch_id = :b WHERE chat_id = :c AND branch_id IS NULL"),
                {"b": b, "c": c},
            ).rowcount or 0
        bdb.commit()
        log.info("bot_messages: %s ta xabarga filial yozildi", n)
        return n
    finally:
        bdb.close()
        db.close()
