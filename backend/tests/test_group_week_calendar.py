"""Ta'lim → Kalendar: haftalik guruh jadvali endpointi."""
from datetime import datetime

from backend.models import Group, GroupStudent, ScheduleSlot, Student, UserRole
from backend.tests.conftest import _create_user, _login


def _group(db, name, **kw):
    kw.setdefault("is_active", True)
    g = Group(name=name, stage="foundation", course_price=500000, created_at=datetime.utcnow(), **kw)
    db.add(g); db.commit(); db.refresh(g)
    return g


def _by_name(res):
    return {g["name"]: g for g in res.json()["groups"]}


def test_slots_win_and_schedule_text_falls_back(client, db, metodist_token):
    toq = _group(db, "TOQ-14", schedule="Toq kunlar", lesson_time="14:00")
    juft = _group(db, "JUFT", schedule="Juft kunlar", lesson_time="9:30")
    slot = _group(db, "SLOT", schedule="Toq kunlar", lesson_time="10:00")
    db.add_all([
        ScheduleSlot(group_id=slot.id, day_of_week=2, start_time="16:00", end_time="17:30", room="A1",
                     created_at=datetime.utcnow()),
        ScheduleSlot(group_id=slot.id, day_of_week=6, start_time="11:00", end_time="",
                     created_at=datetime.utcnow()),
    ])
    s = Student(full_name="T", phone1="+998900000010", is_active=True, created_at=datetime.utcnow())
    db.add(s); db.commit()
    db.add(GroupStudent(group_id=toq.id, student_id=s.id, joined_at=datetime(2026, 9, 1))); db.commit()

    res = client.get("/groups/week-calendar", headers={"Authorization": f"Bearer {metodist_token}"})
    assert res.status_code == 200
    groups = _by_name(res)

    assert [(x["day_of_week"], x["start_time"], x["end_time"], x["estimated"]) for x in groups["TOQ-14"]["sessions"]] == [
        (1, "14:00", "15:00", True), (3, "14:00", "15:00", True), (5, "14:00", "15:00", True)]
    assert groups["TOQ-14"]["student_count"] == 1
    assert [x["day_of_week"] for x in groups["JUFT"]["sessions"]] == [2, 4, 6]
    assert groups["JUFT"]["sessions"][0]["start_time"] == "09:30"
    # Strukturaviy slot bo'lsa — schedule matni e'tiborga olinmaydi.
    assert groups["SLOT"]["sessions"] == [
        {"day_of_week": 2, "start_time": "16:00", "end_time": "17:30", "room": "A1", "estimated": False, "source": "slot"},
        {"day_of_week": 6, "start_time": "11:00", "end_time": "12:00", "room": None, "estimated": True, "source": "slot"},
    ]


def test_unscheduled_and_archived(client, db, metodist_token):
    _group(db, "NO-TIME", schedule="Toq kunlar")
    _group(db, "NO-DAYS", schedule="keyin", lesson_time="12:00")
    _group(db, "ARCHIVED", schedule="Toq kunlar", lesson_time="12:00", is_active=False)
    groups = _by_name(client.get("/groups/week-calendar", headers={"Authorization": f"Bearer {metodist_token}"}))
    assert groups["NO-TIME"]["sessions"] == []
    assert groups["NO-DAYS"]["sessions"] == []
    assert "ARCHIVED" not in groups


def test_teacher_sees_only_own_groups_and_audit_is_forbidden(client, db, teacher_user, teacher_token):
    _group(db, "MINE", schedule="Toq kunlar", lesson_time="15:00", teacher_id=teacher_user.id)
    _group(db, "OTHER", schedule="Toq kunlar", lesson_time="15:00")
    res = client.get("/groups/week-calendar", headers={"Authorization": f"Bearer {teacher_token}"})
    assert res.status_code == 200
    assert list(_by_name(res)) == ["MINE"]

    _create_user(db, "auditor", "auditor123", UserRole.audit)
    audit_token = _login(client, "auditor", "auditor123")
    assert client.get("/groups/week-calendar", headers={"Authorization": f"Bearer {audit_token}"}).status_code == 403
