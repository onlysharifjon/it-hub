"""Xodimlar API'si (CRM tomoni): o'quvchi akkauntlari va Minar shop buyurtmalari.

Bearer JWT (mavjud CRM login). Admin/support_teacher boshqaradi; teacher faqat o'z
faol guruhlarini, ularning hisoblarini ko'radi va guruh bo'yicha hisob ochadi.
Bu router space domenida OCHILMAYDI —
nginx `space.minaracademy.uz/api/admin/` ga 404 qaytaradi.
"""
from __future__ import annotations

import os
import secrets
from datetime import datetime
from typing import List, Optional

import segno
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import models, security, tz
from ..database import get_db
from ..models import UserRole
from . import auth as student_auth
from . import catalog as C
from . import notify
from .models import MinarAccount, MinarPurchase, MinarStock, MinarLedger, MinarSpaceLock

router = APIRouter()
_bearer = HTTPBearer(auto_error=False)
_PASSWORD_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"      # 0/o, 1/l/i kabi adashadigan belgilarsiz
ORDER_STATUSES = ("pending", "ready", "collected", "cancelled")


def staff_user(credentials: HTTPAuthorizationCredentials = Depends(_bearer),
               db: Session = Depends(get_db)) -> models.User:
    from .. import main            # kechiktirilgan import: main.py oxirida shu router ulanadi
    user = main.require_auth(credentials, db)
    if user.role not in (UserRole.admin.value, UserRole.metodist.value):
        raise HTTPException(status_code=403, detail="Bu amal faqat admin va support teacher uchun")
    return user


def account_creator(credentials: HTTPAuthorizationCredentials = Depends(_bearer),
                    db: Session = Depends(get_db)) -> models.User:
    from .. import main
    user = main.require_auth(credentials, db)
    if user.role not in (UserRole.admin.value, UserRole.metodist.value, UserRole.teacher.value):
        raise HTTPException(status_code=403, detail="SPACE hisobi ochishga ruxsat yo'q")
    return user


# Space'ni ommaviy o'chirish/yoqish huquqi: admin, support teacher (metodist) va
# SPACE_LOCK_USERNAMES ro'yxatidagi xodimlar (sukut: o'qituvchi Mustafoyev O'ktam — mr_uktam).
SPACE_LOCK_USERNAMES = {u.strip().lower() for u in os.getenv("SPACE_LOCK_USERNAMES", "mr_uktam").split(",") if u.strip()}


def can_lock_space(user: models.User) -> bool:
    if user.role in (UserRole.admin.value, UserRole.metodist.value):
        return True
    return (user.username or "").lower() in SPACE_LOCK_USERNAMES


def space_lock_user(credentials: HTTPAuthorizationCredentials = Depends(_bearer),
                    db: Session = Depends(get_db)) -> models.User:
    from .. import main
    user = main.require_auth(credentials, db)
    if not can_lock_space(user):
        raise HTTPException(status_code=403, detail="Space'ni yoqish/o'chirish huquqi yo'q")
    return user


def _account_groups(db: Session, user: models.User):
    query = db.query(models.Group).filter(models.Group.is_active.is_(True))
    if user.role == UserRole.teacher.value:
        query = query.filter(models.Group.teacher_id == user.id)
    return query


def _audit(db: Session, user: models.User, action: str, account_id: int, data: dict) -> None:
    from .. import main
    main.write_audit(db, entity_type="minar_account", entity_id=account_id, action=action,
                     changed_by_id=user.id, new_value=data)


def _new_password() -> str:
    return "".join(secrets.choice(_PASSWORD_ALPHABET) for _ in range(8))


def _login_id(student_id: int) -> str:
    return f"MA{student_id:04d}"


def _active_group(db: Session, student_id: int, teacher_id: Optional[int] = None) -> Optional[models.Group]:
    query = (
        db.query(models.Group)
        .join(models.GroupStudent, models.GroupStudent.group_id == models.Group.id)
        .filter(models.GroupStudent.student_id == student_id, models.Group.is_active.is_(True),
                models.GroupStudent.left_at.is_(None))
    )
    if teacher_id is not None:
        query = query.filter(models.Group.teacher_id == teacher_id)
    return query.order_by(models.GroupStudent.joined_at.desc()).first()


