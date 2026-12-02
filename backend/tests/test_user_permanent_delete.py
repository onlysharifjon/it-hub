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
