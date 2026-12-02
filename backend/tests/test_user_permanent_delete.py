import json
import os

from backend.models import User, UserRole
from backend.tests.conftest import _create_user, _login


def test_permanent_delete_writes_backup_to_data_dir(client, db):
    admin = _create_user(db, "boss", "Secret123!", UserRole.admin)
    victim = _create_user(db, "victim", "Secret123!", UserRole.teacher)
    victim_id = victim.id
    token = _login(client, "boss", "Secret123!")

    res = client.delete(f"/users/{victim_id}/permanent",
                        headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200, res.text
    backup_file = res.json()["backup_file"]

    path = os.path.join(os.environ["DELETED_USERS_BACKUP_DIR"], backup_file)
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    assert data["user"]["username"] == "victim"
    assert data["deleted_by"] == admin.username
    db.expire_all()
    assert db.get(User, victim_id) is None


def test_permanent_delete_archives_user_with_history(client, db):
    from backend.models import AuditLog
    _create_user(db, "boss", "Secret123!", UserRole.admin)
    victim = _create_user(db, "victim", "Secret123!", UserRole.teacher)
    victim_id = victim.id
    db.add(AuditLog(entity_type="user", entity_id=victim_id, action="update",
                    changed_by_id=victim_id))
    db.commit()
    token = _login(client, "boss", "Secret123!")
    victim_token = _login(client, "victim", "Secret123!")

    res = client.delete(f"/users/{victim_id}/permanent",
                        headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200, res.text
    if db.bind.dialect.name != "postgresql":
        return  # SQLite testlarida FK o'chiq — arxiv yo'li faqat Postgres'da sinaladi
    assert res.json()["mode"] == "archived"

    db.expire_all()
    u = db.get(User, victim_id)
    assert u is not None and not u.is_active
    assert u.username.startswith("__deleted_") and u.phone is None
    assert db.query(AuditLog).filter_by(changed_by_id=victim_id).count() >= 1

    auth = {"Authorization": f"Bearer {token}"}
    listed = client.get("/users", headers=auth).json()
    assert victim_id not in [x["id"] for x in listed]
    assert client.post("/auth/login",
                       json={"username": "victim", "password": "Secret123!"}).status_code == 401
    assert client.get("/auth/me",
                      headers={"Authorization": f"Bearer {victim_token}"}).status_code == 401


def test_cannot_delete_bootstrap_admin(client, db, monkeypatch):
    from backend import main
    monkeypatch.setattr(main, "ADMIN_PASSWORD", "x")
    monkeypatch.setattr(main, "ADMIN_USERNAME", "root")
    _create_user(db, "boss", "Secret123!", UserRole.admin)
    root = _create_user(db, "root", "Secret123!", UserRole.admin)
    token = _login(client, "boss", "Secret123!")
    res = client.delete(f"/users/{root.id}/permanent",
                        headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 400
