"""Private timed typing replays. Only progress positions are retained in the record."""
import json
import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter, Body, Depends, Response
from sqlalchemy import Column, DateTime, ForeignKey, Integer, Text, or_
from sqlalchemy.orm import Session

from .. import security
from ..database import Base, get_db
from ..wallet import account_transaction
from . import auth, games
from .errors import MinarError
from .models import MinarAccount, MinarGameSession

GAME = 'arena_record'
MAX_MS = 180_000
MAX_EVENTS = 4096
MAX_CPS = 22
router = APIRouter(prefix='/arena/record')
Account = Depends(auth.current_account)


class MinarArenaRecord(Base):
    __tablename__ = 'minar_arena_records'
    account_id = Column(Integer, ForeignKey('minar_accounts.id', ondelete='CASCADE'), primary_key=True)
    prompt = Column(Text, nullable=False)
    best_ms = Column(Integer)
    best_trace = Column(Text)
    updated_at = Column(DateTime)


def card(acc, record):
    prompt = record.prompt if record else games.battle_text(acc.course, acc.id)
    best = None
    if record and record.best_ms is not None:
        best = {'ms': record.best_ms, 'trace': json.loads(record.best_trace)}
    return {'prompt': prompt, 'best': best, 'limitMs': MAX_MS}


def validate_trace(trace, length, wall_ms):
    """Check adjacent cursor movements, active duration, and a burst-tolerant typing limit."""
    invalid = 'Yozish yozuvi tekshiruvdan o‘tmadi. Qayta poyga boshlang.'
    if not isinstance(trace, list) or not length <= len(trace) <= MAX_EVENTS:
        raise MinarError(400, invalid)
    old_pos = old_ms = 0
    budget = 10.0
    for item in trace:
        if not isinstance(item, list) or len(item) != 2 or any(type(n) is not int for n in item):
            raise MinarError(400, invalid)
        ms, pos = item
        if not old_ms <= ms <= MAX_MS or not 0 <= pos <= length or abs(pos-old_pos) > 1 or old_pos == length:
            raise MinarError(400, invalid)
        budget = min(10.0, budget + (ms-old_ms)*MAX_CPS/1000) - 1
        if budget < 0:
            raise MinarError(400, invalid)
        old_ms, old_pos = ms, pos
    if old_pos != length or old_ms < (length - 1) * 1000 / MAX_CPS or old_ms > wall_ms + 250:
        raise MinarError(400, invalid)
    return old_ms


@router.get('')
def overview(response: Response, acc: MinarAccount = Account, db: Session = Depends(get_db)):
    response.headers['Cache-Control'] = 'private, no-store'
    return card(acc, db.get(MinarArenaRecord, acc.id))


@router.post('/start')
def start(acc: MinarAccount = Account, db: Session = Depends(get_db)):
    if not security.rate_limit_ok(f'arena-record-start:{acc.id}', limit=20, window=60):
        raise MinarError(429, 'Biroz kutib, qayta urinib ko‘r.')
    with account_transaction(db, acc):
        record = db.get(MinarArenaRecord, acc.id)
        if record is None:
            record = MinarArenaRecord(account_id=acc.id, prompt=games.battle_text(acc.course, acc.id))
            db.add(record)
        now = datetime.utcnow()
        db.query(MinarGameSession).filter(MinarGameSession.account_id == acc.id,
            MinarGameSession.game == GAME, MinarGameSession.started_at < now-timedelta(days=1)).delete(synchronize_session=False)
        row = MinarGameSession(id=uuid.uuid4().hex, account_id=acc.id, game=GAME,
            course=acc.course, seed=0, started_at=now, state=json.dumps({'opponentMs': record.best_ms}))
        db.add(row)
        answer = {**card(acc, record), 'id': row.id}
        db.commit()
    return answer


@router.post('/finish')
def finish(payload: dict = Body(...), acc: MinarAccount = Account, db: Session = Depends(get_db)):
    from .arena_history import write_entry
    sid = payload.get('id')
    if not isinstance(sid, str) or len(sid) != 32:
        raise MinarError(400, 'Poyga raqami noto‘g‘ri.')
    with account_transaction(db, acc):
        row = db.query(MinarGameSession).filter_by(id=sid, account_id=acc.id, game=GAME).with_for_update().first()
        if not row:
            raise MinarError(404, 'Poyga topilmadi.')
        state = json.loads(row.state)
        if row.finished_at:
            return state['receipt']
        now = datetime.utcnow()
        if now - row.started_at > games.SESSION_TTL:
            raise MinarError(410, 'Poyga vaqti tugadi. Qayta boshla.')
        record = db.get(MinarArenaRecord, acc.id)
        if record is None or payload.get('text') != record.prompt:
            raise MinarError(400, 'Matn to‘liq yozilishi kerak.')
        trace = payload.get('trace')
        ms = validate_trace(trace, len(record.prompt), (now-row.started_at).total_seconds()*1000)
        updated = db.query(MinarArenaRecord).filter(MinarArenaRecord.account_id == acc.id,
            or_(MinarArenaRecord.best_ms.is_(None), MinarArenaRecord.best_ms > ms)).update({
                'best_ms': ms, 'best_trace': json.dumps(trace, separators=(',', ':')), 'updated_at': now},
                synchronize_session=False)
        db.refresh(record)
        receipt = {'ms': ms, 'bestMs': record.best_ms, 'improved': bool(updated), 'opponentMs': state['opponentMs']}
        write_entry(db, acc.id, match_id=sid, mode='record', outcome='best' if updated else 'finished',
                    own_score=ms, opponent_score=state['opponentMs'], opponents=[], review=[], finished_at=now)
        row.finished_at = now
        row.state = json.dumps({'receipt': receipt})
        db.commit()
        return receipt
