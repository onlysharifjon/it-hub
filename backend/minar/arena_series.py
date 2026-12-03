"""Persistent multi-round contests. All clocks, questions, handoffs and scores are server-owned."""
import json
import secrets
import time
import uuid
from contextlib import nullcontext
from datetime import datetime, timedelta
from threading import RLock

from fastapi import APIRouter, Body, Depends, Response
from sqlalchemy import text as sql_text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import models, security
from ..database import get_db
from . import auth, games, study
from .arena_series_models import ArenaContest as Contest, ArenaContestSeat as Seat
from .errors import MinarError
from .models import MinarAccount
from .service import public_name

router = APIRouter(prefix='/arena/contests')
Account = Depends(auth.current_account)
Database = Depends(get_db)
SQLITE_LOCK = RLock()
CAPACITY = {'series': 2, 'relay': 4}
INTRO = 2200
TYPING_MS = 32000
QUIZ_MS = 35000
FINAL_MS = 18000
ANSWER_GAP = 300
ALPHABET = '23456789ABCDEFGHJKLMNPQRSTUVWXYZ'


def clock():
    return int(time.time() * 1000)


def require(ok, message, status=409):
    if not ok:
        raise MinarError(status, message)


def limited(acc, key, count):
    require(security.rate_limit_ok(f'arena-contest-{key}:{acc.id}', limit=count, window=60),
            'Juda ko‘p so‘rov. Biroz kuting.', 429)


def member_rows(db, room):
    return db.query(Seat).filter_by(contest_id=room.id).order_by(Seat.seat).all()


def active(db, acc, kind):
    return db.query(Contest).join(Seat).filter(
        Seat.account_id == acc.id, Contest.kind == kind, Contest.status.in_(('waiting', 'playing')),
        Contest.expires_at > datetime.utcnow(),
    ).order_by(Contest.created_at.desc()).first()


def transaction_lock(db):
    # Each PostgreSQL mutation locks its contest row until commit. SQLite has
    # no SELECT FOR UPDATE, so serialize it within the local preview worker.
    return SQLITE_LOCK if db.get_bind().dialect.name == 'sqlite' else nullcontext()


def lock_registration(db, acc):
    # An independent registration key avoids taking the account row before a
    # contest row. Reward settlement acquires participant rows in the opposite
    # order, and another contest of the same pupil may be settling concurrently.
    if db.get_bind().dialect.name == 'postgresql':
        db.execute(sql_text('SELECT pg_advisory_xact_lock(162728014, :aid)'), {'aid': acc.id})


def get_room(db, code):
    return db.query(Contest).filter_by(code=code.upper()).populate_existing().with_for_update().first()


def who(members, acc):
    seat = next((m.seat for m in members if m.account_id == acc.id), None)
    require(seat is not None, 'Bu xona topilmadi.', 404)
    return seat


def roster(db, members):
    profiles = dict((a.id, (public_name(name), a.character))
                    for a, name in db.query(MinarAccount, models.Student.full_name)
                    .join(models.Student, models.Student.id == MinarAccount.student_id)
                    .filter(MinarAccount.id.in_([m.account_id for m in members])))
    return [{'seat': m.seat, 'team': m.seat % 2, 'name': profiles[m.account_id][0],
             'character': profiles[m.account_id][1]} for m in members]


def save(db, room, state):
    room.state = json.dumps(state, ensure_ascii=False, separators=(',', ':'))
    room.version += 1
    db.flush()


def new_leg(state, number, now):
    relay = state['kind'] == 'relay'
    stage = 'relay' if relay else ('typing', 'quiz', 'decider')[number]
    start = now + INTRO
    duration = {'typing': TYPING_MS, 'quiz': QUIZ_MS, 'decider': FINAL_MS, 'relay': TYPING_MS + QUIZ_MS}[stage]
    state['leg'] = {'number': number, 'stage': stage, 'start': start, 'end': start + duration,
                    'typed': ['', ''], 'typeAt': [None, None], 'answers': [[], []],
                    'lastAnswer': [0, 0], 'handoff': [None, None]}


def quiz_set(state):
    n = state['leg']['number']
    if state['kind'] == 'relay':
        return state['questions'][n * 2:n * 2 + 2]
    if n == 1:
        return state['questions'][:3]
    return state['questions'][3:4] if n == 2 else []


