"""Ota-ona API uchun Pydantic sxemalar — Flutter ilovasi bilan shartnoma.

Qoidalar (docs/parent-api/README.md): snake_case, pul — butun so'm (int),
sana — YYYY-MM-DD, vaqt — ISO-8601 +05:00, ro'yxatlar — xom JSON array.
"Nullable" deb belgilanmagan maydonlar hech qachon null bo'lmaydi.
"""
from __future__ import annotations

from datetime import datetime, date
from typing import List, Optional

from pydantic import BaseModel, Field, validator

from ..security import parent_password_problem


class _Strict(BaseModel):
    class Config:
        extra = "forbid"     # himoyalangan maydonlarni (phone, role, child_ids ...) yuborib bo'lmaydi


# ── Auth ─────────────────────────────────────────────────────────────────────

class ParentLoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=1, max_length=200)


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str


class RefreshRequest(BaseModel):
    refresh_token: str = Field(..., min_length=1, max_length=200)


class ParentChangePasswordRequest(_Strict):
    """Ota-ona joriy parolini bilgan holda o'zi almashtiradi. Parollar trim qilinmaydi."""
    current_password: str = Field(..., min_length=1, max_length=200)
    new_password: str = Field(..., min_length=1, max_length=200)

    @validator("new_password")
    def _policy(cls, v, values):
        problem = parent_password_problem(v)
        if problem:
            raise ValueError(problem)
        if values.get("current_password") == v:
            raise ValueError("Yangi parol joriy paroldan farq qilsin.")
        return v


# ── App configuration ──────────────────────────────────────────────────────

class ParentAppCapabilities(BaseModel):
    payments_enabled: bool = False
    payment_providers: List[str] = []
    account_deletion_enabled: bool = True
    privacy_policy_url: str


# ── Profil / bolalar ─────────────────────────────────────────────────────────

class ParentProfile(BaseModel):
    display_name: str
    full_name: str
    phone: str


class ParentProfileUpdate(_Strict):
    display_name: Optional[str] = None
    avatar_base64: Optional[str] = Field(None, max_length=3_000_000)

    @validator("display_name")
    def _name(cls, v):
        if v is None:
            raise ValueError("display_name null bo'lishi mumkin emas")
        v = v.strip()
        if not 1 <= len(v) <= 100:
            raise ValueError("Ism 1–100 belgi bo'lishi kerak")
        return v


class ChildRead(BaseModel):
    id: int
    full_name: str
    group_name: str = ""
    stage: str = ""
    teacher_name: str = ""
    schedule: str = ""
    tariff: int = 0
    start_date: Optional[date] = None       # nullable
    discount_percent: int = 0
    avatar: Optional[str] = None            # nullable, HTTPS


# ── To'lov ───────────────────────────────────────────────────────────────────

class ChildGroupFee(BaseModel):
    group_id: int
    group_name: str
    owed: int
    paid: int
    remaining: int


class ChildPaymentItem(BaseModel):
    amount: int
    month: int
    year: int
    paid_at: datetime
    recorded_by_name: str = ""
    notes: Optional[str] = None             # nullable
    group_name: Optional[str] = None        # nullable


class ChildPaymentSummary(BaseModel):
    month: int
    year: int
    total_owed: int
    total_paid: int
    advance_balance: int
    advance_applied: int
    debt: int
    payment_status: str                     # paid | partial | debtor
    groups: List[ChildGroupFee]
    recent_payments: List[ChildPaymentItem]


class PayRequest(_Strict):
    amount: int = Field(..., gt=0)
    group_id: int
    provider: str = Field(..., regex="^(payme|click|uzum)$")

    @validator("amount", pre=True)
    def _int_amount(cls, v):
        # 250000.5 yoki "250 000" emas — faqat butun son
        if isinstance(v, bool) or (isinstance(v, float) and not v.is_integer()):
            raise ValueError("Musbat butun son kiriting.")
        return v


class CheckoutResponse(BaseModel):
    checkout_url: str


# ── Davomat ──────────────────────────────────────────────────────────────────

class AttendanceRecord(BaseModel):
    lesson_date: date
    is_present: bool
    group_name: Optional[str] = None        # nullable


class ChildAttendance(BaseModel):
    percent: int
    records: List[AttendanceRecord]


# ── Jadval ───────────────────────────────────────────────────────────────────

class ScheduleSlotRead(BaseModel):
    day_of_week: int                        # 1 = Dushanba .. 7 = Yakshanba
    start_time: str                         # HH:mm
    end_time: str                           # HH:mm
    group_name: str = ""
    teacher_name: str = ""
    stage: str = ""
    room: Optional[str] = None              # nullable


# ── Bildirishnomalar ─────────────────────────────────────────────────────────

class ParentNotificationRead(BaseModel):
    id: int
    type: str                               # payment | attendance | announcement
    title: str
    body: str = ""
    created_at: datetime
    is_read: bool


# ── O'quv jarayoni ───────────────────────────────────────────────────────────

class GradeRead(BaseModel):
    subject: str
    score: int
    max_score: int
    date: date


class HomeworkRead(BaseModel):
    id: int
    title: str
    due_date: datetime                      # aniq muddat, +05:00
    status: str                             # pending | submitted | graded


class FeedbackRead(BaseModel):
    teacher_name: str
    comment: str
    date: date


class TeacherContact(BaseModel):
    """Mobil ilova Map<String,String> sifatida o'qiydi — faqat string qiymatlar."""
    name: str
    phone: str = ""
    telegram: str = ""


class CertificateRead(BaseModel):
    id: int
    title: str
    issue_date: date
    url: str                                # imzolangan, muddatli HTTPS havola


# ── Qo'shimcha (joriy ilova chaqirmaydi, eski versiyalar uchun saqlangan) ────

class EventRead(BaseModel):
    id: int
    title: str
    description: Optional[str] = None
    date: datetime
    location: Optional[str] = None


class CoinItem(BaseModel):
    amount: int
    reason: Optional[str] = None
    teacher_name: Optional[str] = None
    date: datetime


class ChildCoins(BaseModel):
    total: int
    recent: List[CoinItem]
