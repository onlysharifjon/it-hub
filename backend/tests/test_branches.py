"""Filiallar: ma'lumotlar filial bo'yicha ajratilishi, bosh admin filial tanlashi,
yangi yozuvlarga filial avtomatik biriktirilishi, filial kassalari va huquqlar."""
from datetime import datetime

import pytest

from backend.models import Branch, FinanceAccount, FinanceTransaction, Group, GroupStudent, Lead, Payment, Student, User, UserRole
from backend.tests.conftest import _create_user, _login


def _auth(tok, branch=None):
    h = {"Authorization": f"Bearer {tok}"}
    if branch is not None:
        h["X-Branch-Id"] = str(branch)
    return h


@pytest.fixture
def two(db, client):
    main = Branch(name="Asosiy filial", is_default=True, is_active=True)
    db.add(main); db.commit()
    boss = _create_user(db, "boss", "boss12345", UserRole.admin)          # global
    tok_boss = _login(client, "boss", "boss12345")
    r = client.post("/branches", json={"name": "Toshkent", "city": "Toshkent"}, headers=_auth(tok_boss))
    assert r.status_code == 201, r.text
    tash = r.json()["id"]
    # Filial xodimlari
    t_admin = _create_user(db, "tadmin", "tadmin123", UserRole.admin)
    t_hunter = _create_user(db, "thunt", "thunt1234", UserRole.hunter)
    m_hunter = _create_user(db, "mhunt", "mhunt1234", UserRole.hunter)
    t_admin.branch_id = tash; t_hunter.branch_id = tash; m_hunter.branch_id = main.id
    db.commit()
    # Har filialda bittadan guruh va talaba
    gm = Group(name="M-01", stage="foundation", course_price=400000, start_date=datetime(2026, 1, 1),
               is_active=True, branch_id=main.id)
    gt = Group(name="T-01", stage="foundation", course_price=600000, start_date=datetime(2026, 1, 1),
               is_active=True, branch_id=tash)
    sm = Student(full_name="Main Talaba", phone1="+998901110001", is_active=True, branch_id=main.id)
    st = Student(full_name="Tash Talaba", phone1="+998901110002", is_active=True, branch_id=tash)
    db.add_all([gm, gt, sm, st]); db.commit()
    db.add_all([GroupStudent(group_id=gm.id, student_id=sm.id, joined_at=datetime(2026, 1, 1)),
                GroupStudent(group_id=gt.id, student_id=st.id, joined_at=datetime(2026, 1, 1))])
    db.commit()
    return {
        "main": main.id, "tash": tash, "gm": gm, "gt": gt, "sm": sm, "st": st, "boss": boss, "t_admin": t_admin,
        "tok": {"boss": tok_boss, "tadmin": _login(client, "tadmin", "tadmin123"),
                "thunt": _login(client, "thunt", "thunt1234"), "mhunt": _login(client, "mhunt", "mhunt1234")},
    }


def _names(client, h):
    r = client.get("/students", headers=h)
    assert r.status_code == 200, r.text
    return sorted(s["full_name"] for s in r.json()["items"])


def test_staff_sees_only_own_branch(client, two):
    T = two["tok"]
    assert _names(client, _auth(T["thunt"])) == ["Tash Talaba"]
    assert _names(client, _auth(T["mhunt"])) == ["Main Talaba"]
    # Filial xodimi sarlavha orqali boshqa filialga o'ta olmaydi
    assert _names(client, _auth(T["thunt"], two["main"])) == ["Tash Talaba"]
    # Boshqa filial talabasi id bo'yicha ham ko'rinmaydi
    assert client.get(f"/students/{two['sm'].id}", headers=_auth(T["thunt"])).status_code == 404


def test_global_admin_switches_branch(client, two):
    T = two["tok"]
    assert _names(client, _auth(T["boss"])) == ["Main Talaba", "Tash Talaba"]   # barcha filiallar
    assert _names(client, _auth(T["boss"], two["tash"])) == ["Tash Talaba"]
    assert _names(client, _auth(T["boss"], two["main"])) == ["Main Talaba"]
    assert client.get("/students", headers=_auth(T["boss"], 9999)).status_code == 400


def test_new_records_get_branch(client, db, two):
    T = two["tok"]
    r = client.post("/students", json={"full_name": "Yangi Toshkent", "phone1": "+998901110003", "source": "minar"},
                    headers=_auth(T["thunt"]))
    assert r.status_code == 201, r.text
    assert db.get(Student, r.json()["id"]).branch_id == two["tash"]
    # To'lov guruh filialidan oladi (bosh admin "Barcha filiallar" rejimida ham)
    r = client.post("/payments", json={"student_id": two["st"].id, "group_id": two["gt"].id, "amount": 600000,
                                       "month": 1, "year": 2026, "method": "cash"}, headers=_auth(T["boss"]))
    assert r.status_code == 201, r.text
    p = db.get(Payment, r.json()["id"])
    assert p.branch_id == two["tash"]
    tx = db.query(FinanceTransaction).filter(FinanceTransaction.payment_id == p.id).one()
    acc = db.get(FinanceAccount, tx.account_id)
    assert acc.branch_id == two["tash"] and acc.code == "main_cash"   # Toshkent kassasi
    # Ikki filial bo'lganda "Barcha filiallar" rejimida ota yozuvsiz yozuv qo'shib bo'lmaydi
    r = client.post("/expenses", json={"name": "Suv", "amount": 1000}, headers=_auth(T["boss"]))
    assert r.status_code == 400
    r = client.post("/expenses", json={"name": "Suv", "amount": 1000}, headers=_auth(T["boss"], two["main"]))
    assert r.status_code == 201, r.text