def positions(state, team):
    """Both teammates have a typing and a quiz assignment after the second leg."""
    if state['kind'] == 'series':
        return team, team
    lead = 2 * state['leg']['number']
    return team + lead, team + 2 - lead


def role_at(state, seat):
    leg, team = state['leg'], seat % 2
    typer, solver = positions(state, team)
    if leg['stage'] == 'relay':
        if leg['handoff'][team] is None:
            return 'typing' if typer == seat else 'onDeck'
        if len(leg['answers'][team]) >= len(quiz_set(state)):
            return 'finished'
        return 'quiz' if solver == seat else 'watching'
    if leg['stage'] == 'typing':
        return 'finished' if leg['typeAt'][team] is not None else 'typing'
    return 'finished' if len(leg['answers'][team]) >= len(quiz_set(state)) else 'quiz'


def correct_chars(text, target):
    return sum(a == b for a, b in zip(text, target))


def measures(state):
    leg = state['leg']
    target = state['texts'][leg['number']] if leg['stage'] in ('typing', 'relay') else ''
    questions = quiz_set(state)
    return [{'chars': correct_chars(leg['typed'][t], target), 'length': len(target),
             'answered': len(leg['answers'][t]), 'questions': len(questions),
             'correct': sum(q['answer'] == a for q, a in zip(questions, leg['answers'][t]))}
            for t in range(2)]


def leg_scores(state, progress):
    stage = state['leg']['stage']
    if stage == 'typing':
        return [p['chars'] for p in progress]
    if stage == 'relay':
        return [round(100 * p['chars'] / p['length']) + 50 * p['correct'] for p in progress]
    return [p['correct'] for p in progress]


def leg_outcome(state, scores):
    if scores[0] != scores[1]:
        return 0 if scores[0] > scores[1] else 1
    if state['leg']['stage'] == 'typing':
        a, b = state['leg']['typeAt']
        if a is not None and b is not None and abs(a - b) > 500:
            return 0 if a < b else 1
    return None


def close_leg(db, room, members, state, timepoint):
    leg = state['leg']
    raw = leg_scores(state, measures(state))
    winner = leg_outcome(state, raw)
    summary = {'stage': leg['stage'], 'scores': raw, 'winner': winner}
    if leg['stage'] == 'typing' and all(finish is not None for finish in leg['typeAt']):
        summary['elapsedMs'] = [finish - leg['start'] for finish in leg['typeAt']]
    state['rounds'].append(summary)
    for team in range(2):
        if state['kind'] == 'relay':
            state['totals'][team] += raw[team]
        else:
            state['totals'][team] += int(winner == team)
        _, solver = positions(state, team)
        answers = leg['answers'][team]
        for i, q in enumerate(quiz_set(state)):
            choice = answers[i] if i < len(answers) else None
            if choice != q['answer']:
                state['review'][solver].append({'q': q['q'], 'selected': q['options'][choice] if choice is not None else None,
                                                'correct': q['options'][q['answer']], 'explanation': q.get('explain', ''),
                                                'contentId': q['contentId']})
    if leg['number'] == 0 or (state['kind'] == 'series' and leg['number'] == 1 and state['totals'][0] == state['totals'][1]):
        new_leg(state, leg['number'] + 1, timepoint)
        return
    from .arena_history import write_entry
    room.status = 'finished'
    a, b = state['totals']
    state['winner'] = None if a == b else int(b > a)
    for m in sorted(members, key=lambda member: member.account_id):
        team = m.seat % 2
        result = 'draw' if state['winner'] is None else 'win' if team == state['winner'] else 'loss'
        write_entry(db, m.account_id, match_id=room.id, mode=room.kind, outcome=result,
                    own_score=state['totals'][team], opponent_score=state['totals'][1-team],
                    opponents=[p['name'] for p in state['roster'] if p['team'] != team],
                    review=state['review'][m.seat], finished_at=datetime.utcfromtimestamp(timepoint / 1000))


