"""Arxivlangan talabalar guruh davomat ro'yxatida va bugungi darslar sonida ko'rinmaydi."""
from datetime import date, datetime

from backend.models import Group, GroupStudent, Student


def _mk_student(db, name, phone, archived=False):
    s = Student(full_name=name, phone1=phone, is_active=not archived, is_archived=archived,
                created_at=datetime.utcnow())
    db.add(s); db.commit(); db.refresh(s)
    return s


def _mk_group(db, teacher, schedule):
    g = Group(name="S010", stage="foundation", course_price=700000, is_active=True,
              teacher_id=teacher.id, schedule=schedule, created_at=datetime.utcnow())
    db.add(g); db.commit(); db.refresh(g)
    return g


def test_archived_students_hidden_from_attendance_and_today_count(client, db, teacher_user, teacher_token):
    # 2026-12-21 — Dushanba (wd=0). Jadval: "Du/Chor/Juma" -> bugun dars bor.
    today = date(2026, 12, 21)
    g = _mk_group(db, teacher_user, "Du/Chor/Juma")
    active = _mk_student(db, "Faol talaba", "+998900000001")
    archived = _mk_student(db, "Arxiv talaba", "+998900000002", archived=True)
    db.add(GroupStudent(group_id=g.id, student_id=active.id, joined_at=datetime(2026, 9, 1)))
    db.add(GroupStudent(group_id=g.id, student_id=archived.id, joined_at=datetime(2026, 9, 1)))
    db.commit()

    headers = {"Authorization": f"Bearer {teacher_token}"}

    res = client.get(f"/groups/{g.id}/attendance", params={"month": 12, "year": 2026}, headers=headers)
    assert res.status_code == 200
    names = [s["student_name"] for s in res.json()["students"]]
    assert names == ["Faol talaba"]

    res = client.get("/attendance/today", params={"target_date": today.isoformat()}, headers=headers)
    assert res.status_code == 200
    rows = [r for r in res.json() if r["id"] == g.id]
    assert rows and rows[0]["student_count"] == 1