def test_branch_cash_accounts_separate(client, two):
    T = two["tok"]
    tash = client.get("/finance/accounts", headers=_auth(T["tadmin"])).json()
    assert {a["code"] for a in tash if a["code"]} == {"main_cash", "online"}
    main = client.get("/finance/accounts", headers=_auth(T["boss"], two["main"])).json()
    assert not {a["id"] for a in tash} & {a["id"] for a in main}


def test_branch_admin_limits(client, db, two):
    T = two["tok"]
    # Filial admini bosh adminni o'zgartira olmaydi
    r = client.put(f"/users/{two['boss'].id}", json={"full_name": "x"}, headers=_auth(T["tadmin"]))
    assert r.status_code == 403
    # Filial yarata olmaydi
    assert client.post("/branches", json={"name": "Samarqand"}, headers=_auth(T["tadmin"])).status_code == 403
    # Yaratgan xodimi avtomatik o'z filialiga tushadi
    r = client.post("/users", json={"username": "tteacher", "password": "teacher123", "role": "teacher"},
                    headers=_auth(T["tadmin"]))
    assert r.status_code == 201, r.text
    assert r.json()["branch_id"] == two["tash"] and r.json()["branch_name"] == "Toshkent"
    # Filial ro'yxatida faqat o'zi
    assert [b["id"] for b in client.get("/branches", headers=_auth(T["tadmin"])).json()] == [two["tash"]]
    # Username barcha filiallar bo'yicha unique
    r = client.post("/users", json={"username": "mhunt", "password": "whatever123", "role": "teacher"},
                    headers=_auth(T["tadmin"]))
    assert r.status_code == 400


def test_global_admin_assigns_user_branch(client, db, two):
    T = two["tok"]
    r = client.post("/users", json={"username": "glob", "password": "glob12345", "role": "teacher", "branch_id": None},
                    headers=_auth(T["boss"], two["tash"]))
    assert r.status_code == 201 and r.json()["branch_id"] is None
    uid = r.json()["id"]
    r = client.put(f"/users/{uid}", json={"branch_id": two["tash"]}, headers=_auth(T["boss"]))
    assert r.status_code == 200 and r.json()["branch_id"] == two["tash"]
    branches = client.get("/branches", headers=_auth(T["boss"])).json()
    tash = next(b for b in branches if b["id"] == two["tash"])
    assert tash["students_count"] == 1 and tash["groups_count"] == 1


def test_move_lead_between_branches(client, db, two):
    T = two["tok"]
    lead = Lead(full_name="Lid", phone="+998901110009", created_by_id=two["boss"].id, branch_id=two["main"])
    db.add(lead); db.commit()
    r = client.post(f"/leads/{lead.id}/branch", json={"branch_id": two["tash"]}, headers=_auth(T["boss"]))
    assert r.status_code == 200, r.text
    db.refresh(lead)
    assert lead.branch_id == two["tash"]
    assert client.post(f"/leads/{lead.id}/branch", json={"branch_id": two["main"]},
                       headers=_auth(T["tadmin"])).status_code == 403


def test_audit_and_activity_isolated(client, db, two):
    """Bosh admin ("Barcha filiallar") asosiy filialda amal qilsa — audit va qo'ng'iroq
    yozuvi asosiy filialga yoziladi, Toshkent xodimi ularni ko'rmaydi."""
    from backend.models import AuditLog, CallActivity
    T = two["tok"]
    r = client.post("/payments", json={"student_id": two["sm"].id, "group_id": two["gm"].id, "amount": 400000,
                                       "month": 1, "year": 2026, "method": "cash"}, headers=_auth(T["boss"]))
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    log = db.query(AuditLog).filter(AuditLog.entity_type == "payment", AuditLog.entity_id == pid).one()
    assert log.branch_id == two["main"]
    act = CallActivity(user_id=two["boss"].id, entity_type="student", entity_id=two["sm"].id, outcome="answered")
    db.add(act); db.commit()
    assert act.branch_id == two["main"]

    for path in ("/audit-logs", "/finance/audit", "/activities"):
        r = client.get(path, headers=_auth(T["tadmin"]))
        assert r.status_code in (200, 403), (path, r.text)
        if r.status_code == 200:
            assert "Main Talaba" not in r.text, path
    data = client.get("/audit-logs", headers=_auth(T["tadmin"])).json()
    items = data if isinstance(data, list) else data.get("items", [])
    assert all(not (i.get("entity_type") == "payment" and i.get("entity_id") == pid) for i in items)
    # Asosiy filial ko'rinishida — bor
    data = client.get("/audit-logs", headers=_auth(T["boss"], two["main"])).json()
    items = data if isinstance(data, list) else data.get("items", [])
    assert any(i.get("entity_type") == "payment" and i.get("entity_id") == pid for i in items)


def test_week_calendar_is_branch_scoped(client, two):
    """Ta'lim → Kalendar: filial xodimi faqat o'z filiali guruhlarini ko'radi."""
    T = two["tok"]

    def names(h):
        r = client.get("/groups/week-calendar", headers=h)
        assert r.status_code == 200, r.text
        return sorted(g["name"] for g in r.json()["groups"])

    assert names(_auth(T["thunt"])) == ["T-01"]
    assert names(_auth(T["mhunt"])) == ["M-01"]
    assert names(_auth(T["boss"], two["tash"])) == ["T-01"]
    assert names(_auth(T["boss"])) == ["M-01", "T-01"]
