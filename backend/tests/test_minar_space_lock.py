"""Space kirishini ommaviy o'chirish/yoqish (hammasi yoki guruh bo'yicha)."""
import pytest

from backend import models
from backend.minar.models import MinarAccount, MinarSession
from backend.tests.test_minar import _minar_env, H, make_student, new_account, login  # noqa: F401

LOCK = '/space/admin/space-lock'


def raw_login(client, creds):
    return client.post('/space/auth/login', json={'studentId': creds['login_id'], 'password': creds['password']})


def test_lock_all_blocks_logins_and_open_sessions_then_restores(client, db, metodist_token, teacher_token):
    a, ca = new_account(client, db, metodist_token, 'Ali One')
    b, cb = new_account(client, db, metodist_token, 'Vali Two')
    manual, cm = new_account(client, db, metodist_token, 'Manual Blocked')
    assert client.patch(f'/space/admin/accounts/{manual.id}', headers=H(metodist_token),
                        json={'is_active': False}).status_code == 200
    login(client, ca)
    assert client.get('/space/students/me/bootstrap').status_code == 200

    # Teacher/anonymous — ruxsat yo'q
    assert client.post(LOCK, headers=H(teacher_token), json={'locked': True}).status_code == 403
    assert client.post(LOCK, json={'locked': True}).status_code == 401

    r = client.post(LOCK, headers=H(metodist_token), json={'locked': True})
    assert r.status_code == 200, r.text
    assert r.json()['all'] is True and r.json()['changed'] == 2 and r.json()['active'] == 0
    # Ochiq sessiya darhol ishlamaydi, login ham
    assert client.get('/space/students/me/bootstrap').status_code == 401
    assert raw_login(client, ca).status_code == 403
    assert raw_login(client, cb).status_code == 403
    assert db.query(MinarSession).count() == 0

    # Qulf paytida ochilgan yangi akkaunt ham o'chiq
    c, cc = new_account(client, db, metodist_token, 'New During Lock')
    assert raw_login(client, cc).status_code == 403

    r = client.post(LOCK, headers=H(metodist_token), json={'locked': False})
    assert r.json()['all'] is False and r.json()['changed'] == 3
    assert raw_login(client, ca).status_code == 200
    assert raw_login(client, cb).status_code == 200
    assert raw_login(client, cc).status_code == 200
    # Qo'lda bloklangan akkaunt o'chiqligicha qoladi
    assert raw_login(client, cm).status_code == 403
    assert client.get(LOCK, headers=H(metodist_token)).json()['suspended'] == 0


def test_group_lock_only_affects_that_group_and_respects_other_locks(client, db, metodist_token):
    a, ca = new_account(client, db, metodist_token, 'Group A Student')
    group_a = db.query(models.Group).one()
    b, cb = new_account(client, db, metodist_token, 'Group B Student')
    group_b = db.query(models.Group).filter(models.Group.id != group_a.id).one()
    both, cboth = new_account(client, db, metodist_token, 'Both Groups', group=group_a)
    db.add(models.GroupStudent(group_id=group_b.id, student_id=both.id)); db.commit()

    r = client.post(LOCK, headers=H(metodist_token), json={'group_id': group_a.id, 'locked': True})
    assert r.status_code == 200 and r.json()['changed'] == 2
    assert [g['group_id'] for g in r.json()['groups']] == [group_a.id]
    assert raw_login(client, ca).status_code == 403
    assert raw_login(client, cboth).status_code == 403
    assert raw_login(client, cb).status_code == 200

    client.post(LOCK, headers=H(metodist_token), json={'group_id': group_b.id, 'locked': True})
    assert raw_login(client, cb).status_code == 403
    # A ochildi, lekin "Both" B guruhida ham — qulflangan qoladi
    r = client.post(LOCK, headers=H(metodist_token), json={'group_id': group_a.id, 'locked': False})
    assert r.json()['changed'] == 1
    assert raw_login(client, ca).status_code == 200
    assert raw_login(client, cboth).status_code == 403
    # Umumiy qulf yoqilsa — guruh qulfini olib tashlash hech kimni ochmaydi
    client.post(LOCK, headers=H(metodist_token), json={'locked': True})
    assert client.post(LOCK, headers=H(metodist_token), json={'group_id': group_b.id, 'locked': False}).json()['changed'] == 0
    assert raw_login(client, cb).status_code == 403
    client.post(LOCK, headers=H(metodist_token), json={'locked': False})
    for creds in (ca, cb, cboth):
        assert raw_login(client, creds).status_code == 200
    assert client.post(LOCK, headers=H(metodist_token), json={'group_id': 999999, 'locked': True}).status_code == 404


def test_group_lock_reapply_covers_new_members(client, db, metodist_token):
    a, ca = new_account(client, db, metodist_token, 'Early Member')
    group = db.query(models.Group).one()
    client.post(LOCK, headers=H(metodist_token), json={'group_id': group.id, 'locked': True})
    late, cl = new_account(client, db, metodist_token, 'Late Outsider')
    assert raw_login(client, cl).status_code == 200
    db.add(models.GroupStudent(group_id=group.id, student_id=late.id)); db.commit()
    r = client.post(LOCK, headers=H(metodist_token), json={'group_id': group.id, 'locked': True})
    assert r.json()['changed'] == 1
    assert raw_login(client, cl).status_code == 403
    rows = {r['student_id']: r for r in client.get('/space/admin/accounts', headers=H(metodist_token)).json()}
    assert rows[late.id]['bulk_suspended'] is True and rows[late.id]['is_active'] is False
