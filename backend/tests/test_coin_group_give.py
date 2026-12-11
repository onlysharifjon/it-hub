"""Butun guruhga bir martada coin berish (/coins/give-group)."""
from backend import models
from backend.main import _award_coins
from backend.reward_policy import student_used
from backend.tests.test_reward_policy import classroom  # noqa: F401
from backend.tests.conftest import _create_user, _login


def headers(client, name):
    return {'Authorization': 'Bearer ' + _login(client, name, 'pass123')}


def add_students(db, group, n):
    out = []
    for i in range(n):
        st = models.Student(full_name=f'Bulk {i}', phone1='000', is_active=True, is_archived=False)
        db.add(st); db.flush()
        db.add(models.GroupStudent(student_id=st.id, group_id=group.id))
        out.append(st)
    db.commit()
    return out


def test_gives_whole_group_at_once(client, db, classroom):
    teacher, student, group = classroom
    others = add_students(db, group, 2)
    r = client.post('/coins/give-group', headers=headers(client, 'coin-teacher'),
                    json={'group_id': group.id, 'amount': 5, 'reason': 'Uy vazifasi: 3-dars'})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body['given'] == 3 and body['total_amount'] == 15 and body['skipped'] == []
    for st in [student, *others]:
        assert student_used(db, st.id) == 5


def test_selected_students_only(client, db, classroom):
    teacher, student, group = classroom
    others = add_students(db, group, 2)
    r = client.post('/coins/give-group', headers=headers(client, 'coin-teacher'),
                    json={'group_id': group.id, 'student_ids': [others[0].id, others[1].id], 'amount': 4, 'reason': 'Test: 1'})
    assert r.status_code == 201, r.text
    assert r.json()['given'] == 2
    assert student_used(db, student.id) == 0


def test_student_over_limit_is_skipped(client, db, classroom):
    teacher, student, group = classroom
    other, = add_students(db, group, 1)
    _award_coins(db, teacher, student_id=student.id, group_id=group.id, amount=68, reason='Vazifa'); db.commit()
    r = client.post('/coins/give-group', headers=headers(client, 'coin-teacher'),
                    json={'group_id': group.id, 'amount': 5, 'reason': 'Uy vazifasi: x'})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body['given'] == 1
    assert [s['student_id'] for s in body['skipped']] == [student.id]
    assert student_used(db, other.id) == 5 and student_used(db, student.id) == 68


def test_nobody_eligible_saves_nothing(client, db, classroom):
    teacher, student, group = classroom
    _award_coins(db, teacher, student_id=student.id, group_id=group.id, amount=70, reason='Vazifa'); db.commit()
    r = client.post('/coins/give-group', headers=headers(client, 'coin-teacher'),
                    json={'group_id': group.id, 'amount': 1, 'reason': 'Uy vazifasi: x'})
    assert r.status_code == 400
    assert student_used(db, student.id) == 70


def test_foreign_group_and_outsiders_rejected(client, db, classroom):
    teacher, student, group = classroom
    other = _create_user(db, 'other-bulk', 'pass123', models.UserRole.teacher)
    foreign = models.Group(name='Foreign bulk', teacher_id=other.id, is_active=True)
    db.add(foreign); db.flush()
    outsider, = add_students(db, foreign, 1)
    h = headers(client, 'coin-teacher')
    r = client.post('/coins/give-group', headers=h, json={'group_id': foreign.id, 'amount': 1, 'reason': 'x'})
    assert r.status_code == 403
    r = client.post('/coins/give-group', headers=h,
                    json={'group_id': group.id, 'student_ids': [student.id, outsider.id], 'amount': 1, 'reason': 'x'})
    assert r.status_code == 400
    assert student_used(db, student.id) == 0
    r = client.post('/coins/give-group', headers=h, json={'group_id': group.id, 'amount': 1, 'reason': 'Davomat:1:2:x'})
    assert r.status_code == 400
