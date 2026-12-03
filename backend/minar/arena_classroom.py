"""Group-bound, teacher-run duels with one fair question set for the class."""

import json
import secrets
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import core_calc, models, security, tz
from ..database import get_db
from . import auth
from .arena_classroom_models import ClassroomDuel
from .errors import MinarError
from .models import MinarAccount, MinarContent
from .service import public_name
from .staff_study import educator

DbSession = Annotated[Session, Depends(get_db)]
def educator_in_branch(user: Annotated[models.User, Depends(educator)], db: DbSession,
                       branch: Annotated[str | None, Header(alias="X-Branch-Id")] = None):
    """Respect the CRM selector even for staff with access to multiple branches."""
    from .. import branching
    branching.bind(db, user, branching.parse_branch_header(branch))
    return user


Teacher = Annotated[models.User, Depends(educator_in_branch)]
Student = Annotated[MinarAccount, Depends(auth.current_account)]


def no_cache(response: Response):
    response.headers["Cache-Control"] = "no-store"


student_router = APIRouter(prefix="/arena/classrooms", dependencies=[Depends(no_cache)])
staff_router = APIRouter(prefix="/arena/classrooms", dependencies=[Depends(no_cache)])
LIFETIME = timedelta(hours=2)
ROUND_SECONDS = 60
WAIT_HEARTBEAT = 12
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def pack(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def epoch(at):
    return int((at - datetime(1970, 1, 1)).total_seconds() * 1000)


def stamp(at):
    return at.isoformat(timespec="milliseconds") + "Z" if at else None


def locked(db, query, column):
    # Both CRM and Space can update a classroom. SQLite ignores FOR UPDATE;
    # reserving its write transaction before the read gives the same ordering.
    if db.get_bind().dialect.name == "sqlite":
        query.update({column: column}, synchronize_session=False)
    return query.populate_existing().with_for_update().first()


def teacher_group(db, user, gid, lock=False):
    q = db.query(models.Group).filter_by(id=gid, is_active=True)
    if user.role == "teacher":
        q = q.filter(models.Group.teacher_id == user.id)
    group = locked(db, q, models.Group.id) if lock else q.first()
    if not group:
        raise MinarError(404, "Guruh topilmadi.")
    return group


def available_content(db, group):
    last = core_calc.group_completed_lessons(db, [group.id]).get(group.id, 0) + 1
    return (
        db.query(MinarContent)
        .join(models.Lesson, models.Lesson.id == MinarContent.lesson_id)
        .filter(
            models.Lesson.category == (group.stage or "foundation"),
            models.Lesson.lesson_number <= last,
            MinarContent.published.is_(True),
        )
        .order_by(models.Lesson.lesson_number.desc(), MinarContent.position, MinarContent.id)
    )


def question_bank(content):
    out, seen = [], set()
    try:
        questions = json.loads(content.questions or "[]")
    except (ValueError, TypeError):
        return out
    for item in questions if isinstance(questions, list) else []:
        if not isinstance(item, dict):
            continue
        q, opts, answer = item.get("q"), item.get("options"), item.get("answer")
        if (
            not isinstance(q, str)
            or not q.strip()
            or q in seen
            or not isinstance(opts, list)
            or not 2 <= len(opts) <= 6
            or not all(isinstance(o, str) and o.strip() for o in opts)
            or len(set(opts)) != len(opts)
            or type(answer) is not int
            or not 0 <= answer < len(opts)
        ):
            continue
        seen.add(q)
        out.append({"q": q, "options": opts, "answer": answer, "explanation": item.get("explain", "")})
    return out


def sample_questions(pool):
    rng = secrets.SystemRandom()
    out = []
    for q in rng.sample(pool, min(5, len(pool))):
        order = list(range(len(q["options"])))
        rng.shuffle(order)
        out.append({**q, "options": [q["options"][i] for i in order], "answer": order.index(q["answer"])})
    return out


def new_code(db):
    for _ in range(8):
        code = "".join(secrets.choice(ALPHABET) for _ in range(8))
        if not db.get(ClassroomDuel, code):
            return code
    raise MinarError(503, "Yangi kod ajratib bo‘lmadi. Qayta urinib ko‘ring.")


def room_by_code(db, code, *, groups=None):
    q = db.query(ClassroomDuel).filter_by(code=code.upper())
    if groups is not None:
        q = q.filter(ClassroomDuel.group_id.in_(groups))
    room = locked(db, q, ClassroomDuel.code)
    if not room:
        raise MinarError(404, "Duel topilmadi. Kod va guruhni tekshir.")
    return room


def members(db, gid):
    return (
        db.query(MinarAccount.id)
        .join(models.GroupStudent, models.GroupStudent.student_id == MinarAccount.student_id)
        .join(models.Group, models.Group.id == models.GroupStudent.group_id)
        .filter(
            models.GroupStudent.group_id == gid,
            models.GroupStudent.left_at.is_(None),
            models.Group.is_active.is_(True),
            MinarAccount.is_active.is_(True),
        )
    )


def enrolled_groups(db, acc):
    return (
        db.query(models.Group.id)
        .join(models.GroupStudent)
        .filter(
            models.GroupStudent.student_id == acc.student_id,
            models.GroupStudent.left_at.is_(None),
            models.Group.is_active.is_(True),
        )
    )


def details(room):
    return {
        "code": room.code,
        "title": room.title,
        "topic": room.topic,
        "createdAt": stamp(room.created_at),
        "closedAt": stamp(room.closed_at),
    }


def score(seat, questions):
    return sum(choice == q["answer"] for choice, q in zip(seat["answers"], questions))


def wrong_answers(room, seat, questions):
    errors = []
    for i, q in enumerate(questions):
        choice = seat["answers"][i] if i < len(seat["answers"]) else None
        if choice != q["answer"]:
            errors.append(
                {
                    "q": q["q"],
                    "selected": q["options"][choice] if choice is not None else None,
                    "correct": q["options"][q["answer"]],
                    "explanation": q["explanation"],
                    "contentId": room.content_id,
                }
            )
    return errors


def settle(db, room, seats, questions, now, close=False):
    from .arena_history import write_entry

    expired = now >= room.created_at + LIFETIME
    closing = close or expired
    changed = False
    entries = {}
    for aid, seat in seats.items():
        if seat["status"] == "waiting" and closing:
            seat["status"] = "closed"
            changed = True
        if seat["status"] != "playing":
            continue
        peer_id = seat["peer"]
        peer = seats[peer_id]
        done = len(seat["answers"]) == len(peer["answers"]) == len(questions)
        if not (closing or done or epoch(now) >= seat["deadline"]):
            continue
        interrupted = closing and not done and epoch(now) < seat["deadline"]
        both_eligible = (
            members(db, room.group_id)
            .filter(MinarAccount.id.in_([int(aid), int(peer_id)]))
            .distinct()
            .count()
            == 2
        )
        if interrupted or not both_eligible or not seat["answers"] or not peer["answers"]:
            seat["status"] = peer["status"] = "closed"
            changed = True
            continue
        for owner, player, opponent in ((aid, seat, peer), (peer_id, peer, seat)):
            player["status"] = "done"
            own, other = score(player, questions), score(opponent, questions)
            outcome = "win" if own > other else "loss" if own < other else "draw"
            player["outcome"] = outcome
            entries[int(owner)] = {
                "match_id": "class-" + room.code + "-" + min(aid, peer_id),
                "mode": "classroom",
                "outcome": outcome,
                "own_score": own,
                "opponent_score": other,
                "opponents": [opponent["name"]],
                "review": wrong_answers(room, player, questions),
                "finished_at": min(now, datetime(1970, 1, 1) + timedelta(milliseconds=player["deadline"])),
            }
        changed = True
    for owner in sorted(entries):
        write_entry(db, owner, **entries[owner])
    if closing and not room.closed_at:
        room.closed_at = min(now, room.created_at + LIFETIME)
        changed = True
    return changed


def settle_for_history(db, acc):
    """Finish a timed-out match even when both browsers left before its last tick."""
    aid = str(acc.id)
    open_rooms = (
        db.query(ClassroomDuel.code, ClassroomDuel.seats)
        .filter(
            ClassroomDuel.group_id.in_(enrolled_groups(db, acc)),
            ClassroomDuel.closed_at.is_(None),
            ClassroomDuel.seats.contains(f'"{aid}":'),
            ClassroomDuel.seats.contains('"status":"playing"'),
        )
        .order_by(ClassroomDuel.code)
        .all()
    )
    for code, data in open_rooms:
        seat = json.loads(data).get(aid)
        if not seat or seat["status"] != "playing" or seat["deadline"] > epoch(tz.utcnow()):
            continue
        room = room_by_code(db, code)
        seats = json.loads(room.seats)
        if settle(db, room, seats, json.loads(room.questions), tz.utcnow()):
            room.seats = pack(seats)
        # Release the room and its accounts before locking any other room.
        db.commit()


def view(room, seats, aid, questions, now):
    player = seats.get(aid)
    out = {
        **details(room),
        "serverTime": epoch(now),
        "total": len(questions),
        "status": player["status"] if player else "closed" if room.closed_at else "idle",
    }
    if not player:
        return out
    if player["status"] in ("playing", "done"):
        peer = seats[player["peer"]]
        n = len(player["answers"])
        out.update(
            opponent=peer["name"],
            ownAnswered=n,
            peerAnswered=len(peer["answers"]),
            deadline=player["deadline"],
        )
        if player["status"] == "playing" and n < len(questions):
            q = questions[n]
            out["question"] = {"index": n, "text": q["q"], "options": q["options"]}
        if player["status"] == "done":
            out.update(
                ownScore=score(player, questions),
                opponentScore=score(peer, questions),
                outcome=player["outcome"],
            )
    return out


def report(room, seats, questions):
    live_after = epoch(tz.utcnow()) - WAIT_HEARTBEAT * 1000
    finished = [p for p in seats.values() if p["status"] == "done"]
    rows = []
    for i, q in enumerate(questions):
        submitted = [p["answers"][i] for p in finished if i < len(p["answers"])]
        wrong = sum(a != q["answer"] for a in submitted)
        rows.append(
            {
                "question": q["q"],
                "wrong": wrong,
                "unanswered": len(finished) - len(submitted),
                "correct": len(submitted) - wrong,
                "total": len(finished),
            }
        )
    rows.sort(key=lambda x: (x["wrong"] + x["unanswered"], x["wrong"]), reverse=True)
    return {
        **details(room),
        "students": len(seats),
        "waiting": sum(p["status"] == "waiting" and p["seen"] > live_after for p in seats.values()),
        "playing": sum(p["status"] == "playing" for p in seats.values()) // 2,
        "completed": len(finished) // 2,
        "questions": rows,
    }


def group_dashboard(db, group):
    now = tz.utcnow()
    rooms = (
        db.query(ClassroomDuel)
        .filter_by(group_id=group.id)
        .order_by(ClassroomDuel.created_at.desc())
        .limit(30)
        .all()
    )
    return {
        "topics": [
            {"id": c.id, "title": c.title, "count": min(5, len(bank))}
            for c in available_content(db, group)
            if (bank := question_bank(c))
        ],
        "rooms": [{**details(r), "active": not r.closed_at and now < r.created_at + LIFETIME} for r in rooms],
    }


@staff_router.get("/group/{gid}")
def dashboard(gid: int, user: Teacher, db: DbSession):
    return group_dashboard(db, teacher_group(db, user, gid))


@staff_router.post("/group/{gid}")
def create(gid: int, body: dict, user: Teacher, db: DbSession):
    group = teacher_group(db, user, gid, lock=True)
    title, cid = body.get("title"), body.get("contentId")
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 120 or type(cid) is not int:
        raise MinarError(400, "Duel nomi va dars mavzusini tanlang.")
    now = tz.utcnow()
    prev = (
        db.query(ClassroomDuel)
        .filter_by(group_id=gid, closed_at=None)
        .filter(ClassroomDuel.created_at > now - LIFETIME)
        .first()
    )
    if prev:
        if prev.content_id == cid and prev.title == title.strip():
            return details(prev)
        raise MinarError(409, "Avval guruhdagi ochiq duelni yakunlang.")
    content = available_content(db, group).filter(MinarContent.id == cid).first()
    bank = question_bank(content) if content else []
    if not bank:
        raise MinarError(409, "Guruh uchun ochilgan darsdan savollari bor mavzuni tanlang.")
    room = ClassroomDuel(
        code=new_code(db),
        group_id=gid,
        created_by=user.id,
        content_id=cid,
        title=title.strip(),
        topic=content.title[:250],
        questions=pack(sample_questions(bank)),
        seats="{}",
        created_at=now,
    )
    db.add(room)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise MinarError(409, "Duel yaratilmadi. Yana urinib ko‘ring.")
    return details(room)


def teacher_room(code, user, db, close=False):
    groups = db.query(models.Group.id).filter(models.Group.is_active.is_(True))
    if user.role == "teacher":
        groups = groups.filter(models.Group.teacher_id == user.id)
    room = room_by_code(db, code, groups=groups)
    seats, questions = json.loads(room.seats), json.loads(room.questions)
    if settle(db, room, seats, questions, tz.utcnow(), close):
        room.seats = pack(seats)
        db.commit()
    return report(room, seats, questions)


@staff_router.get("/{code}")
def summary(code: str, user: Teacher, db: DbSession):
    return teacher_room(code, user, db)


@staff_router.post("/{code}/close")
def end(code: str, user: Teacher, db: DbSession):
    return teacher_room(code, user, db, close=True)


def participant(db, acc, code, action, body=None):
    if len(code) != 8 or any(c not in ALPHABET for c in code.upper()):
        raise MinarError(404, "Duel topilmadi. Kod va guruhni tekshir.")
    room = room_by_code(db, code, groups=enrolled_groups(db, acc))
    now = tz.utcnow()
    seats, questions = json.loads(room.seats), json.loads(room.questions)
    changed = settle(db, room, seats, questions, now)
    aid = str(acc.id)
    mine = seats.get(aid)
    if action == "join" and mine is None:
        if room.closed_at:
            if changed:
                room.seats = pack(seats)
                db.commit()
            raise MinarError(409, "Ustoz bu duelni yakunlagan.")
        student = db.get(models.Student, acc.student_id)
        mine = seats[aid] = {
            "name": public_name(student.full_name),
            "answers": [],
            "status": "waiting",
            "seen": epoch(now),
        }
        changed = True
    elif action == "leave" and mine and mine["status"] == "waiting":
        del seats[aid]
        mine = None
        changed = True
    elif action == "state" and not mine:
        raise MinarError(404, "Avval duel kodini kiriting.")
    if mine and mine["status"] == "waiting" and action in ("join", "state"):
        now_ms = epoch(now)
        if now_ms - mine["seen"] > 5000:
            mine["seen"] = now_ms
            changed = True
        for peer_id, peer in seats.items():
            if (
                peer_id == aid
                or peer["status"] != "waiting"
                or now_ms - peer["seen"] >= WAIT_HEARTBEAT * 1000
                or not members(db, room.group_id).filter(MinarAccount.id == int(peer_id)).first()
            ):
                continue
            for player, rival in ((mine, peer_id), (peer, aid)):
                player.update(peer=rival, status="playing", deadline=now_ms + ROUND_SECONDS * 1000)
            changed = True
            break
    if action == "answer":
        index, choice = body.get("index"), body.get("choice")
        if (
            not mine
            or mine["status"] not in ("playing", "done")
            or type(index) is not int
            or not 0 <= index < len(questions)
            or type(choice) is not int
            or not 0 <= choice < len(questions[index]["options"])
        ):
            raise MinarError(400, "Savol yoki javob noto‘g‘ri.")
        if index < len(mine["answers"]) and mine["answers"][index] != choice:
            raise MinarError(409, "Bu savolga javob qabul qilingan.")
        if mine["status"] == "playing" and index >= len(mine["answers"]):
            if index != len(mine["answers"]):
                raise MinarError(409, "Avval joriy savolga javob bering.")
            mine["answers"].append(choice)
            changed = True
            settle(db, room, seats, questions, now)
    if changed:
        room.seats = pack(seats)
        db.commit()
    return view(room, seats, aid, questions, now)


@student_router.post("/{code}/join")
def join(code: str, acc: Student, db: DbSession):
    if not security.rate_limit_ok("classroom-join:" + str(acc.id), limit=40, window=60):
        raise MinarError(429, "Bir ozdan so‘ng yana urinib ko‘r.")
    return participant(db, acc, code, "join")


@student_router.get("/{code}/state")
def state(code: str, acc: Student, db: DbSession):
    return participant(db, acc, code, "state")


@student_router.post("/{code}/answer")
def answer(code: str, body: dict, acc: Student, db: DbSession):
    return participant(db, acc, code, "answer", body)


@student_router.post("/{code}/leave")
def leave(code: str, acc: Student, db: DbSession):
    return participant(db, acc, code, "leave")
