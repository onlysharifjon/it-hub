"""Chatbot inbox filiallarga ajratilgan: Toshkent xodimi faqat Toshkent suhbatlarini,
asosiy (Buxoro) filial xodimi faqat o'z suhbatlarini ko'radi; bot.db'ga xabar filial
bilan yoziladi; eski bazaga `branch_id` ustuni qo'shilib, xabarlar to'ldiriladi."""
import sqlite3

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend import bot_branches, bot_client
from backend.models import Student
from backend.tests.test_branches import _auth, two  # noqa: F401  (fixture)

OLD_SCHEMA = """
CREATE TABLE employees (id INTEGER PRIMARY KEY, telegram_id BIGINT UNIQUE, full_name VARCHAR(255),
    username VARCHAR(255), role_id INTEGER, is_admin BOOLEAN, is_superadmin BOOLEAN, created_at DATETIME);
CREATE TABLE parent_links (id INTEGER PRIMARY KEY, employee_id INTEGER, crm_student_id INTEGER,
    student_name VARCHAR(255), crm_group_id INTEGER, group_name VARCHAR(255), created_at DATETIME);
CREATE TABLE bot_messages (id INTEGER PRIMARY KEY, chat_id BIGINT NOT NULL, direction VARCHAR(3) NOT NULL,
    full_name VARCHAR(255), username VARCHAR(255), text TEXT, message_type VARCHAR(30) NOT NULL,
    sent_ok BOOLEAN NOT NULL, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP);
"""


@pytest.fixture
def botdb(tmp_path, monkeypatch):
    """Eski (branch_id ustunisiz) bot bazasi."""
    path = tmp_path / "bot.db"
    con = sqlite3.connect(path)
    con.executescript(OLD_SCHEMA)
    con.commit()
    con.close()
    eng = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    monkeypatch.setattr(bot_client, "bot_engine", eng)
    monkeypatch.setattr(bot_client, "BotSessionLocal", sessionmaker(bind=eng, autoflush=False, autocommit=False))
    yield path
    eng.dispose()


def _raw(path, sql, params=()):
    con = sqlite3.connect(path)
    try:
        cur = con.execute(sql, params)
        con.commit()
        return cur.fetchall()
    finally:
        con.close()


@pytest.fixture
def chats(db, two, botdb):
    """Toshkent talabasi (1001), Buxoro talabasi (2002), Toshkent guruh chati (-3003),
    Toshkent talabasining ota-onasi (4004), noma'lum (5005)."""
    two["st"].telegram_user_id = "1001"
    two["sm"].telegram_user_id = "2002"
    two["gt"].telegram_chat_id = "-3003"
    db.commit()
    _raw(botdb, "INSERT INTO employees (id, telegram_id, full_name) VALUES (1, 4004, 'Ota')")
    _raw(botdb, "INSERT INTO parent_links (employee_id, crm_student_id, student_name, crm_group_id, group_name) "
                "VALUES (1, ?, 'Tash Talaba', ?, 'T-01')", (two["st"].id, two["gt"].id))
    for cid in (1001, 2002, -3003, 4004, 5005):
        _raw(botdb, "INSERT INTO bot_messages (chat_id, direction, text, message_type, sent_ok) "
                    "VALUES (?, 'out', 'salom', 'auto_notify', 1)", (cid,))
    bot_branches.ensure_bot_branch_column()
    return two


def _chat_ids(client, h):
    r = client.get("/bot/chats", headers=h)
    assert r.status_code == 200, r.text
    return sorted(c["chat_id"] for c in r.json())


def test_migration_adds_column_and_backfills(chats, botdb):
    cols = [r[1] for r in _raw(botdb, "PRAGMA table_info(bot_messages)")]
    assert "branch_id" in cols
    got = dict(_raw(botdb, "SELECT chat_id, branch_id FROM bot_messages"))
    tash, main = chats["tash"], chats["main"]
    assert got == {1001: tash, 2002: main, -3003: tash, 4004: tash, 5005: main}
    # Ikkinchi marta chaqirish xavfsiz (ikkinchi uvicorn worker)
    bot_branches.ensure_bot_branch_column()


def test_branch_staff_see_only_own_chats(client, chats):
    T = chats["tok"]
    assert _chat_ids(client, _auth(T["thunt"])) == [-3003, 1001, 4004]
    assert _chat_ids(client, _auth(T["tadmin"])) == [-3003, 1001, 4004]
    assert _chat_ids(client, _auth(T["mhunt"])) == [2002, 5005]
    # Sarlavha bilan boshqa filialga o'tib bo'lmaydi
    assert _chat_ids(client, _auth(T["thunt"], chats["main"])) == [-3003, 1001, 4004]


def test_global_admin_all_or_selected(client, chats):
    T = chats["tok"]
    r = client.get("/bot/chats", headers=_auth(T["boss"]))
    assert sorted(c["chat_id"] for c in r.json()) == [-3003, 1001, 2002, 4004, 5005]
    names = {c["chat_id"]: c["branch_name"] for c in r.json()}
    assert names[1001] == "Toshkent" and names[2002] == "Asosiy filial"
    assert _chat_ids(client, _auth(T["boss"], chats["tash"])) == [-3003, 1001, 4004]
    assert _chat_ids(client, _auth(T["boss"], chats["main"])) == [2002, 5005]


def test_messages_of_other_branch_hidden(client, chats):
    T = chats["tok"]
    assert client.get("/bot/chats/2002/messages", headers=_auth(T["thunt"])).status_code == 404
    r = client.get("/bot/chats/1001/messages", headers=_auth(T["thunt"]))
    assert r.status_code == 200 and len(r.json()) == 1
    assert client.get("/bot/chats/1001/messages", headers=_auth(T["mhunt"])).status_code == 404
    assert client.get("/bot/chats/2002/messages", headers=_auth(T["boss"])).status_code == 200


def test_new_message_stored_with_branch(chats, botdb):
    bot_client.log_bot_message("1001", "out", text="yangi")
    bot_client.log_bot_message(7777, "out", text="noma'lum")
    got = dict(_raw(botdb, "SELECT text, branch_id FROM bot_messages WHERE text IN ('yangi', 'noma''lum')"))
    assert got == {"yangi": chats["tash"], "noma'lum": chats["main"]}


def test_student_moved_branch_moves_chat(client, db, chats):
    """Filial jonli aniqlanadi: talaba boshqa filialga o'tsa, suhbati ham o'tadi."""
    s = db.get(Student, chats["sm"].id)
    s.branch_id = chats["tash"]
    db.commit()
    assert 2002 in _chat_ids(client, _auth(chats["tok"]["thunt"]))
    assert 2002 not in _chat_ids(client, _auth(chats["tok"]["mhunt"]))


def test_bot_admin_still_main_branch_only(client, chats):
    assert client.get("/bot/employees", headers=_auth(chats["tok"]["tadmin"])).status_code == 403