def advance(db, room, members, state, now):
    changed = False
    while room.status == 'playing':
        leg = state['leg']
        if leg['stage'] == 'relay' and now >= leg['start'] + TYPING_MS:
            for t in range(2):
                if leg['handoff'][t] is None:
                    leg['handoff'][t] = leg['start'] + TYPING_MS
                    changed = True
        done = (all(v is not None for v in leg['typeAt']) if leg['stage'] == 'typing'
                else all(len(a) == len(quiz_set(state)) for a in leg['answers']))
        if not done and now < leg['end']:
            break
        close_leg(db, room, members, state, min(now, leg['end']))
        changed = True
    return changed


def snapshot(db, room, acc, members, state, now):
    seat = who(members, acc)
    data = {'code': room.code, 'kind': room.kind, 'status': room.status, 'version': room.version, 'me': seat,
            'host': room.host_id == acc.id, 'capacity': CAPACITY[room.kind], 'now': now,
            'roster': state.get('roster') or roster(db, members), 'rounds': state.get('rounds', []),
            'totals': state.get('totals', [0, 0])}
    if room.status == 'finished':
        return {**data, 'winner': state['winner'], 'review': state['review'][seat], 'matchId': room.id}
    if room.status != 'playing':
        return data
    leg = state['leg']
    team = seat % 2
    task = role_at(state, seat)
    # Expose completion counters while a round is live without revealing
    # whether either team's just-selected option was correct.
    progress = [{key: value for key, value in team_stats.items() if key != 'correct'}
                for team_stats in measures(state)]
    data.update(number=leg['number'], stage=leg['stage'], start=leg['start'], end=leg['end'], task=task,
                progress=progress, handoff=[v is not None for v in leg['handoff']])
    if now >= leg['start']:
        if task == 'typing':
            data.update(text=state['texts'][leg['number']], typed=leg['typed'][team])
            if leg['stage'] == 'relay':
                data['taskEnd'] = leg['start'] + TYPING_MS
        elif task == 'quiz':
            index = len(leg['answers'][team])
            q = quiz_set(state)[index]
            data.update(question={'q': q['q'], 'options': q['options'], 'topic': q['topic'], 'index': index})
    return data


def settle_snapshot(db, room, acc, members, state, now):
    # Build the response before releasing the row. With expire_on_commit an
    # intervening move could otherwise combine a new status with old state.
    payload = snapshot(db, room, acc, members, state, now)
    db.commit()
    return payload


def get_active(db, acc, kind):
    require(kind in CAPACITY, 'Noma’lum bellashuv turi.', 400)
    room = active(db, acc, kind)
    if not room:
        return None
    return snapshot(db, room, acc, member_rows(db, room), json.loads(room.state), clock())


@router.get('/current/{kind}')
def current(kind: str, response: Response, acc: MinarAccount = Account, db: Session = Database):
    response.headers['Cache-Control'] = 'no-store'
    return get_active(db, acc, kind)


@router.post('')
def create(payload: dict = Body(...), acc: MinarAccount = Account, db: Session = Database):
    kind = payload.get('kind')
    require(isinstance(kind, str) and kind in CAPACITY, 'Noma’lum bellashuv turi.', 400)
    limited(acc, 'create', 12)
    with transaction_lock(db):
        lock_registration(db, acc)
        old = get_active(db, acc, kind)
        if old:
            return old
        for _ in range(6):
            code = ''.join(secrets.choice(ALPHABET) for _ in range(7))
            room = Contest(id=uuid.uuid4().hex, code=code, kind=kind, host_id=acc.id, status='waiting',
                           state='{}', expires_at=datetime.utcnow()+timedelta(minutes=25), version=1)
            try:
                with db.begin_nested():
                    db.add(room)
                    db.flush()
                break
            except IntegrityError:
                if not db.query(Contest.id).filter_by(code=code).first():
                    raise
        else:
            raise MinarError(503, 'Xona yaratib bo‘lmadi.')
        member = Seat(contest_id=room.id, account_id=acc.id, seat=0)
        db.add(member)
        return settle_snapshot(db, room, acc, [member], {}, clock())


