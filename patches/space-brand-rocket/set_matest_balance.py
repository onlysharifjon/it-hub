"""Set only the existing MATEST test account to 5,000 coins, preserving its history."""
import json
from datetime import datetime

from sqlalchemy import text
from backend import tz
from backend.database import SessionLocal
from backend.minar.models import MinarAccount, MinarLedger
from backend.minar.service import balance_and_earned

TARGET = 5000
REFERENCE = "admin-adjust:MATEST:5000:20261109-brand-rocket"

with SessionLocal() as db:
    with db.begin():
        # Freeze coin writes while calculating the adjustment so purchases or
        # rewards cannot race the requested exact balance.
        db.execute(text("LOCK TABLE coin_transactions, minar_ledger IN SHARE ROW EXCLUSIVE MODE"))
        account = db.query(MinarAccount).filter(MinarAccount.login_id == "MATEST").with_for_update().one()
        assert account.is_test, "MATEST must be the existing test account"
        before, _ = balance_and_earned(db, account)
        previous = db.query(MinarLedger).filter_by(account_id=account.id, ref_key=REFERENCE).first()
        if previous:
            print(json.dumps({"login": account.login_id, "already_applied": True, "balance": before}))
        else:
            delta = TARGET - before
            if delta:
                db.add(MinarLedger(
                    account_id=account.id, ref_key=REFERENCE, kind="reward",
                    title="Test balansini 5 000 coinga tenglash", amount=delta,
                    local_date=tz.today().isoformat(), created_at=datetime.utcnow(),
                ))
                db.flush()
            after, _ = balance_and_earned(db, account)
            assert after == TARGET, f"Unexpected balance: {after}"
            print(json.dumps({"login": account.login_id, "before": before, "adjustment": delta, "balance": after}))
    # Read again after the commit to verify persisted state.
    db.expire_all()
    assert balance_and_earned(db, account)[0] == TARGET