def _create(db: Session, student: models.Student, user: models.User, course: Optional[str],
            password: Optional[str]) -> dict:
    explicit_course = course
    group = _active_group(db, student.id)
    course = course or C.default_course_for_stage(group.stage if group else None)
    plain = password or _new_password()
    acc = MinarAccount(
        student_id=student.id, login_id=_login_id(student.id), password_hash=security.hash_password(plain),
        course=course, course_override=explicit_course, created_by_id=user.id, created_at=datetime.utcnow(), password_changed_at=datetime.utcnow(),
    )
    db.add(acc)
    db.flush()
    if _locked_scopes_for(db, student.id):
        acc.is_active = False
        acc.bulk_suspended = True
    _audit(db, user, "create", acc.id, {"student_id": student.id, "course": course})
    return {"student_id": student.id, "full_name": student.full_name, "group": group.name if group else None,
            "login_id": acc.login_id, "password": plain, "course": course}


class AccountCreate(BaseModel):
    student_id: int
    course: Optional[str] = None
    password: Optional[str] = Field(None, min_length=6, max_length=64)


class BulkCreate(BaseModel):
    group_id: int
    course: Optional[str] = None


class AccountPatch(BaseModel):
    age_band: Optional[str] = None
    course: Optional[str] = None
    is_active: Optional[bool] = None


class OrderPatch(BaseModel):
    status: str


def _check_course(course: Optional[str]) -> None:
    if course is not None and course not in C.COURSES:
        raise HTTPException(status_code=400, detail="Kurs HTML, CSS yoki JavaScript bo'lishi kerak")


@router.get("/account-groups")
def account_groups(db: Session = Depends(get_db), user: models.User = Depends(account_creator)):
    # A compact selector, not the paginated CRM directory. Teachers see only their groups.
    return [{"id": group.id, "name": group.name}
            for group in _account_groups(db, user).order_by(models.Group.name, models.Group.id).all()]


@router.get("/accounts")
def list_accounts(group_id: Optional[int] = Query(None), q: Optional[str] = Query(None),
                  active: Optional[bool] = Query(None),
                  db: Session = Depends(get_db), user: models.User = Depends(account_creator)):
    query = db.query(MinarAccount, models.Student).join(models.Student, models.Student.id == MinarAccount.student_id)
    if user.role == UserRole.teacher.value:
        allowed = _account_groups(db, user)
        if group_id and not allowed.filter(models.Group.id == group_id).first():
            raise HTTPException(status_code=403, detail="Faqat o'z guruhingiz hisoblarini ko'ra olasiz")
        members = db.query(models.GroupStudent.student_id).filter(
            models.GroupStudent.group_id.in_(allowed.with_entities(models.Group.id)),
            models.GroupStudent.left_at.is_(None))
        query = query.filter(MinarAccount.student_id.in_(members))
    if group_id:
        query = query.join(models.GroupStudent, models.GroupStudent.student_id == models.Student.id) \
                     .filter(models.GroupStudent.group_id == group_id,
                             models.GroupStudent.left_at.is_(None))
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(models.Student.full_name.ilike(like) | MinarAccount.login_id.ilike(like))
    if active is not None:
        query = query.filter(MinarAccount.is_active.is_(active))
    now = datetime.utcnow()
    out = []
    for acc, st in query.order_by(models.Student.full_name).limit(500).all():
        g = _active_group(db, st.id, user.id if user.role == UserRole.teacher.value else None)
        out.append({
            "student_id": st.id, "full_name": st.full_name, "group": g.name if g else None,
            "login_id": acc.login_id, "course": acc.course, "course_override":acc.course_override, "age_band":acc.age_band, "is_active": acc.is_active,
            # Akkaunt yoqilgan, lekin talaba arxivda/nofaol bo'lsa o'quvchi kira olmaydi ("Akkaunt faol emas")
            "student_inactive": bool(st.is_archived or not st.is_active), "is_test": acc.is_test,
            "bulk_suspended": bool(acc.bulk_suspended),
            "can_login": student_auth.account_usable(acc, st),
            "locked": bool(acc.locked_until and acc.locked_until > now),
            "xp": acc.xp, "streak": acc.streak,
            "last_login_at": tz.isoformat(acc.last_login_at) if acc.last_login_at else None,
            "created_at": tz.isoformat(acc.created_at),
        })
    return out


