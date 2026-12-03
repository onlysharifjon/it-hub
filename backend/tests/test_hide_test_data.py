"""Test ma'lumotlar (test talaba / test guruh) CRM ro'yxatlarida umuman ko'rinmaydi."""
from datetime import datetime

from backend.models import Group, GroupStudent, Student
from backend.tests.conftest import _create_user, _login
from backend.models import UserRole


def _seed(db):
    real = Group(name="REAL-1", stage="foundation", course_price=500000, is_active=True,
                 schedule="Toq kunlar", lesson_time="14:00", created_at=datetime.utcnow())
    test = Group(name="TEST guruh", stage="foundation", course_price=500000, is_active=True, is_test=True,
                 schedule="Toq kunlar", lesson_time="14:00", created_at=datetime.utcnow())
    s_real = Student(full_name="Haqiqiy Talaba", phone1="+998900000101", is_active=True, created_at=datetime.utcnow())
    s_test = Student(full_name="TEST — App Review Farzand", phone1="+998900000102", is_active=True,
                     is_test=True, created_at=datetime.utcnow())
    db.add_all([real, test, s_real, s_test]); db.commit()
    db.add_all([GroupStudent(group_id=real.id, student_id=s_real.id, joined_at=datetime(2026, 9, 1)),
                GroupStudent(group_id=test.id, student_id=s_test.id, joined_at=datetime(2026, 9, 1))])
    db.commit()
    return real, test, s_real, s_test


def test_lists_hide_test_students_and_groups(client, db, metodist_token):
    real, test, s_real, s_test = _seed(db)
    h = {"Authorization": f"Bearer {metodist_token}"}

    students = [s["full_name"] for s in client.get("/students", headers=h).json()["items"]]
    assert students == ["Haqiqiy Talaba"]
    searched = client.get("/students", params={"search": "TEST"}, headers=h).json()["items"]
    assert searched == []

    for params in ({}, {"is_active": True}, {"schedule": "Toq kunlar"}):
        names = [g["name"] for g in client.get("/groups", params=params, headers=h).json()["items"]]
        assert names == ["REAL-1"], params

    cal = [g["name"] for g in client.get("/groups/week-calendar", headers=h).json()["groups"]]
    assert cal == ["REAL-1"]


def test_today_and_teacher_views_hide_test_groups(client, db):
    teacher = _create_user(db, "ustoz", "ustoz12345", UserRole.teacher)
    real, test, *_ = _seed(db)
    real.teacher_id = teacher.id; test.teacher_id = teacher.id; db.commit()
    h = {"Authorization": f"Bearer {_login(client, 'ustoz', 'ustoz12345')}"}

    # 2026-11-30 — Dushanba (Toq kunlar)
    today = client.get("/attendance/today", params={"target_date": "2026-11-30"}, headers=h)
    assert today.status_code == 200, today.text
    body = today.json()
    items = body if isinstance(body, list) else body.get("groups", body.get("items", []))
    assert [g["name"] for g in items] == ["REAL-1"]

    dash = client.get("/teacher/dashboard", headers=h)
    assert dash.status_code == 200, dash.text
    assert "TEST guruh" not in dash.text


def test_test_group_still_reachable_directly(client, db, metodist_token):
    """Yashirish o'chirish emas: App Review / Space akkauntlari ishlashda davom etadi."""
    _, test, _, s_test = _seed(db)
    h = {"Authorization": f"Bearer {metodist_token}"}
    assert client.get(f"/groups/{test.id}", headers=h).status_code == 200
    assert client.get(f"/students/{s_test.id}", headers=h).status_code == 200