@router.post('/{code}/join')
def join(code: str, payload: dict = Body(...), acc: MinarAccount = Account, db: Session = Database):
    limited(acc, 'join', 30)
    with transaction_lock(db):
        lock_registration(db, acc)
        room = get_room(db, code)
        require(room and room.kind == payload.get('kind') and room.expires_at > datetime.utcnow(), 'Xona topilmadi.', 404)
        members = member_rows(db, room)
        if not any(m.account_id == acc.id for m in members):
            require(room.status == 'waiting' and len(members) < CAPACITY[room.kind], 'Xona to‘lgan yoki boshlangan.')
            require(not active(db, acc, room.kind), 'Avval ochiq xonangizdan chiqing.')
            seat = next(i for i in range(CAPACITY[room.kind]) if i not in {p.seat for p in members})
            new = Seat(account_id=acc.id, seat=seat, contest_id=room.id)
            db.add(new)
            members.append(new)
            members.sort(key=lambda member: member.seat)
            room.version += 1
        return settle_snapshot(db, room, acc, members, json.loads(room.state), clock())


def begin(db, room, members, state, now):
    require(len(members) == CAPACITY[room.kind], 'Barcha o‘yinchilar yig‘ilishini kuting.')
    accounts = [db.get(MinarAccount, m.account_id) for m in members]
    questions = study.quiz_questions(db, accounts[0], secrets.randbits(31), count=4, peers=accounts[1:])
    state.update(kind=room.kind, questions=questions, roster=roster(db, members), texts=[
        games.battle_text(accounts[0].course, secrets.randbits(31)) for _ in range(2 if room.kind == 'relay' else 1)],
        rounds=[], review=[[] for _ in members], totals=[0, 0])
    room.status = 'playing'
    room.expires_at = datetime.utcnow()+timedelta(hours=1)
    new_leg(state, 0, now)


def move(state, seat, payload, now):
    leg = state['leg']
    team = seat % 2
    if type(payload.get('round')) is not int or payload['round'] != leg['number'] or now < leg['start']:
        return False
    task = role_at(state, seat)
    if payload.get('action') == 'type' and task == 'typing':
        text = payload.get('text')
        target = state['texts'][leg['number']]
        require(isinstance(text, str) and len(text) <= len(target), 'Matn noto‘g‘ri.', 400)
        if len(text) > (now-leg['start']) * .018 + 6:
            return False
        leg['typed'][team] = text
        if text == target:
            leg['typeAt'][team] = now
            if leg['stage'] == 'relay':
                leg['handoff'][team] = now
        return True
    if payload.get('action') == 'answer' and task == 'quiz':
        questions, answers = quiz_set(state), leg['answers'][team]
        idx, choice = payload.get('index'), payload.get('choice')
        if type(idx) is not int or idx != len(answers):
            return False
        require(type(choice) is int and 0 <= choice < len(questions[idx]['options']), 'Javob noto‘g‘ri.', 400)
        if now - max(leg['lastAnswer'][team], leg['handoff'][team] or leg['start']) < ANSWER_GAP:
            return False
        answers.append(choice)
        leg['lastAnswer'][team] = now
        return True
    return False


@router.post('/{code}/action')
def action(code: str, payload: dict = Body(...), acc: MinarAccount = Account, db: Session = Database):
    kind = payload.get('action')
    require(kind in ('sync', 'start', 'leave', 'type', 'answer'), 'Noma’lum amal.', 400)
    limited(acc, 'action', 520)
    with transaction_lock(db):
        room = get_room(db, code)
        require(room, 'Xona topilmadi.', 404)
        members = member_rows(db, room)
        seat = who(members, acc)
        state, now = json.loads(room.state), clock()
        if room.expires_at <= datetime.utcnow() and room.status in ('waiting', 'playing'):
            room.status = 'expired'
            save(db, room, state)
        changed = advance(db, room, members, state, now)
        if kind == 'start' and room.status == 'waiting':
            require(room.host_id == acc.id, 'Faqat xona egasi boshlaydi.', 403)
            begin(db, room, members, state, now)
            changed = True
        elif kind == 'leave' and room.status in ('waiting', 'playing'):
            if room.status == 'waiting' and room.host_id != acc.id:
                db.delete(next(m for m in members if m.account_id == acc.id))
            else:
                room.status = 'abandoned'
            save(db, room, state)
            db.commit()
            return {'status': 'left'}
        elif room.status == 'playing' and kind in ('type', 'answer'):
            changed = move(state, seat, payload, now) or changed
            changed = advance(db, room, members, state, now) or changed
        if changed:
            save(db, room, state)
        return settle_snapshot(db, room, acc, members, state, now)