@router.post("/accounts", status_code=201)
def create_account(payload: AccountCreate, db: Session = Depends(get_db), user: models.User = Depends(staff_user)):
    _check_course(payload.course)
    student = db.query(models.Student).filter(models.Student.id == payload.student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Talaba topilmadi")
    if not student.is_active and not student.is_archived:
        raise HTTPException(status_code=400, detail="Talaba faol emas")
    if db.query(MinarAccount.id).filter(MinarAccount.student_id == student.id).first():
        raise HTTPException(status_code=409, detail="Bu talabaning akkaunti bor. Parolni tiklash uchun reset-password ishlating")
    result = _create(db, student, user, payload.course, payload.password)
    db.commit()
    return result


@router.post("/accounts/bulk", status_code=201)
def create_accounts_bulk(payload: BulkCreate, db: Session = Depends(get_db), user: models.User = Depends(account_creator)):
    _check_course(payload.course)
    group = db.query(models.Group).filter(models.Group.id == payload.group_id).first()
    if not group:
        raise HTTPException(status_code=404, detail="Guruh topilmadi")
    if user.role == UserRole.teacher.value and group.teacher_id != user.id:
        raise HTTPException(status_code=403, detail="Faqat o'z guruhingizga SPACE hisobi ocha olasiz")
    if not group.is_active:
        raise HTTPException(status_code=400, detail="Guruh faol emas")
    students = (
        db.query(models.Student)
        .join(models.GroupStudent, models.GroupStudent.student_id == models.Student.id)
        .outerjoin(MinarAccount, MinarAccount.student_id == models.Student.id)
        .filter(models.GroupStudent.group_id == group.id, models.Student.is_active.is_(True),
                models.Student.is_archived.is_(False), MinarAccount.id.is_(None),
                models.GroupStudent.left_at.is_(None))
        .order_by(models.Student.full_name).limit(200).all()
    )
    created: List[dict] = []
    for st in students:
        item = _create(db, st, user, payload.course or C.default_course_for_stage(group.stage), None)
        item["group"] = group.name
        created.append(item)
    db.commit()
    return {"created": created, "count": len(created)}


# ── Space kirishini ommaviy o'chirish / yoqish (hammasi yoki guruh bo'yicha) ──────

ALL_SCOPE = "all"


def _group_scope(group_id: int) -> str:
    return f"group:{group_id}"


def _member_ids(db: Session, group_id: int):
    return db.query(models.GroupStudent.student_id).filter(
        models.GroupStudent.group_id == group_id, models.GroupStudent.left_at.is_(None))


def _locked_scopes_for(db: Session, student_id: int) -> List[str]:
    """Talabani qamrab olgan faol qulflar (hammasi yoki u a'zo bo'lgan guruh)."""
    out = []
    for lock in db.query(MinarSpaceLock).all():
        if lock.scope == ALL_SCOPE:
            out.append(lock.scope)
        elif lock.group_id and db.query(models.GroupStudent.id).filter(
                models.GroupStudent.group_id == lock.group_id, models.GroupStudent.student_id == student_id,
                models.GroupStudent.left_at.is_(None)).first():
            out.append(lock.scope)
    return out


def _suspend(db: Session, query) -> int:
    """Faol akkauntlarni o'chiradi, sessiya va QR tokenlarini bekor qiladi."""
    count = 0
    for acc in query.filter(MinarAccount.is_active.is_(True)).all():
        acc.is_active = False
        acc.bulk_suspended = True
        student_auth.revoke_sessions(db, acc.id)
        count += 1
    return count


def _restore_uncovered(db: Session) -> int:
    """Endi hech qaysi qulf qamramaydigan, ommaviy o'chirilgan akkauntlarni qayta yoqadi."""
    locks = db.query(MinarSpaceLock).all()
    if any(l.scope == ALL_SCOPE for l in locks):
        return 0
    query = db.query(MinarAccount).filter(MinarAccount.bulk_suspended.is_(True))
    locked_groups = [l.group_id for l in locks if l.group_id]
    if locked_groups:
        covered = db.query(models.GroupStudent.student_id).filter(
            models.GroupStudent.group_id.in_(locked_groups), models.GroupStudent.left_at.is_(None))
        query = query.filter(~MinarAccount.student_id.in_(covered))
    count = 0
    for acc in query.all():
        acc.is_active = True
        acc.bulk_suspended = False
        acc.failed_attempts = 0
        acc.locked_until = None
        count += 1
    return count


def _lock_state(db: Session) -> dict:
    locks = db.query(MinarSpaceLock).order_by(MinarSpaceLock.created_at).all()
    by_id = {u.id: u for u in db.query(models.User).filter(
        models.User.id.in_([l.created_by_id for l in locks if l.created_by_id])).all()} if locks else {}
    group_names = {g.id: g.name for g in db.query(models.Group).filter(
        models.Group.id.in_([l.group_id for l in locks if l.group_id])).all()} if locks else {}

    def who(lock):
        u = by_id.get(lock.created_by_id)
        return (getattr(u, "full_name", None) or getattr(u, "username", None)) if u else None

    all_lock = next((l for l in locks if l.scope == ALL_SCOPE), None)
    return {
        "all": bool(all_lock),
        "all_since": tz.isoformat(all_lock.created_at) if all_lock else None,
        "all_by": who(all_lock) if all_lock else None,
        "groups": [{"group_id": l.group_id, "name": group_names.get(l.group_id, f"#{l.group_id}"),
                    "since": tz.isoformat(l.created_at), "by": who(l)} for l in locks if l.group_id],
        # Guruh tanlash uchun — barcha faol guruhlar (o'qituvchi bo'lsa ham)
        "all_groups": [{"id": g.id, "name": g.name} for g in db.query(models.Group).filter(
            models.Group.is_active.is_(True)).order_by(models.Group.name, models.Group.id).all()],
        "suspended": db.query(MinarAccount.id).filter(MinarAccount.bulk_suspended.is_(True)).count(),
        "active": db.query(MinarAccount.id).filter(MinarAccount.is_active.is_(True)).count(),
    }


class SpaceLockRequest(BaseModel):
    group_id: Optional[int] = None    # None — barcha Space akkauntlari
    locked: bool


@router.get("/space-lock")
def space_lock_state(db: Session = Depends(get_db), user: models.User = Depends(space_lock_user)):
    return _lock_state(db)


@router.post("/space-lock")
def set_space_lock(payload: SpaceLockRequest, db: Session = Depends(get_db),
                   user: models.User = Depends(space_lock_user)):
    """Space kirishini o'chirish/yoqish. O'chirilganda login-parol, QR va ochiq sessiyalar ishlamaydi."""
    if payload.group_id is not None:
        group = db.query(models.Group).filter(models.Group.id == payload.group_id).first()
        if not group:
            raise HTTPException(status_code=404, detail="Guruh topilmadi")
        scope = _group_scope(group.id)
    else:
        group, scope = None, ALL_SCOPE
    lock = db.query(MinarSpaceLock).filter(MinarSpaceLock.scope == scope).first()
    changed = 0
    if payload.locked:
        if not lock:
            db.add(MinarSpaceLock(scope=scope, group_id=group.id if group else None,
                                  created_by_id=user.id, created_at=datetime.utcnow()))
        # Har safar qayta qo'llanadi — guruhga keyin qo'shilganlar ham o'chadi
        query = db.query(MinarAccount)
        if group:
            query = query.filter(MinarAccount.student_id.in_(_member_ids(db, group.id)))
        changed = _suspend(db, query)
    else:
        if lock:
            db.delete(lock)
            db.flush()
        changed = _restore_uncovered(db)
    from .. import main
    main.write_audit(db, entity_type="minar_space_lock", entity_id=group.id if group else 0,
                     action="lock" if payload.locked else "unlock", changed_by_id=user.id,
                     new_value={"scope": scope, "changed": changed})
    db.commit()
    return {**_lock_state(db), "changed": changed}


def _account_by_student(db: Session, student_id: int) -> MinarAccount:
    acc = db.query(MinarAccount).filter(MinarAccount.student_id == student_id).first()
    if not acc:
        raise HTTPException(status_code=404, detail="Bu talabaning Minar akkaunti yo'q")
    return acc


class QrRequest(BaseModel):
    group_id: Optional[int] = None
    student_ids: Optional[List[int]] = Field(None, max_items=200)


SPACE_URL = os.getenv("MINAR_SPACE_URL", "https://space.minaracademy.uz").rstrip("/")


@router.post("/accounts/qr")
def issue_qr_cards(payload: QrRequest, db: Session = Depends(get_db), user: models.User = Depends(staff_user)):
    """Guruh (yoki tanlangan talabalar) uchun QR kirish kartalari. Har yangi QR eskisini bekor qiladi."""
    if not payload.group_id and not payload.student_ids:
        raise HTTPException(status_code=400, detail="Guruh yoki talabalarni tanlang")
    q = db.query(MinarAccount, models.Student).join(models.Student, models.Student.id == MinarAccount.student_id)
    if payload.group_id:
        q = q.join(models.GroupStudent, models.GroupStudent.student_id == models.Student.id) \
             .filter(models.GroupStudent.group_id == payload.group_id, models.GroupStudent.left_at.is_(None))
    if payload.student_ids:
        q = q.filter(models.Student.id.in_(payload.student_ids))
    cards = []
    for acc, st in q.order_by(models.Student.full_name).limit(200).all():
        if not student_auth.account_usable(acc, st) or (payload.group_id and st.is_archived):
            continue
        url = f"{SPACE_URL}/#qr={student_auth.issue_login_token(db, acc, user.id)}"
        cards.append({"student_id": st.id, "full_name": st.full_name, "login_id": acc.login_id,
                      "url": url, "svg": segno.make(url, error="m").svg_inline(scale=4, border=2)})
    _audit(db, user, "qr_cards", None, {"group_id": payload.group_id, "count": len(cards)})
    db.commit()
    return {"cards": cards, "expires_days": student_auth.QR_TOKEN_TTL.days}


@router.post("/accounts/{student_id}/reset-password")
def reset_password(student_id: int, db: Session = Depends(get_db), user: models.User = Depends(staff_user)):
    acc = _account_by_student(db, student_id)
    plain = _new_password()
    acc.password_hash = security.hash_password(plain)
    acc.password_changed_at = datetime.utcnow()
    acc.failed_attempts, acc.locked_until = 0, None
    student_auth.revoke_sessions(db, acc.id)
    _audit(db, user, "reset_password", acc.id, {"student_id": student_id})
    db.commit()
    return {"student_id": student_id, "login_id": acc.login_id, "password": plain}


@router.patch("/accounts/{student_id}")
def patch_account(student_id: int, payload: AccountPatch, db: Session = Depends(get_db),
                  user: models.User = Depends(staff_user)):
    _check_course(payload.course)
    acc = _account_by_student(db, student_id)
    changes = {}
    if "course" in payload.__fields_set__:
        acc.course_override=payload.course
        if payload.course:
            acc.course=payload.course
        else:
            group=_active_group(db,student_id)
            acc.course=C.default_course_for_stage(group.stage if group else None)
        changes["course"]=acc.course
    if "age_band" in payload.__fields_set__:
        if payload.age_band not in (None,"7-9","10-12","13-16","17+"):
            raise HTTPException(400,detail="Yosh toifasi noto‘g‘ri")
        acc.age_band=changes["age_band"]=payload.age_band
    if payload.is_active is not None:
        acc.is_active = changes["is_active"] = payload.is_active
        acc.bulk_suspended = False   # qo'lda qaror — ommaviy yoqish/o'chirish unga tegmaydi
        if not payload.is_active:
            student_auth.revoke_sessions(db, acc.id)
    _audit(db, user, "update", acc.id, changes)
    db.commit()
    return {"student_id": student_id, "login_id": acc.login_id, "course": acc.course, "is_active": acc.is_active}


def _order_dict(p: MinarPurchase, acc: MinarAccount, st: models.Student) -> dict:
    return {"id": p.id, "student_id": st.id, "student_name": st.full_name, "login_id": acc.login_id,
            "product_id": p.product_id, "name": p.name, "price": p.price, "status": p.status,
            "created_at": tz.isoformat(p.created_at), "updated_at": tz.isoformat(p.updated_at)}


@router.get("/orders")
def list_orders(status: Optional[str] = Query(None), db: Session = Depends(get_db),
                _: models.User = Depends(staff_user)):
    """Minar shop sovg'a buyurtmalari (Hero buyumlari — darhol `delivered` — bu yerda ko'rinmaydi)."""
    q = (
        db.query(MinarPurchase, MinarAccount, models.Student)
        .join(MinarAccount, MinarAccount.id == MinarPurchase.account_id)
        .join(models.Student, models.Student.id == MinarAccount.student_id)
        .filter(MinarPurchase.status.in_(ORDER_STATUSES))
    )
    if status:
        if status not in ORDER_STATUSES:
            raise HTTPException(status_code=400, detail="Holat: pending, ready yoki collected")
        q = q.filter(MinarPurchase.status == status)
    return [_order_dict(*row) for row in q.order_by(MinarPurchase.created_at.desc()).limit(500).all()]


@router.patch("/orders/{order_id}")
def update_order(order_id: str, payload: OrderPatch, db: Session = Depends(get_db),
                 user: models.User = Depends(staff_user)):
    if payload.status not in ORDER_STATUSES:
        raise HTTPException(status_code=400, detail="Holat: pending, ready yoki collected")
    row = (
        db.query(MinarPurchase, MinarAccount, models.Student)
        .join(MinarAccount, MinarAccount.id == MinarPurchase.account_id)
        .join(models.Student, models.Student.id == MinarAccount.student_id)
        .filter(MinarPurchase.id == order_id).first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Buyurtma topilmadi")
    p, acc, st = row
    if p.status not in ORDER_STATUSES:
        raise HTTPException(status_code=400, detail="Bu buyurtma (Hero buyumi) holati o'zgartirilmaydi")
    from ..wallet import lock
    lock(db, acc.student_id)
    db.refresh(p, with_for_update=True)
    old = p.status
    transitions = {"pending": {"ready", "cancelled"}, "ready": {"collected", "cancelled"}, "collected": set(), "cancelled": set()}
    if payload.status == old:
        return _order_dict(p, acc, st)
    if payload.status not in transitions.get(old, set()):
        raise HTTPException(409, detail="Bu holatga o‘tkazish mumkin emas")
    if payload.status == "cancelled":
        from ..coin_launch import active_since
        cutoff = active_since(db)
        refund = p.price if cutoff is None or p.created_at >= cutoff else 0
        db.add(MinarLedger(account_id=acc.id,ref_key=f"refund:{p.id}",kind="refund",title=f"Qaytarildi: {p.name}" if refund else f"Oldingi coin davri buyurtmasi bekor qilindi: {p.name}",amount=refund,local_date=tz.today().isoformat()))
        stock=db.query(MinarStock).filter_by(product_id=p.product_id).with_for_update().first()
        if stock:stock.quantity+=1
        notify.to_account(db,acc.id,"order","Buyurtma bekor qilindi",f"{refund} coin hamyoningizga qaytarildi." if refund else "Bu buyurtma oldingi coin davriga tegishli; eski coinlar yangi balansga qo‘shilmaydi.","shop")
    p.status, p.updated_at, p.updated_by_id = payload.status, datetime.utcnow(), user.id
    _audit(db, user, "order_status", acc.id, {"order_id": p.id, "from": old, "to": payload.status})
    if payload.status == "ready" and old != "ready":
        notify.to_account(db, acc.id, "order", f"{p.name} tayyor! 🎁",
                          "Buyurtmangni o‘quv markazidan olib ketishing mumkin.", "shop")
    db.commit()
    return _order_dict(p, acc, st)
