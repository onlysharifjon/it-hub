"""Test talabalar (`Student.is_test`) qarz, daromad va statistikaga ta'sir qilmaydi."""
from datetime import datetime
from decimal import Decimal

from backend import core_calc
from backend.finance.calc import students_for_debts
from backend.main import _students_payment_map
from backend.models import Group, GroupStudent, Payment, Student, UserRole
from backend.tests.conftest import _create_user, _login


def _setup(db):
    now = datetime.utcnow()
    g = Group(name="G-1", stage="foundation", course_price=700000, start_date=datetime(2026, 1, 5),
              is_active=True, created_at=datetime(2026, 1, 1))
    db.add(g); db.commit(); db.refresh(g)
    real = Student(full_name="Haqiqiy Talaba", phone1="+998901112233", is_active=True,
                   created_at=datetime(2026, 1, 1))
    test = Student(full_name="TEST — App Review", phone1="+998900000000", is_active=True,
                   is_test=True, created_at=datetime(2026, 1, 1))
    db.add_all([real, test]); db.commit()
    for s in (real, test):
        db.add(GroupStudent(group_id=g.id, student_id=s.id, joined_at=datetime(2026, 1, 5)))
    db.add(Payment(student_id=test.id, group_id=g.id, amount=100000, month=now.month, year=now.year,
                   paid_at=now))
    db.commit()
    return g, real, test


def test_test_student_is_never_debtor(db):
    _g, real, test = _setup(db)
    now = datetime.utcnow()
    pmap = _students_payment_map(db, [real, test], now.month, now.year)
    assert pmap[real.id][3] == "debtor"
    assert pmap[test.id] == (Decimal(0), Decimal(0), Decimal(0), "none", Decimal(0))
    assert core_calc.student_cumulative_owed(db, test) == Decimal(0)


def test_finance_debts_exclude_test_students(db):
    _g, real, test = _setup(db)
    ids = {s.id for s in students_for_debts(db)}
    assert real.id in ids and test.id not in ids


def test_students_list_and_stats_ignore_test_students(client, db):
    _g, real, test = _setup(db)
    _create_user(db, "boss", "Boss12345!", UserRole.admin)
    h = {"Authorization": f"Bearer {_login(client, 'boss', 'Boss12345!')}"}

    res = client.get("/students", params={"payment": "debtor"}, headers=h)
    assert res.status_code == 200, res.text
    assert [i["id"] for i in res.json()["items"]] == [real.id]

    # Ro'yxatda test talaba ko'rinadi, lekin qarzdor emas
    items = {i["id"]: i for i in client.get("/students", headers=h).json()["items"]}
    assert items[test.id]["is_test"] is True
    assert items[test.id]["payment_status"] == "none"

    ov = client.get("/stats/overview", headers=h)
    assert ov.status_code == 200, ov.text
    body = ov.json()
    assert body["total_students"] == 1
    assert body["active_students"] == 1
    assert Decimal(str(body["this_month_income"])) == 0


def test_only_admin_can_toggle_is_test(client, db):
    _g, real, _test = _setup(db)
    _create_user(db, "boss", "Boss12345!", UserRole.admin)
    h = {"Authorization": f"Bearer {_login(client, 'boss', 'Boss12345!')}"}
    res = client.put(f"/students/{real.id}", json={"is_test": True}, headers=h)
    assert res.status_code == 200, res.text
    assert res.json()["is_test"] is True
