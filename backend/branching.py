"""Filiallar (multi-branch) — so'rov konteksti, avtomatik filtr va avtomatik biriktirish.

Qanday ishlaydi
---------------
* CRM so'rovida `require_auth` foydalanuvchini aniqlagach `bind()` chaqiriladi va
  sessiyaga joriy filial yoziladi (`db.info[INFO_KEY]`):
    - xodim filialga biriktirilgan bo'lsa (users.branch_id) — faqat o'sha filial,
      `X-Branch-Id` sarlavhasi e'tiborga olinmaydi;
    - global xodim (users.branch_id IS NULL — egasi/bosh admin) `X-Branch-Id`
      orqali filial tanlaydi; sarlavha bo'lmasa — "Barcha filiallar" rejimi.
* `do_orm_execute` hodisasi filialga bog'liq jadvallarga `with_loader_criteria`
  qo'shadi — 250+ endpointning har biriga alohida filtr yozish shart emas.
* `before_flush` yangi yozuvlarga `branch_id` qo'yadi: avval ota yozuvdan
  (to'lov → guruh, ijara → kompyuter, moliya operatsiyasi → hisob ...), keyin
  joriy filialdan. CRM "Barcha filiallar" rejimida filialni aniqlab bo'lmasa —
  400 (avval filial tanlansin). CRM tashqarisida (ota-ona ilovasi, Payme,
  Facebook lidlari, worker) — asosiy (default) filial.

Kontekst o'rnatilmagan sessiyalarda (ota-ona ilovasi, Minar Space, worker)
hech qanday filtr qo'llanmaydi — ular avvalgidek ishlaydi.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import and_, event, insert, or_, select
from sqlalchemy.orm import Session, with_loader_criteria

from . import models

INFO_KEY = "branch_ctx"
# Filtrni bir so'rov uchun o'chirish: `.execution_options(all_branches=True)`
BYPASS_OPTION = "all_branches"

# O'z `branch_id` ustuniga ega jadvallar (qat'iy filtr)
DIRECT_MODELS = (
    models.Student, models.Group, models.Payment, models.Expense, models.Lead,
    models.Computer, models.ComputerRental, models.FinanceAccount, models.FinanceTransaction,
    models.CallActivity,
)


# ── Kontekst ────────────────────────────────────────────────────────────────

def parse_branch_header(value) -> Optional[int]:
    """`X-Branch-Id` qiymati: raqam — filial, "all"/bo'sh — barcha filiallar.
    To'g'ridan-to'g'ri chaqirilganda FastAPI `Header(...)` obyekti kelishi mumkin."""
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value or value.lower() == "all":
        return None
    try:
        n = int(value)
    except ValueError:
        raise HTTPException(400, "X-Branch-Id noto'g'ri")
    return n if n > 0 else None


def bind(db: Session, user: models.User, requested: Optional[int] = None) -> None:
    """Sessiyaga joriy filialni yozadi (CRM so'rovi uchun)."""
    if user.branch_id:
        db.info[INFO_KEY] = {"branch_id": user.branch_id, "bound": True, "user_id": user.id}
        return
    branch_id = None
    if requested:
        exists = db.execute(select(models.Branch.id).where(models.Branch.id == requested)).scalar()
        if not exists:
            raise HTTPException(400, "Bunday filial topilmadi")
        branch_id = requested
    db.info[INFO_KEY] = {"branch_id": branch_id, "bound": False, "user_id": user.id}


def context(db: Session) -> Optional[dict]:
    return db.info.get(INFO_KEY)


def current_branch_id(db: Session) -> Optional[int]:
    ctx = db.info.get(INFO_KEY)
    return ctx["branch_id"] if ctx else None


def is_global_user(user: models.User) -> bool:
    return user.branch_id is None


@contextmanager
def unscoped(db: Session):
    """Blok ichida filial filtri va tekshiruvlari o'chiriladi (tizim ishlari uchun)."""
    saved = db.info.pop(INFO_KEY, None)
    try:
        yield db
    finally:
        if saved is not None:
            db.info[INFO_KEY] = saved


def default_branch_id(db: Session) -> int:
    with db.no_autoflush:
        bid = db.execute(
            select(models.Branch.id).order_by(models.Branch.is_default.desc(), models.Branch.id).limit(1)
        ).scalar()
    if bid is None:
        # Bo'sh baza (masalan testlar): flush ichida ham chaqirilishi mumkin — Core INSERT
        with db.no_autoflush:
            bid = db.execute(
                insert(models.Branch)
                .values(name="Asosiy filial", is_default=True, is_active=True, created_at=datetime.utcnow())
                .returning(models.Branch.id)
            ).scalar()
    return bid


def resolve_branch_id(db: Session, branch_id: Optional[int] = None) -> int:
    """Aniq berilgan → joriy filial → asosiy filial."""
    return branch_id or current_branch_id(db) or default_branch_id(db)


# ── Avtomatik filtr ─────────────────────────────────────────────────────────

@event.listens_for(Session, "do_orm_execute")
def _apply_branch_scope(state):
    if not (state.is_select or state.is_update or state.is_delete):
        return
    if state.is_select and (state.is_column_load or state.is_relationship_load):
        return  # asosiy so'rovdagi kriteriya bu yuklashlarga ham tarqaladi
    ctx = state.session.info.get(INFO_KEY)
    if not ctx or ctx["branch_id"] is None:
        return
    if state.execution_options.get(BYPASS_OPTION):
        return
    b = ctx["branch_id"]
    opts = [
        with_loader_criteria(m, lambda cls: cls.branch_id == b, include_aliases=True)
        for m in DIRECT_MODELS
    ]
    opts += [
        # Global xodimlar (branch_id NULL) har bir filialda ko'rinadi
        with_loader_criteria(
            models.User, lambda cls: or_(cls.branch_id == b, cls.branch_id.is_(None)), include_aliases=True,
        ),
        with_loader_criteria(
            models.GroupStudent,
            lambda cls: cls.group_id.in_(select(models.Group.id).where(models.Group.branch_id == b)),
            include_aliases=True,
        ),
        with_loader_criteria(
            models.Attendance,
            lambda cls: cls.group_id.in_(select(models.Group.id).where(models.Group.branch_id == b)),
            include_aliases=True,
        ),
        with_loader_criteria(
            models.SpecialDiscount,
            lambda cls: cls.student_id.in_(select(models.Student.id).where(models.Student.branch_id == b)),
            include_aliases=True,
        ),
        with_loader_criteria(
            models.StudentVacation,
            lambda cls: cls.student_id.in_(select(models.Student.id).where(models.Student.branch_id == b)),
            include_aliases=True,
        ),
        with_loader_criteria(
            models.Reminder,
            lambda cls: cls.lead_id.in_(select(models.Lead.id).where(models.Lead.branch_id == b)),
            include_aliases=True,
        ),
        with_loader_criteria(
            models.StaffWarning,
            lambda cls: cls.staff_id.in_(
                select(models.User.id).where(or_(models.User.branch_id == b, models.User.branch_id.is_(None)))
            ),
            include_aliases=True,
        ),
        with_loader_criteria(
            models.SalaryOverride,
            lambda cls: cls.staff_id.in_(
                select(models.User.id).where(or_(models.User.branch_id == b, models.User.branch_id.is_(None)))
            ),
            include_aliases=True,
        ),
    ]
    # Audit: shu filial yozuvlari + umumiy obyektlar auditi (NULL — dars, tarif, bayram ...)
    opts.append(with_loader_criteria(
        models.AuditLog, lambda cls: or_(cls.branch_id == b, cls.branch_id.is_(None)), include_aliases=True,
    ))
    # Talabaga bog'liq jadvallar — talaba filiali bo'yicha
    for m in _STUDENT_CHILD_MODELS:
        opts.append(with_loader_criteria(
            m,
            lambda cls: cls.student_id.in_(select(models.Student.id).where(models.Student.branch_id == b)),
            include_aliases=True,
        ))
    opts += [
        # Coin: talabasiz yozuvlar (o'qituvchi byudjeti) — guruh filiali bo'yicha
        with_loader_criteria(
            models.CoinTransaction,
            lambda cls: or_(
                cls.student_id.in_(select(models.Student.id).where(models.Student.branch_id == b)),
                and_(cls.student_id.is_(None),
                     or_(cls.group_id.is_(None),
                         cls.group_id.in_(select(models.Group.id).where(models.Group.branch_id == b)))),
            ),
            include_aliases=True,
        ),
        # Ota-onalar — shu filialda farzandi borlar
        with_loader_criteria(
            models.Parent,
            lambda cls: cls.id.in_(
                select(models.ParentChild.parent_id).where(
                    models.ParentChild.student_id.in_(select(models.Student.id).where(models.Student.branch_id == b))
                )
            ),
            include_aliases=True,
        ),
    ]
    state.statement = state.statement.options(*opts)


_STUDENT_CHILD_MODELS = (
    models.Grade, models.TeacherFeedback, models.PaymentNote, models.HomeworkSubmission,
    models.StudentVisit, models.GroupCertificate, models.Certificate,
)


# ── Yangi yozuvlarga filial biriktirish ─────────────────────────────────────

# Ota yozuvlar avval qayta ishlanadi (yangi guruh + uning to'lovi bitta flush'da)
_PRIORITY = {
    models.Student: 0, models.Group: 0, models.Computer: 0, models.FinanceAccount: 0,
    models.Lead: 1, models.Expense: 1,
    models.Payment: 2, models.ComputerRental: 2,
    models.FinanceTransaction: 3,
    models.CallActivity: 4,
}

# Umumiy obyektlar auditi — branch_id NULL, hamma filialga ko'rinadi (filial ma'lumoti emas)
GLOBAL_AUDIT_TYPES = frozenset({
    "tariff", "holiday", "lesson", "parent_release_config", "event", "branch", "course",
    "lead_stage", "lead_source", "discipline_code", "expense_category", "finance_setting",
})

# Audit / qo'ng'iroq yozuvi qaysi obyekt haqida bo'lsa — o'sha obyekt filiali
_ENTITY_MODELS = {
    "student": models.Student, "payment": models.Payment, "finance_tx": models.FinanceTransaction,
    "expense": models.Expense, "group": models.Group, "lead": models.Lead,
    "computer": models.Computer, "computer_rental": models.ComputerRental,
    "student_visit": models.StudentVisit, "student_vacation": models.StudentVacation,
    "special_discount": models.SpecialDiscount, "member_tariff": models.GroupStudent,
    "coin": models.CoinTransaction, "teacher_feedback": models.TeacherFeedback, "grade": models.Grade,
    "payment_note": models.PaymentNote, "certificate": models.Certificate,
    "group_certificate": models.GroupCertificate, "finance_account": models.FinanceAccount,
    "user": models.User, "user_salary": models.User, "salary_override": models.User,
    "staff_warning": models.StaffWarning, "homework": models.Homework,
}


def _row_branch(session: Session, model, pk) -> Optional[int]:
    """Yozuvning filiali: o'z branch_id'si, bo'lmasa talaba / guruh / xodim orqali."""
    if pk is None:
        return None
    if hasattr(model, "branch_id"):
        return parent_branch(session, model, pk)
    for fk, parent in (("student_id", models.Student), ("group_id", models.Group), ("staff_id", models.User)):
        if hasattr(model, fk):
            with session.no_autoflush:
                ref = session.execute(
                    select(getattr(model, fk)).where(model.id == pk).execution_options(**{BYPASS_OPTION: True})
                ).scalar()
            b = parent_branch(session, parent, ref)
            if b is not None:
                return b
    return None


def entity_branch(session: Session, entity_type: Optional[str], entity_id) -> Optional[int]:
    if entity_id is None:
        return None
    if entity_type == "parent":
        # Ota-ona — birinchi farzandining filiali
        with session.no_autoflush:
            sid = session.execute(
                select(models.ParentChild.student_id).where(models.ParentChild.parent_id == entity_id)
                .order_by(models.ParentChild.id).limit(1).execution_options(**{BYPASS_OPTION: True})
            ).scalar()
        return parent_branch(session, models.Student, sid)
    if entity_type == "minar_account":
        from .minar.models import MinarAccount
        with session.no_autoflush:
            sid = session.execute(
                select(MinarAccount.student_id).where(MinarAccount.id == entity_id)
                .execution_options(**{BYPASS_OPTION: True})
            ).scalar()
        return parent_branch(session, models.Student, sid)
    model = _ENTITY_MODELS.get(entity_type or "")
    return _row_branch(session, model, entity_id) if model is not None else None

# model → [(relationship atributi | None, FK atributi, ota model)]
_PARENTS = {
    models.Payment: [("group", "group_id", models.Group), ("student", "student_id", models.Student)],
    models.ComputerRental: [(None, "computer_id", models.Computer), (None, "student_id", models.Student)],
    models.FinanceTransaction: [
        (None, "account_id", models.FinanceAccount), (None, "payment_id", models.Payment),
        (None, "expense_id", models.Expense), (None, "group_id", models.Group),
        (None, "student_id", models.Student),
    ],
    models.Expense: [(None, "staff_id", models.User)],
    models.Lead: [(None, "interested_group_id", models.Group)],
}


def _parent_branch(session: Session, obj, rel: Optional[str], fk: str, model) -> Optional[int]:
    if rel and obj.__dict__.get(rel) is not None:
        return getattr(obj.__dict__[rel], "branch_id", None)
    pk = getattr(obj, fk, None)
    if pk is None:
        return None
    cached = session.identity_map.get(Session.identity_key(model, pk))
    if cached is not None:
        return cached.branch_id
    with session.no_autoflush:
        return session.execute(
            select(model.branch_id).where(model.id == pk).execution_options(**{BYPASS_OPTION: True})
        ).scalar()


def parent_branch(session: Session, model, pk) -> Optional[int]:
    """Ota yozuvning filiali (filtrsiz) — masalan to'lov uchun guruh filiali."""
    if pk is None:
        return None
    with session.no_autoflush:
        return session.execute(
            select(model.branch_id).where(model.id == pk).execution_options(**{BYPASS_OPTION: True})
        ).scalar()


def _only_active_branch(session: Session) -> Optional[int]:
    """Faqat bitta faol filial bo'lsa — uning id'si ("Barcha filiallar" rejimida
    tanlash shart emas); bir nechta bo'lsa None (bo'sh baza — asosiy filial)."""
    with session.no_autoflush:
        ids = session.execute(
            select(models.Branch.id).where(models.Branch.is_active == True).limit(2)  # noqa: E712
        ).scalars().all()
    if len(ids) == 1:
        return ids[0]
    return default_branch_id(session) if not ids else None


@event.listens_for(Session, "before_flush")
def _assign_branch(session, flush_context, instances):
    ctx = session.info.get(INFO_KEY)
    for obj in [o for o in session.new if isinstance(o, models.AuditLog)]:
        if obj.branch_id is None:
            # Obyekt filiali → joriy filial → NULL (umumiy, faqat "Barcha filiallar"da)
            b = entity_branch(session, obj.entity_type, obj.entity_id) or (ctx or {}).get("branch_id")
            if b is None and obj.entity_type not in GLOBAL_AUDIT_TYPES:
                b = _only_active_branch(session) or default_branch_id(session)
            obj.branch_id = b
    pending = [o for o in session.new if type(o) in _PRIORITY or isinstance(o, models.User)]
    if not pending:
        return
    default_cache = []

    def _default():
        if not default_cache:
            default_cache.append(default_branch_id(session))
        return default_cache[0]

    for obj in sorted(pending, key=lambda o: _PRIORITY.get(type(o), -1)):
        if isinstance(obj, models.User):
            # Filial xodimi yaratgan xodim faqat o'sha filialga tegishli bo'ladi
            if ctx and ctx["bound"]:
                obj.branch_id = ctx["branch_id"]
            continue
        derived = obj.branch_id
        if derived is None and isinstance(obj, models.CallActivity):
            derived = entity_branch(session, obj.entity_type, obj.entity_id)
        if derived is None:
            for rel, fk, model in _PARENTS.get(type(obj), ()):
                derived = _parent_branch(session, obj, rel, fk, model)
                if derived is not None:
                    break
        if ctx and ctx["bound"] and derived is not None and derived != ctx["branch_id"]:
            raise HTTPException(403, "Boshqa filialga tegishli yozuv bilan ishlash mumkin emas")
        if derived is None and ctx:
            derived = ctx["branch_id"]
            if derived is None:
                derived = _only_active_branch(session)
            if derived is None:
                raise HTTPException(
                    400, "Yangi yozuv qo'shish uchun yuqoridan filialni tanlang (hozir: Barcha filiallar)",
                )
        obj.branch_id = derived if derived is not None else _default()
