"""Guruh o'quvchilariga bir martada, har biriga o'z miqdorida coin berish (/coins/give-group)."""
import pytest
from backend import models
from backend.main import _award_coins
from backend.reward_policy import student_used
from backend.tests.test_reward_policy import classroom  # noqa: F401
from backend.tests.conftest import _create_user, _login


_TOKENS = {}


@pytest.fixture(autouse=True)
def _fresh_tokens():
    _TOKENS.clear()


def headers(client, name):
    # Login rate-limit'iga urilmaslik uchun token bir marta olinadi
    key = name
    if key not in _TOKENS:
        _TOKENS[key] = _login(client, name, 'pass123')
    return {'Authorization': 'Bearer ' + _TOKENS[key]}


def add_students(db, group, n):
    out = []
    for i in range(n):
        st = models.Student(full_name=f'Bulk {i}', phone1='000', is_active=True, is_archived=False)
        db.add(st); db.flush()
        db.add(models.GroupStudent(student_id=st.id, group_id=group.id))
        out.append(st)
    db.commit()
    return out


def give(client, group_id, items, reason='Uy vazifasi: 3-dars', user='coin-teacher'):
    return client.post('/coins/give-group', headers=headers(client, user), json={
        'group_id': group_id, 'reason': reason,
        'items': [{'student_id': sid, 'amount': amount} for sid, amount in items]})


def test_different_amount_per_student(client, db, classroom):
    teacher, student, group = classroom
    a, b = add_students(db, group, 2)
    r = give(client, group.id, [(student.id, 3), (a.id, 10), (b.id, 7)])
    assert r.status_code == 201, r.text
    body = r.json()
    assert body['given'] == 3 and body['total_amount'] == 20 and body['skipped'] == []
    assert (student_used(db, student.id), student_used(db, a.id), student_used(db, b.id)) == (3, 10, 7)


def test_only_listed_students_get_coins(client, db, classroom):
    teacher, student, group = classroom
    a, = add_students(db, group, 1)
    r = give(client, group.id, [(a.id, 4)])
    assert r.status_code == 201, r.text
    assert r.json()['given'] == 1
    assert student_used(db, student.id) == 0 and student_used(db, a.id) == 4


def test_student_over_limit_is_skipped(client, db, classroom):
    teacher, student, group = classroom
    other, = add_students(db, group, 1)
    _award_coins(db, teacher, student_id=student.id, group_id=group.id, amount=68, reason='Vazifa'); db.commit()
    r = give(client, group.id, [(student.id, 5), (other.id, 5)])
    assert r.status_code == 201, r.text
    body = r.json()
    assert body['given'] == 1
    assert [s['student_id'] for s in body['skipped']] == [student.id]
    assert student_used(db, other.id) == 5 and student_used(db, student.id) == 68


def test_nobody_eligible_saves_nothing(client, db, classroom):
    teacher, student, group = classroom
    _award_coins(db, teacher, student_id=student.id, group_id=group.id, amount=70, reason='Vazifa'); db.commit()
    r = give(client, group.id, [(student.id, 1)])
    assert r.status_code == 400
    assert student_used(db, student.id) == 70


def test_invalid_requests_rejected(client, db, classroom):
    teacher, student, group = classroom
    other = _create_user(db, 'other-bulk', 'pass123', models.UserRole.teacher)
    foreign = models.Group(name='Foreign bulk', teacher_id=other.id, is_active=True)
    db.add(foreign); db.flush()
    outsider, = add_students(db, foreign, 1)
    assert give(client, foreign.id, [(outsider.id, 1)]).status_code == 403
    assert give(client, group.id, [(student.id, 1), (outsider.id, 1)]).status_code == 400
    assert give(client, group.id, [(student.id, 1), (student.id, 2)]).status_code == 400
    assert give(client, group.id, [(student.id, 71)]).status_code == 422
    assert give(client, group.id, [(student.id, 0)]).status_code == 422
    assert give(client, group.id, []).status_code == 422
    assert give(client, group.id, [(student.id, 1)], reason='Davomat:1:2:x').status_code == 400
    assert student_used(db, student.id) == 0
