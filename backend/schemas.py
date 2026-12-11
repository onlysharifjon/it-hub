from datetime import datetime, date
from decimal import Decimal
from typing import Optional, List, Literal

from pydantic import BaseModel, Field, validator, conint

from .models import UserRole, LeadStatus
from . import uploads_sign


# ── Auth ─────────────────────────────────────────────────────────────────────

class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


# ── Users ─────────────────────────────────────────────────────────────────────

class UserRead(BaseModel):
    id: int
    username: str
    full_name: Optional[str] = None
    role: UserRole
    is_active: bool
    avatar: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    salary_exempt: bool = False
    blocked_reason:  Optional[str] = None
    blocked_contact: Optional[str] = None
    blocked_at:      Optional[datetime] = None
    expires_at:      Optional[datetime] = None
    created_at: datetime
    finance_permissions: List[str] = []   # Moliya bo'limi huquqlari (admin — hammasi)
    branch_id: Optional[int] = None        # NULL = barcha filiallar
    branch_name: Optional[str] = None
    branch_is_default: Optional[bool] = None   # False — asosiy bo'lmagan filial (Telegram bot yopiq)

    # /uploads faqat imzoli havola bilan ochiladi (backend/uploads_sign.py)
    @validator("avatar")
    def _sign_avatar(cls, v):
        return uploads_sign.sign(v)

    class Config:
        orm_mode = True


class UserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=100)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: Optional[str] = None
    role: UserRole = UserRole.teacher
    expires_at: Optional[datetime] = None
    telegram_chat_id: Optional[str] = Field(None, max_length=50)
    branch_id: Optional[int] = None   # yuborilmasa — joriy filial; null — barcha filiallar


class UserUpdate(BaseModel):
    password:        Optional[str]      = Field(None, min_length=8, max_length=128)
    full_name:       Optional[str]      = None
    role:            Optional[UserRole] = None
    is_active:       Optional[bool]     = None
    expires_at:      Optional[datetime] = None
    blocked_reason:  Optional[str]      = None
    blocked_contact: Optional[str]      = None
    telegram_chat_id: Optional[str]     = Field(None, max_length=50)
    salary:          Optional[Decimal]  = Field(None, ge=0, le=Decimal("9999999999.99"))
    salary_exempt:   Optional[bool]     = None
    branch_id:       Optional[int]      = None   # faqat yuborilganda o'zgaradi (null — barcha filiallar)


class ProfileUpdate(BaseModel):
    """O'z profilini tahrirlash — har qanday foydalanuvchi o'zi uchun."""
    full_name:        Optional[str] = Field(None, max_length=200)
    password:         Optional[str] = Field(None, min_length=8, max_length=128)
    current_password: Optional[str] = None


# ── Leads ─────────────────────────────────────────────────────────────────────

# ── Lead stages (pipeline) ──────────────────────────────────────────────────

class LeadStageCreate(BaseModel):
    name:  str = Field(..., min_length=1, max_length=80)
    color: str = Field("slate", max_length=20)
    icon:  str = Field("circle", max_length=40)
    kind:  str = Field("lead", regex="^(lead|won|lost)$")


class LeadStageUpdate(BaseModel):
    name:  Optional[str] = Field(None, min_length=1, max_length=80)
    color: Optional[str] = None
    icon:  Optional[str] = None
    kind:  Optional[str] = Field(None, regex="^(lead|won|lost)$")
    is_archived: Optional[bool] = None


class LeadStageRead(BaseModel):
    id:          int
    name:        str
    slug:        str
    order:       int
    color:       str
    icon:        str
    kind:        str
    is_archived: bool
    lead_count:  int = 0

    class Config:
        orm_mode = True


class StageReorder(BaseModel):
    ordered_ids: List[int]


# ── Lead sources ────────────────────────────────────────────────────────────

class LeadSourceCreate(BaseModel):
    name:        str  = Field(..., min_length=1, max_length=80)
    is_campaign: bool = False


class LeadSourceUpdate(BaseModel):
    name:        Optional[str]  = Field(None, min_length=1, max_length=80)
    is_campaign: Optional[bool] = None
    is_active:   Optional[bool] = None
    referrer_id: Optional[int]  = None


class LeadSourceRead(BaseModel):
    id:          int
    name:        str
    is_campaign: bool
    is_default:  bool
    is_active:   bool
    referrer_id: Optional[int] = None

    class Config:
        orm_mode = True


# ── Lead activities (timeline) ──────────────────────────────────────────────

class LeadActivityRead(BaseModel):
    id:          int
    action:      str
    description: Optional[str]      = None
    author_name: Optional[str]      = None
    created_at:  datetime

    class Config:
        orm_mode = True


# ── Leads ───────────────────────────────────────────────────────────────────

def _validate_phone(v: Optional[str]) -> Optional[str]:
    """Telefonda kamida 7 ta raqam bo'lishi shart.

    Ilgari faqat `min_length=7` (belgilar soni) tekshirilardi, shuning uchun
    bazaga "Maxsud", "Xa", "91" kabi qiymatlar tushib qolgan va ular ustidagi
    "Qo'ng'iroq qilish" tugmasi ishlamas edi.
    """
    if v is None:
        return v
    v = v.strip()
    if not v:
        return None
    digits = sum(c.isdigit() for c in v)
    if digits < 7:
        raise ValueError("Telefon raqamida kamida 7 ta raqam bo'lishi kerak")
    return v


class LeadCreate(BaseModel):
    full_name:           str            = Field(..., min_length=2, max_length=200)
    phone:               str            = Field(..., min_length=7, max_length=30)
    course_interest:     Optional[str]  = None
    source_id:           Optional[int]  = None
    notes:               Optional[str]  = None
    date_of_birth:       Optional[date]  = None
    parent_phone:        Optional[str]  = Field(None, max_length=30)
    parent2_phone:       Optional[str]  = Field(None, max_length=30)
    interested_group_id: Optional[int]  = None

    _v_phone = validator("phone", "parent_phone", "parent2_phone", allow_reuse=True)(_validate_phone)


class LeadUpdate(BaseModel):
    """Lidni tahrirlash — faqat yuborilgan maydonlar o'zgaradi."""
    full_name:           Optional[str]  = Field(None, min_length=2, max_length=200)
    phone:               Optional[str]  = Field(None, min_length=7, max_length=30)
    course_interest:     Optional[str]  = None
    source_id:           Optional[int]  = None
    notes:               Optional[str]  = None
    callback_at:         Optional[datetime] = None
    date_of_birth:       Optional[date] = None
    parent_phone:        Optional[str]  = Field(None, max_length=30)
    parent2_phone:       Optional[str]  = Field(None, max_length=30)
    interested_group_id: Optional[int]  = None

    _v_phone = validator("phone", "parent_phone", "parent2_phone", allow_reuse=True)(_validate_phone)


class LeadNoteCreate(BaseModel):
    """Lidga izoh (sanasiz) — tarixga `note` sifatida yoziladi."""
    body: str = Field(..., min_length=1, max_length=2000)


class LeadConvert(BaseModel):
    """Lidni talabaga aylantirish."""
    group_id:     Optional[int] = None    # darhol guruhga qo'shish (ixtiyoriy)
    tariff_id:    Optional[int] = None
    father_name:  Optional[str] = Field(None, max_length=200)
    mother_name:  Optional[str] = Field(None, max_length=200)
    is_demo:      bool          = False   # hali demo darsga kelmagan bo'lsa
    keep_lead:    bool          = True    # lid tarixi saqlansin (o'chirilmasin)


class LeadStatusUpdate(BaseModel):
    # Bosqichlar sozlanadigan bo'lgani uchun (LeadStage) bu yerda qat'iy enum
    # bo'lishi mumkin emas — "demo", "reapplication" kabi keyin qo'shilgan
    # bosqichlar enum'da yo'q va 422 xatoga olib kelardi.
    status:      str                = Field(..., min_length=1, max_length=30)
    callback_at: Optional[datetime] = None
    notes:       Optional[str]      = None


class LeadStageMove(BaseModel):
    stage_id:    int
    callback_at: Optional[datetime] = None
    notes:       Optional[str]      = None


class LeadRead(BaseModel):
    id:              int
    full_name:       str
    phone:           str
    course_interest: Optional[str]      = None
    status:          str
    stage_id:        Optional[int]      = None
    branch_id:       Optional[int]      = None
    stage_name:      Optional[str]      = None
    stage_color:     Optional[str]      = None
    stage_icon:      Optional[str]      = None
    stage_kind:      Optional[str]      = None
    source_id:       Optional[int]      = None
    source_name:     Optional[str]      = None
    callback_at:     Optional[datetime] = None
    notes:           Optional[str]      = None
    date_of_birth:       Optional[date] = None
    parent_phone:        Optional[str]  = None
    parent2_phone:       Optional[str]  = None
    interested_group_id: Optional[int]  = None
    interested_group_name: Optional[str] = None
    is_shared:       bool               = False
    claimed_by_id:   Optional[int]      = None
    claimed_by_name: Optional[str]      = None
    created_by_id:   int
    created_by_name: Optional[str]      = None
    updated_by_name: Optional[str]      = None
    referred_by_id:  Optional[int]      = None
    referred_by_name: Optional[str]     = None
    phone_display:   Optional[str]      = None   # +998 XX XXX XX XX ko'rinishi
    is_overdue:      bool               = False  # callback_at o'tib ketganmi
    created_at:      datetime
    updated_at:      Optional[datetime] = None
    next_reminder_body:   Optional[str]      = None
    next_reminder_due_at: Optional[datetime] = None

    class Config:
        orm_mode = True


class LeadStageStat(BaseModel):
    slug:  str
    name:  str
    color: str
    icon:  str
    kind:  str
    order: int
    count: int


class LeadStatsRead(BaseModel):
    total:  int
    stages: List[LeadStageStat]


# ── Reminders / tasks ───────────────────────────────────────────────────────

class ReminderCreate(BaseModel):
    lead_id:        int
    due_at:         datetime
    body:           Optional[str] = None
    kind:           str = Field("call", regex="^(call|visit|other)$")
    assigned_to_id: Optional[int] = None


class ReminderUpdate(BaseModel):
    due_at:         Optional[datetime] = None
    body:           Optional[str]      = None
    kind:           Optional[str]      = Field(None, regex="^(call|visit|other)$")
    status:         Optional[str]      = Field(None, regex="^(pending|done|dismissed)$")
    snoozed_until:  Optional[datetime] = None
    assigned_to_id: Optional[int]      = None


class ReminderRead(BaseModel):
    id:               int
    lead_id:          int
    lead_name:        Optional[str]      = None
    lead_phone:       Optional[str]      = None
    assigned_to_id:   Optional[int]      = None
    assigned_to_name: Optional[str]      = None
    due_at:           datetime
    body:             Optional[str]      = None
    kind:             str
    status:           str
    snoozed_until:    Optional[datetime] = None
    is_overdue:       bool = False
    created_at:       datetime

    class Config:
        orm_mode = True


class CommentMonthStat(BaseModel):
    period: str
    count:  int


class CommentAuthorStat(BaseModel):
    author_name: str
    count:       int


class CommentStatsRead(BaseModel):
    total:         int
    first_at:      Optional[datetime] = None
    last_at:       Optional[datetime] = None
    months:        List[CommentMonthStat]  = []
    busiest_month: Optional[CommentMonthStat] = None
    by_author:     List[CommentAuthorStat] = []


# ── Notifications ───────────────────────────────────────────────────────────

class NotificationRead(BaseModel):
    id:                int
    notification_type: str
    title:             str
    body:              Optional[str] = None
    link:              Optional[str] = None
    is_read:           bool
    created_at:        datetime

    class Config:
        orm_mode = True


# ── Lead analytics ──────────────────────────────────────────────────────────

class FunnelStep(BaseModel):
    slug:       str
    name:       str
    color:      str
    count:      int
    percentage: float


class SourceStat(BaseModel):
    source:          str
    total:           int
    enrolled:        int
    conversion_rate: float


class ReferralMonth(BaseModel):
    period:      str   # "YYYY-MM"
    leads_count: int
    paid_count:  int


class ReferralFunnel(BaseModel):
    """Hozirgi (jonli) holat bo'yicha bosqichlar: Target → Canceled | Waiting → Comming → Payed."""
    target:   int
    canceled: int
    waiting:  int
    comming:  int
    payed:    int


class ReferrerStat(BaseModel):
    referrer_id:   int
    referrer_name: str
    total_leads:   int
    total_paid:    int
    months:        List[ReferralMonth]
    funnel:        ReferralFunnel


class LeadAnalyticsRead(BaseModel):
    total:        int
    won:          int
    lost:         int
    conversion:   float
    distribution: List[FunnelStep]
    sources:      List[SourceStat]
    referrals:    List[ReferrerStat] = []


# ── Conversion Tree (lid oqimi tahlili) ─────────────────────────────────────
#
# Tugun kaliti (`key`) — bosqich ID'si emas, MATN. Sabab: bosqich o'zgarishlari
# tarixi (`lead_activities.meta_json`) bosqich NOMINI saqlaydi, ID'sini emas.
# Admin bosqichni o'chirsa yoki qayta nomlasa, eski yozuvlar baribir tarixda
# qoladi. Shuning uchun mavjud bosqichlar "s<id>" kalitini, tarixda uchraydigan
# lekin endi mavjud bo'lmagan nomlar esa "h:<nom>" kalitini oladi — daraxt
# hech qachon ma'lumot yo'qotmaydi.

class TreeStageNode(BaseModel):
    key:      str
    id:       Optional[int]  = None
    name:     str
    slug:     Optional[str]  = None
    color:    Optional[str]  = None
    kind:     str                       # lead | won | lost | unknown
    order:    int
    count:    int                       # shu bosqichga YETIB KELGAN lidlar soni
    percent:  float
    lead_ids: List[int] = []


class TreeTransition(BaseModel):
    from_key:  str
    to_key:    str
    from_name: str
    to_name:   str
    count:     int
    percent:   float                    # `from` bosqichiga yetgan lidlarga nisbatan
    kind:      str                      # normal | skip | back | won | lost
    lead_ids:  List[int] = []


class TreeInsight(BaseModel):
    kind:     str                       # bottleneck | warning | success | info
    title:    str
    detail:   Optional[str] = None
    value:    Optional[str] = None
    from_key: Optional[str] = None      # bosilganda daraxtda shu o'tishni ochish uchun
    to_key:   Optional[str] = None
    stage_key: Optional[str] = None


class TreeSourceStat(BaseModel):
    id:         Optional[int] = None
    name:       str
    leads:      int
    won:        int
    conversion: float
    revenue:    float
    lead_ids:   List[int] = []


class TreeOperatorStat(BaseModel):
    id:         Optional[int] = None
    name:       str
    leads:      int
    won:        int
    conversion: float
    revenue:    float


class ConversionTreeRead(BaseModel):
    month:                  int
    year:                   int
    total_leads:            int
    won_leads:              int
    lost_leads:             int
    open_leads:             int
    conversion_rate:        float
    revenue:                float
    avg_conversion_days:    Optional[float] = None
    median_conversion_days: Optional[float] = None
    avg_revenue_per_won:    Optional[float] = None
    direct_conversions:     int = 0
    direct_conversion_ids:  List[int] = []
    students_created:       int = 0
    won_without_student:    int = 0
    won_without_student_ids: List[int] = []
    stages:                 List[TreeStageNode] = []
    transitions:            List[TreeTransition] = []
    insights:               List[TreeInsight] = []
    sources:                List[TreeSourceStat] = []
    operators:              List[TreeOperatorStat] = []
    can_see_operators:      bool = False
    scope:                  str = "all"      # all | own — qaysi lidlar hisobga olingani



# ── Ish markazi / qo'ng'iroq faoliyati ──────────────────────────────────────

class WorkTaskRead(BaseModel):
    source_key:    str
    task_type:     str
    task_label:    str
    title:         str
    reason:        Optional[str] = None
    priority:      str
    status:        str = "new"
    due_at:        Optional[datetime] = None
    overdue:       bool = False
    entity_type:   Optional[str] = None
    entity_id:     Optional[int] = None
    phone:         Optional[str] = None
    phone2:        Optional[str] = None
    assigned_to_id:   Optional[int] = None
    assigned_to_name: Optional[str] = None
    meta:          dict = {}
    last_outcome:  Optional[str] = None
    last_note:     Optional[str] = None
    completed_at:  Optional[datetime] = None
    postponed_to:  Optional[datetime] = None
    is_manual:     bool = False


class WorkCenterKpi(BaseModel):
    total:     int = 0
    completed: int = 0
    remaining: int = 0
    critical:  int = 0
    overdue:   int = 0


class DailyCallStats(BaseModel):
    calls:            int = 0
    connected:        int = 0
    no_answer:        int = 0
    callbacks:        int = 0
    payment_calls:    int = 0
    absence_calls:    int = 0
    completed_tasks:  int = 0


class WorkCenterRead(BaseModel):
    date:         str
    kpi:          WorkCenterKpi
    tasks:        List[WorkTaskRead] = []
    completed:    List[WorkTaskRead] = []
    daily:        DailyCallStats
    scope_user_id: Optional[int] = None
    can_pick_user: bool = False


class WorkTaskCreate(BaseModel):
    title:        str = Field(..., min_length=1, max_length=200)
    reason:       Optional[str] = None
    priority:     str = Field("normal", max_length=12)
    due_at:       Optional[datetime] = None
    entity_type:  Optional[str] = Field(None, max_length=16)
    entity_id:    Optional[int] = None
    assigned_to_id: Optional[int] = None


class WorkTaskUpdate(BaseModel):
    status:       str = Field(..., max_length=12)   # completed|skipped|postponed|cancelled|in_progress|new
    postponed_to: Optional[datetime] = None
    note:         Optional[str] = None
    # Generatordan kelgan vazifa hali bazada bo'lmasligi mumkin — kalitni
    # to'ldirish uchun kerakli kontekst.
    task_type:    Optional[str] = None
    title:        Optional[str] = None
    entity_type:  Optional[str] = None
    entity_id:    Optional[int] = None
    priority:     Optional[str] = None


class CallActivityCreate(BaseModel):
    entity_type:  str = Field(..., max_length=16)   # lead | student
    entity_id:    int
    outcome:      str = Field(..., max_length=32)
    note:         Optional[str] = None
    next_action:  Optional[str] = Field(None, max_length=32)
    next_action_at: Optional[datetime] = None
    duration_sec: Optional[int] = None
    source_key:   Optional[str] = Field(None, max_length=160)
    task_type:    Optional[str] = Field(None, max_length=32)
    payment_promise: Optional[str] = Field(None, max_length=16)
    promised_at:  Optional[date] = None
    complete_task: bool = True


class CallActivityRead(BaseModel):
    id:             int
    user_id:        int
    user_name:      Optional[str] = None
    entity_type:    str
    entity_id:      int
    entity_name:    Optional[str] = None
    phone:          Optional[str] = None
    task_type:      Optional[str] = None
    outcome:        str
    outcome_label:  Optional[str] = None
    note:           Optional[str] = None
    next_action:    Optional[str] = None
    next_action_at: Optional[datetime] = None
    duration_sec:   Optional[int] = None
    state_before:   Optional[str] = None
    state_after:    Optional[str] = None
    payment_promise: Optional[str] = None
    promised_at:    Optional[date] = None
    created_at:     datetime
    edited_at:      Optional[datetime] = None
    edited_by_name: Optional[str] = None
    original_note:  Optional[str] = None

    class Config:
        orm_mode = True


class CallActivityPage(BaseModel):
    items: List[CallActivityRead] = []
    total: int = 0
    page:  int = 1
    pages: int = 1


class OperatorStat(BaseModel):
    id:              int
    name:            str
    role:            Optional[str] = None
    calls:           int = 0
    connected:       int = 0
    no_answer:       int = 0
    completed_tasks: int = 0
    callbacks:       int = 0
    payment_calls:   int = 0
    absence_calls:   int = 0
    leads_handled:   int = 0
    connect_rate:    float = 0.0


class TeamActivityRead(BaseModel):
    date_from:        date
    date_to:          date
    total_calls:      int = 0
    connected:        int = 0
    no_answer:        int = 0
    completed_tasks:  int = 0
    callbacks:        int = 0
    payment_calls:    int = 0
    absence_calls:    int = 0
    connect_rate:     float = 0.0
    avg_calls_per_operator: float = 0.0
    operators:        List[OperatorStat] = []
    insights:         List[TreeInsight] = []


class OperatorDetailRead(BaseModel):
    operator:   OperatorStat
    date_from:  date
    date_to:    date
    calls:      List[CallActivityRead] = []
    tasks:      List[WorkTaskRead] = []



# ── Intake forms (public lead capture) ──────────────────────────────────────

class IntakeFormCreate(BaseModel):
    name:        str           = Field(..., min_length=1, max_length=150)
    title:       Optional[str] = None
    description: Optional[str] = None
    source_id:   Optional[int] = None


class IntakeFormUpdate(BaseModel):
    name:        Optional[str]  = Field(None, min_length=1, max_length=150)
    title:       Optional[str]  = None
    description: Optional[str]  = None
    source_id:   Optional[int]  = None
    is_active:   Optional[bool] = None


class IntakeFormRead(BaseModel):
    id:          int
    slug:        str
    name:        str
    title:       Optional[str] = None
    description: Optional[str] = None
    source_id:   Optional[int] = None
    source_name: Optional[str] = None
    is_active:   bool
    submissions: int
    created_at:  datetime

    class Config:
        orm_mode = True


class PublicIntakeConfig(BaseModel):
    slug:        str
    name:        str
    title:       Optional[str] = None
    description: Optional[str] = None
    is_active:   bool


class PublicLeadSubmit(BaseModel):
    full_name:       str           = Field(..., min_length=2, max_length=200)
    phone:           str           = Field(..., min_length=7, max_length=30)
    course_interest: Optional[str] = Field(None, max_length=200)
    parent_phone:    Optional[str] = Field(None, max_length=30)
    notes:           Optional[str] = Field(None, max_length=2000)


class FacebookLeadIn(BaseModel):
    """Make.com Facebook Lead Ads webhook'idan keladigan tana — hamma maydon
    Optional, chunki Facebook formasida (masalan faqat email so'raydigan
    formalarda) telefon ham, boshqa maydonlar ham bo'lmasligi mumkin."""
    full_name:    Optional[str] = Field(None, max_length=200)
    phone:        Optional[str] = Field(None, max_length=30)
    email:        Optional[str] = Field(None, max_length=200)
    form_name:    Optional[str] = Field(None, max_length=200)
    created_time: Optional[str] = None


class BlockUserRequest(BaseModel):
    reason:  str = Field(..., min_length=3)
    contact: str = Field(..., min_length=3)


# ── Lessons ───────────────────────────────────────────────────────────────────

LESSON_CATEGORIES = {'foundation', 'frontend', 'backend', 'fullstack'}


class LessonRead(BaseModel):
    id: int
    category: str
    lesson_number: int
    title: str
    section: Optional[str] = None
    guide: Optional[str] = None
    homework: Optional[str] = None
    extra_notes: Optional[str] = None
    updated_at: Optional[datetime] = None
    updated_by_username: Optional[str] = None

    class Config:
        orm_mode = True

    @classmethod
    def from_orm(cls, obj):
        data = super().from_orm(obj)
        if obj.updated_by_user:
            data.updated_by_username = obj.updated_by_user.username
        return data


class LessonCreate(BaseModel):
    category: str = Field('foundation')
    lesson_number: int = Field(..., ge=1)
    title: str = Field(..., min_length=1, max_length=500)
    section: Optional[str] = None
    guide: Optional[str] = None
    homework: Optional[str] = None
    extra_notes: Optional[str] = None


class LessonUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=500)
    section: Optional[str] = None
    guide: Optional[str] = None
    homework: Optional[str] = None
    extra_notes: Optional[str] = None


class ReorderItem(BaseModel):
    id: int
    lesson_number: int


class ReorderRequest(BaseModel):
    items: List[ReorderItem]


# ── Audit Log ─────────────────────────────────────────────────────────────────

class AuditLogRead(BaseModel):
    id: int
    entity_type: str
    entity_id: Optional[int]
    action: str
    changed_by_id: int
    changed_by_username: Optional[str] = None
    changed_at: datetime
    old_value: Optional[str] = None
    new_value: Optional[str] = None

    class Config:
        orm_mode = True

    @classmethod
    def from_orm(cls, obj):
        data = super().from_orm(obj)
        if obj.changed_by_user:
            data.changed_by_username = obj.changed_by_user.username
        return data


# ── Students ──────────────────────────────────────────────────────────────────

# ── Courses ───────────────────────────────────────────────────────────────────

class CourseRead(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    total_lessons: int
    duration_months: Optional[int] = None
    is_active: bool
    created_at: datetime

    class Config:
        orm_mode = True


class CourseCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=200)
    description: Optional[str] = None
    total_lessons: int = Field(..., ge=1)
    duration_months: Optional[int] = Field(None, ge=1)


class CourseUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=200)
    description: Optional[str] = None
    total_lessons: Optional[int] = Field(None, ge=1)
    duration_months: Optional[int] = Field(None, ge=1)
    is_active: Optional[bool] = None


# ── Tariffs ───────────────────────────────────────────────────────────────────

class TariffRead(BaseModel):
    id: int
    name: str
    price: Decimal
    description: Optional[str] = None
    is_active: bool
    created_at: datetime

    class Config:
        orm_mode = True


_MAX_MONEY = Decimal("9999999999.99")  # Numeric(12,2) ustunlarining maksimal qiymati

class TariffCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=200)
    price: Decimal = Field(..., ge=0, le=_MAX_MONEY)
    description: Optional[str] = None


class TariffUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=200)
    price: Optional[Decimal] = Field(None, ge=0, le=_MAX_MONEY)
    description: Optional[str] = None
    is_active: Optional[bool] = None


# ── Students ──────────────────────────────────────────────────────────────────

# Talaba qayerdan kelgani (manba statusi)
StudentSource = Literal['facebook', 'minar']


class StudentRead(BaseModel):
    id: int
    full_name: str
    phone1: str
    father_name:  Optional[str] = None
    father_phone: Optional[str] = None
    mother_name:  Optional[str] = None
    mother_phone: Optional[str] = None
    telegram_id: Optional[str] = None
    telegram_user_id: Optional[str] = None
    photo: Optional[str] = None
    photo_url:   Optional[str] = None
    notes: Optional[str] = None
    advance_balance: Optional[Decimal] = Decimal('0')
    is_active: bool
    is_archived: bool = False
    is_demo: bool = False
    is_test: bool = False          # test talaba — moliya/hisobotlarga kirmaydi
    source: Optional[str] = None   # facebook | minar
    sales_credited: bool = False   # sales rolidagi xodimga allaqachon +1 hisoblanganmi
    created_at: datetime
    updated_at: Optional[datetime] = None
    group_count: Optional[int] = 0
    group_names: Optional[List[str]] = []
    # Joriy oy to'lov holati
    owed_month:      Optional[Decimal] = None
    paid_month:      Optional[Decimal] = None
    debt:            Optional[Decimal] = None
    advance_applied: Optional[Decimal] = None   # qarzni qoplashga ishlatilgan avans
    payment_status:  Optional[str]     = None   # paid | partial | debtor | none

    class Config:
        orm_mode = True


class CameraCheckin(BaseModel):
    student_id:  int
    event:       str                   # "arrival" | "departure" | "keldi" | "ketdi"
    person_type: Optional[str] = "student"   # "student" | "staff"
    detected_at: Optional[datetime] = None


class StudentCreate(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=200)
    phone1: str = Field(..., min_length=7, max_length=20)
    father_name:  Optional[str] = Field(None, max_length=200)
    father_phone: Optional[str] = Field(None, max_length=20)
    mother_name:  Optional[str] = Field(None, max_length=200)
    mother_phone: Optional[str] = Field(None, max_length=20)
    telegram_id: Optional[str] = Field(None, max_length=120)
    telegram_user_id: Optional[str] = Field(None, max_length=50)
    notes: Optional[str] = None
    advance: Decimal = Field(Decimal('0'), ge=0)   # avans (yangi ro'yxatda)
    is_demo: bool = False   # Demo bo'limidan qo'shilsa — hali demo darsga kelmagan
    source: StudentSource   # qayerdan kelgani — ro'yxatga olishda majburiy


class StudentUpdate(BaseModel):
    full_name: Optional[str] = Field(None, min_length=2, max_length=200)
    phone1: Optional[str] = Field(None, min_length=7, max_length=20)
    father_name:  Optional[str] = Field(None, max_length=200)
    father_phone: Optional[str] = Field(None, max_length=20)
    mother_name:  Optional[str] = Field(None, max_length=200)
    mother_phone: Optional[str] = Field(None, max_length=20)
    telegram_id: Optional[str] = Field(None, max_length=120)
    telegram_user_id: Optional[str] = Field(None, max_length=50)
    notes: Optional[str] = None
    is_active: Optional[bool] = None
    is_archived: Optional[bool] = None
    is_demo: Optional[bool] = None
    is_test: Optional[bool] = None   # faqat admin o'zgartira oladi
    source: Optional[StudentSource] = None
    advance_balance: Optional[Decimal] = Field(None, ge=0, le=_MAX_MONEY)  # faqat admin o'zgartira oladi


# ── Groups ────────────────────────────────────────────────────────────────────

class GroupStudentRead(BaseModel):
    id: int
    student_id: int
    student_name: Optional[str] = None
    student_phone: Optional[str] = None
    joined_at: datetime
    tariff_id: Optional[int] = None
    tariff_name: Optional[str] = None
    tariff_price: Optional[Decimal] = None

    class Config:
        orm_mode = True


STAGE_LABELS = {'foundation': 'Foundation', 'fullstack': 'Fullstack', 'frontend': 'Frontend', 'backend': 'Backend'}
STAGE_TOTAL_LESSONS = {'foundation': 24, 'fullstack': 108, 'frontend': 72, 'backend': 108}


class GroupRead(BaseModel):
    id: int
    name: str
    stage: str = 'foundation'
    course_id: Optional[int] = None
    course_name: Optional[str] = None
    teacher_id: Optional[int] = None
    teacher_name: Optional[str] = None
    course_price: Decimal
    schedule: Optional[str] = None
    lesson_time: Optional[str] = None
    start_date: Optional[datetime] = None
    is_active: bool
    telegram_chat_id: Optional[str] = None
    created_at: datetime
    student_count: Optional[int] = 0
    total_lessons: int = 24
    completed_lessons: int = 0
    remaining_lessons: int = 24
    progress_pct: float = 0.0

    class Config:
        orm_mode = True


class GroupDetail(GroupRead):
    members: List[GroupStudentRead] = []


class GroupCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=200)
    stage: str = Field('foundation')
    course_id: Optional[int] = None
    teacher_id: Optional[int] = None
    course_price: Decimal = Field(..., ge=0)
    schedule: Optional[str] = Field(None, max_length=200)
    lesson_time: Optional[str] = Field(None, max_length=5, regex=r"^\d{2}:\d{2}$")
    start_date: Optional[datetime] = None
    telegram_chat_id: Optional[str] = Field(None, max_length=50)


class GroupUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=200)
    stage: Optional[str] = None
    course_id: Optional[int] = None
    teacher_id: Optional[int] = None
    course_price: Optional[Decimal] = Field(None, ge=0)
    schedule: Optional[str] = Field(None, max_length=200)
    lesson_time: Optional[str] = Field(None, max_length=5, regex=r"^\d{2}:\d{2}$")
    start_date: Optional[datetime] = None
    is_active: Optional[bool] = None
    telegram_chat_id: Optional[str] = Field(None, max_length=50)


class AddStudentToGroup(BaseModel):
    student_id: int
    tariff_id: Optional[int] = None


class MemberTariffUpdate(BaseModel):
    tariff_id: Optional[int] = None   # None — tarifsiz (guruh narxi)


# ── Payments ──────────────────────────────────────────────────────────────────

class StudentGroupFee(BaseModel):
    group_id:   int
    group_name: str
    owed:       Decimal
    paid:       Decimal
    remaining:  Decimal


class StudentPaymentSummary(BaseModel):
    student_id:      int
    student_name:    str
    month:           int
    year:            int
    advance_balance: Decimal
    total_owed:      Decimal
    total_paid:      Decimal
    debt:            Decimal
    payment_status:  str
    groups:          List[StudentGroupFee]
    recent_payments: List["PaymentRead"]


class PaymentRead(BaseModel):
    id: int
    student_id: int
    student_name: Optional[str] = None
    group_id: int
    group_name: Optional[str] = None
    amount: Decimal
    month: int
    year: int
    paid_at: datetime
    notes: Optional[str] = None
    via_sales: bool = False
    recorded_by_name: Optional[str] = None    # kim qabul qilgan
    # Oylik qarz holati (student-group-month bo'yicha):
    expected: Optional[Decimal] = None    # to'liq oylik summa
    paid_total: Optional[Decimal] = None  # shu oy uchun jami to'langan
    remaining: Optional[Decimal] = None   # qolgan summa
    status: Optional[str] = None          # 'paid' | 'partial'

    class Config:
        orm_mode = True


StudentPaymentSummary.update_forward_refs()


class PaymentCreate(BaseModel):
    student_id: int
    group_id: int
    amount: Decimal = Field(..., gt=0, le=_MAX_MONEY)
    month: int = Field(..., ge=1, le=12)
    year: int = Field(..., ge=2020)
    notes: Optional[str] = None
    via_sales: bool = False
    # Moliya: qaysi usulda va qaysi kassaga (berilmasa — naqd, "Asosiy kassa")
    method: Optional[Literal['cash', 'card', 'bank_transfer']] = None
    account_id: Optional[int] = None


class PaymentUpdate(BaseModel):
    # student_id/group_id ataylab kiritilmagan: to'lov tahrirlanganda talaba/guruh
    # o'zgartirib bo'lmasligi kerak (main.py:update_payment create_payment'dagi kabi
    # a'zolik/guruh holatini qayta tekshirmaydi — shu maydonlarning yo'qligi
    # yagona himoya). Kengaytirsangiz, update_payment'ga ham mos tekshiruv qo'shing.
    amount: Optional[Decimal] = Field(None, gt=0, le=_MAX_MONEY)
    month: Optional[int] = Field(None, ge=1, le=12)
    year: Optional[int] = Field(None, ge=2020)
    notes: Optional[str] = None
    via_sales: Optional[bool] = None


# ── Expenses ──────────────────────────────────────────────────────────────────

class ExpenseRead(BaseModel):
    id: int
    name: str
    amount: Decimal
    month: int
    year: int
    category: str = 'other'
    staff_id: Optional[int] = None
    staff_name: Optional[str] = None
    created_at: datetime

    class Config:
        orm_mode = True


class ExpenseCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=300)
    amount: Decimal = Field(..., gt=0, le=_MAX_MONEY)
    # E'tiborga olinmaydi — oy/yil har doim kiritilgan sanadan (Toshkent) olinadi
    month: Optional[int] = Field(None, ge=1, le=12)
    year: Optional[int] = Field(None, ge=2020)
    category: Literal['other', 'salary'] = 'other'
    staff_id: Optional[int] = None


class ExpenseUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=300)
    amount: Optional[Decimal] = Field(None, gt=0, le=_MAX_MONEY)
    month: Optional[int] = Field(None, ge=1, le=12)
    year: Optional[int] = Field(None, ge=2020)
    category: Optional[Literal['other', 'salary']] = None
    staff_id: Optional[int] = None


# ── Salary ────────────────────────────────────────────────────────────────────

class SalaryStaffRow(BaseModel):
    staff_id: int
    full_name: str
    role: UserRole
    salary: Decimal = Decimal('0')
    paid: Decimal = Decimal('0')
    remaining: Decimal = Decimal('0')
    auto: bool = False                          # True — formula bo'yicha hisoblangan (qo'lda o'zgartirilmagan)
    student_count: Optional[int] = None          # faqat o'qituvchi uchun — shu oy o'qitgan talabalar soni
    auto_salary: Optional[Decimal] = None         # faqat o'qituvchi uchun — formula bo'yicha hisob (override bo'lsa ham)
    is_internship: bool = False                   # shu oy uchun "stajirovka" belgilangan — oylik 0
    has_override: bool = False                    # shu oy uchun qo'lda override mavjud (auto emas)
    is_active: bool = True                        # False — xodim bloklangan (qarzi yopilmagani uchun ro'yxatda)


class SalaryOverview(BaseModel):
    month: int
    year: int
    rows: List[SalaryStaffRow]
    total_salary: Decimal = Decimal('0')
    total_paid: Decimal = Decimal('0')


class SalarySetRequest(BaseModel):
    salary: Decimal = Field(Decimal('0'), ge=0, le=_MAX_MONEY)
    is_internship: bool = False                   # true bo'lsa — amount 0 ga majburlanadi, shu oy "stajirovka"


class SalaryBreakdownItem(BaseModel):
    group_id: int
    group_name: str
    student_id: int
    student_name: str
    lessons_held: int
    attended: int
    per_lesson: Decimal
    share: Decimal


class SalaryBreakdown(BaseModel):
    staff_id: int
    month: int
    year: int
    base_salary: Decimal = Decimal('0')
    per_student_total: Decimal = Decimal('0')
    student_bonus_unit: Decimal = Decimal('50000')  # 1 talaba to'liq oy qatnasa oladigan bonus
    items: List[SalaryBreakdownItem] = []
    total: Decimal = Decimal('0')


# ── Group certificates (dizaynli, HTML/print shabloni) ───────────────────────
# Eslatma: bu `Certificate`/`CertificateRead` (talaba profilidagi PDF-fayl
# havolali sertifikat) dan farqli, alohida ("guruh sertifikati") funksiya.

class GroupCertificateOut(BaseModel):
    id: int
    group_id: int
    student_id: int
    cert_number: str
    student_name: str
    course_label: str
    issue_date: str
    signer_name: str
    signer_title: str

    class Config:
        orm_mode = True


class GroupCertificateGenerateRequest(BaseModel):
    course_label: str = ''
    issue_date: str = ''
    signer_name: str = "Sharifjon Mo'minov"
    signer_title: str = 'CEO'
    student_ids: Optional[List[int]] = None   # null — guruhning barcha a'zolari


class GroupCertificateUpdateItem(BaseModel):
    id: int
    student_name: Optional[str] = None
    cert_number: Optional[str] = None
    course_label: Optional[str] = None
    issue_date: Optional[str] = None
    signer_name: Optional[str] = None
    signer_title: Optional[str] = None


class GroupCertificateBulkUpdateRequest(BaseModel):
    items: List[GroupCertificateUpdateItem]


# ── Statistics ────────────────────────────────────────────────────────────────

class MonthlyStats(BaseModel):
    year: int
    month: int
    total_income: Decimal
    payment_count: int
    active_students: int
    active_groups: int
    teacher_salary: Decimal = Decimal('0')
    external_expenses: Decimal = Decimal('0')
    total_expenses: Decimal = Decimal('0')
    net_profit: Decimal = Decimal('0')


class PageMeta(BaseModel):
    total: int
    page: int
    page_size: int
    total_pages: int


class StatsOverview(BaseModel):
    total_students: int
    active_students: int
    total_groups: int
    active_groups: int
    this_month_income: Decimal
    last_month_income: Decimal
    income_change_pct: float
    teacher_salary: Decimal = Decimal('0')
    external_expenses: Decimal = Decimal('0')
    total_expenses: Decimal = Decimal('0')
    net_profit: Decimal = Decimal('0')
    attendance_rate: float = 0.0      # joriy oy: belgilangan yozuvlardan "keldi" foizi
    total_teachers: int = 0           # faol o'qituvchilar soni
    monthly_history: List[MonthlyStats]


# ── Parent akkaunt boshqaruvi (hunter/admin) ─────────────────────────────────

class ParentAccountCreate(BaseModel):
    full_name:    str            = Field(..., min_length=2, max_length=200)
    phone:        str            = Field(..., min_length=7, max_length=30)
    username:     Optional[str]  = Field(None, min_length=3, max_length=100)  # bo'sh -> telefon
    password:     Optional[str]  = Field(None, min_length=6, max_length=128)  # bo'sh -> avto (ism + oxirgi 4 raqam)
    display_name: Optional[str]  = Field(None, max_length=120)
    student_ids:  List[int]      = []


class ParentAccountUpdate(BaseModel):
    full_name:    Optional[str]  = Field(None, min_length=2, max_length=200)
    display_name: Optional[str]  = None
    phone:        Optional[str]  = Field(None, min_length=7, max_length=30)
    is_active:    Optional[bool] = None


class ResetParentPassword(BaseModel):
    password: Optional[str] = Field(None, min_length=6, max_length=128)   # bo'sh -> avto (ism + oxirgi 4 raqam)


class ParentBulkItem(BaseModel):
    student_id: int
    guardian:   Literal["mother", "father"]                 # talaba kartasidagi ona yoki ota


class ParentBulkCreate(BaseModel):
    items: List[ParentBulkItem] = Field(..., min_items=1, max_items=300)


class ParentBulkRow(BaseModel):
    student_id:   int
    student_name: Optional[str] = None
    guardian:     str
    status:       Literal["created", "linked", "skipped"]  # linked — mavjud akkauntga biriktirildi
    reason:       Optional[str] = None
    parent_id:    Optional[int] = None
    full_name:    Optional[str] = None
    username:     Optional[str] = None
    password:     Optional[str] = None                     # faqat status=created (bir marta)


class ParentBulkResult(BaseModel):
    created: int
    linked:  int
    skipped: int
    rows:    List[ParentBulkRow]


class ParentCredentialRow(BaseModel):
    full_name: str           = Field(..., min_length=1, max_length=200)
    username:  str           = Field(..., min_length=1, max_length=100)
    password:  str           = Field(..., min_length=1, max_length=128)
    children:  Optional[str] = Field(None, max_length=500)


class ParentCredentialsExport(BaseModel):
    format: Literal["xlsx", "pdf"]
    rows:   List[ParentCredentialRow] = Field(..., min_items=1, max_items=500)


class LinkChildRequest(BaseModel):
    student_id: int


class ParentChildInfo(BaseModel):
    student_id:   int
    student_name: str


class ParentAccountRead(BaseModel):
    id:           int
    full_name:    str
    display_name: Optional[str] = None
    phone:        str
    username:     str
    is_active:    bool
    created_at:   datetime
    children:     List[ParentChildInfo] = []

    class Config:
        orm_mode = True


class ParentAccountCreated(ParentAccountRead):
    # Yaratilganda parolni BIR MARTA qaytaramiz (keyin ko'rsatilmaydi)
    generated_password: Optional[str] = None


class ParentBroadcastRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=4000)


class ParentBroadcastResult(BaseModel):
    total:  int
    sent:   int
    failed: int
    sample_errors: List[str] = []


class StaffBroadcastRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=4000)


class StaffBroadcastResult(BaseModel):
    total:  int
    sent:   int
    failed: int
    sample_errors: List[str] = []


# ── Schedule slotlar (strukturaviy jadval) ───────────────────────────────────

class ScheduleSlotCreate(BaseModel):
    day_of_week: int           = Field(..., ge=1, le=7)   # 1=Du .. 7=Yak
    start_time:  str           = Field(..., regex=r"^\d{2}:\d{2}$")
    end_time:    str           = Field(..., regex=r"^\d{2}:\d{2}$")
    room:        Optional[str] = Field(None, max_length=50)


class ScheduleSlotRead(BaseModel):
    id:          int
    group_id:    int
    day_of_week: int
    start_time:  str
    end_time:    str
    room:        Optional[str] = None

    class Config:
        orm_mode = True


# ── Student visits (Notifications: keldi/ketdi) ──────────────────────────────

class StudentVisitRead(BaseModel):
    id: int
    student_id: int
    student_name: Optional[str] = None
    student_photo: Optional[str] = None
    kind: str                                # arrived | left
    noted_by_name: Optional[str] = None
    telegram_sent: bool = False
    telegram_error: Optional[str] = None
    created_at: datetime

    class Config:
        orm_mode = True


class StudentVisitCreate(BaseModel):
    student_id: int
    kind: str = Field(..., regex="^(arrived|left)$")


# ── Special chegirmalar ───────────────────────────────────────────────────────

class SpecialDiscountRead(BaseModel):
    id: int
    student_id: int
    student_name: Optional[str] = None
    group_id: Optional[int] = None
    group_name: Optional[str] = None
    kind: str                                # free_month | monthly | one_time
    amount: Optional[Decimal] = None
    month: Optional[int] = None
    year: Optional[int] = None
    reason: Optional[str] = None
    is_active: bool
    created_by_name: Optional[str] = None
    created_at: datetime

    class Config:
        orm_mode = True


class SpecialDiscountCreate(BaseModel):
    student_id: int
    group_id: Optional[int] = None           # NULL = barcha guruhlar
    kind: str = Field(..., regex="^(free_month|monthly|one_time)$")
    amount: Optional[Decimal] = Field(None, gt=0, le=_MAX_MONEY)   # monthly/one_time uchun
    month: Optional[int] = Field(None, ge=1, le=12) # free_month/one_time uchun
    year: Optional[int] = Field(None, ge=2020)      # free_month/one_time uchun
    reason: Optional[str] = Field(None, max_length=300)


class SpecialDiscountUpdate(BaseModel):
    is_active: Optional[bool] = None
    reason: Optional[str] = Field(None, max_length=300)


# ── Student vacations (talaba ta'tili) ────────────────────────────────────────

class StudentVacationRead(BaseModel):
    id: int
    student_id: int
    start_date: date
    end_date: date
    reason: Optional[str] = None
    created_by_name: Optional[str] = None
    created_at: datetime

    class Config:
        orm_mode = True


class StudentVacationCreate(BaseModel):
    start_date: date
    end_date: date
    reason: Optional[str] = Field(None, max_length=300)

    @validator("end_date")
    def _end_after_start(cls, v, values):
        start = values.get("start_date")
        if start and v < start:
            raise ValueError("Tugash sanasi boshlanish sanasidan oldin bo'lishi mumkin emas")
        return v


# ── Holidays (dam olish kunlari) ──────────────────────────────────────────────

class HolidayRead(BaseModel):
    id: int
    name: str
    start_date: date
    end_date: date
    created_by_name: Optional[str] = None
    created_at: datetime

    class Config:
        orm_mode = True


class HolidayCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=300)
    start_date: date
    end_date: date


# ── Homework (uy vazifasi) ────────────────────────────────────────────────────

class HomeworkRead(BaseModel):
    id: int
    group_id: int
    group_name: Optional[str] = None
    lesson_id: Optional[int] = None
    lesson_number: Optional[int] = None
    lesson_title: Optional[str] = None
    text: str
    lesson_date: date
    created_by_name: Optional[str] = None
    created_at: datetime
    telegram_sent: bool = False
    telegram_error: Optional[str] = None
    submitted_count: int = 0      # tekshirilishi kerak bo'lgan javoblar
    graded_count: int = 0

    class Config:
        orm_mode = True


class HomeworkSubmissionRead(BaseModel):
    student_id: int
    full_name: str
    has_space_account: bool = False
    status: str                    # pending | submitted | graded
    answer: Optional[str] = None
    link: Optional[str] = None
    submitted_at: Optional[datetime] = None
    grade: Optional[int] = None
    teacher_comment: Optional[str] = None
    coins: int = 0
    graded_at: Optional[datetime] = None


class HomeworkGrade(BaseModel):
    grade: int = Field(..., ge=0, le=100)
    comment: Optional[str] = Field(None, max_length=1000)
    coins: int = Field(0, ge=0, le=20)


class HomeworkCreate(BaseModel):
    text: str = Field(..., min_length=2)
    lesson_date: Optional[date] = None       # default: bugun
    lesson_id: Optional[int] = None          # metodikadagi dars (ixtiyoriy)
    lesson_number: Optional[int] = None
    lesson_title: Optional[str] = Field(None, max_length=500)


class NextLessonInfo(BaseModel):
    """Guruh uchun metodika bo'yicha navbatdagi (bugungi) dars."""
    lesson_id: Optional[int] = None
    lesson_number: Optional[int] = None
    lesson_title: Optional[str] = None
    homework: Optional[str] = None
    category: Optional[str] = None
    completed_lessons: int = 0
    total_lessons: int = 0


# ── Akademik: baholar / izohlar / sertifikatlar / tadbirlar ──────────────────

class StudentBrief(BaseModel):
    id: int
    full_name: str


class AcademicGroupOption(BaseModel):
    """Baholash mumkin bo'lgan guruh + talabalari (teacher — faqat o'z guruhlari)."""
    group_id: int
    group_name: str
    students: List[StudentBrief]


class GradeRead(BaseModel):
    id: int
    student_id: int
    student_name: Optional[str] = None
    group_id: Optional[int] = None
    group_name: Optional[str] = None
    subject: str
    score: int
    max_score: int
    exam_type: str
    exam_date: date
    comment: Optional[str] = None
    created_by_name: Optional[str] = None
    created_at: datetime


class GradeCreate(BaseModel):
    student_id: int
    group_id: Optional[int] = None
    subject: str = Field(..., min_length=1, max_length=200)
    score: int = Field(..., ge=0)
    max_score: int = Field(100, gt=0)
    exam_type: str = Field("exam", regex="^(exam|test|quiz|project)$")
    exam_date: Optional[date] = None         # default: bugun
    comment: Optional[str] = None


class GradeUpdate(BaseModel):
    subject: Optional[str] = Field(None, min_length=1, max_length=200)
    score: Optional[int] = Field(None, ge=0)
    max_score: Optional[int] = Field(None, gt=0)
    exam_type: Optional[str] = Field(None, regex="^(exam|test|quiz|project)$")
    exam_date: Optional[date] = None
    comment: Optional[str] = None


class TeacherFeedbackRead(BaseModel):
    id: int
    student_id: int
    student_name: Optional[str] = None
    group_id: Optional[int] = None
    group_name: Optional[str] = None
    teacher_name: Optional[str] = None
    comment: str
    created_at: datetime
    status: str = "new"                                  # new | resolved | no_answer
    status_updated_by_name: Optional[str] = None
    status_updated_at: Optional[datetime] = None


class TeacherFeedbackStatusUpdate(BaseModel):
    status: Literal["new", "resolved", "no_answer"]


class TeacherFeedbackCreate(BaseModel):
    student_id: int
    group_id: Optional[int] = None
    comment: str = Field(..., min_length=2)


class TeacherFeedbackUpdate(BaseModel):
    comment: str = Field(..., min_length=2)


class PaymentNoteRead(BaseModel):
    id: int
    student_id: int
    student_name: Optional[str] = None
    comment: str
    created_by_name: Optional[str] = None
    created_at: datetime


class PaymentNoteCreate(BaseModel):
    student_id: int
    comment: str = Field(..., min_length=2)


class CertificateRead(BaseModel):
    id: int
    student_id: int
    student_name: Optional[str] = None
    title: str
    file_url: str
    issued_at: Optional[date] = None
    created_by_name: Optional[str] = None
    created_at: datetime


class CertificateCreate(BaseModel):
    student_id: int
    title: str = Field(..., min_length=2, max_length=300)
    file_url: str = Field(..., min_length=5, max_length=500)
    issued_at: Optional[date] = None


class CertificateUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=2, max_length=300)
    file_url: Optional[str] = Field(None, min_length=5, max_length=500)
    issued_at: Optional[date] = None


class EventRead(BaseModel):
    id: int
    title: str
    description: Optional[str] = None
    event_date: datetime
    location: Optional[str] = None
    is_active: bool = True
    created_by_name: Optional[str] = None
    created_at: datetime


class EventCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=300)
    description: Optional[str] = None
    event_date: datetime
    location: Optional[str] = Field(None, max_length=300)


class EventUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=2, max_length=300)
    description: Optional[str] = None
    event_date: Optional[datetime] = None
    location: Optional[str] = Field(None, max_length=300)
    is_active: Optional[bool] = None


# ── Coinlar ──────────────────────────────────────────────────────────────────

class CoinSummary(BaseModel):
    """Joriy oy uchun coin budjeti (teacher uchun limit, admin uchun cheksiz)."""
    month: int
    year: int
    budget: Optional[int] = None             # None — cheksiz (admin/metodist/hunter)
    spent: int = 0
    remaining: Optional[int] = None          # None — cheksiz


class CoinGive(BaseModel):
    student_id: int
    group_id: Optional[int] = None
    amount: conint(strict=True, ge=1, le=70)  # student monthly cap is also checked transactionally
    reason: Optional[str] = Field(None, max_length=300)


class CoinGroupItem(BaseModel):
    student_id: int
    amount: conint(strict=True, ge=1, le=70)


class CoinGiveGroup(BaseModel):
    """Guruh o'quvchilariga bir martada coin berish — har biriga o'z miqdori."""
    group_id: int
    items: List[CoinGroupItem] = Field(..., min_items=1, max_items=200)
    reason: Optional[str] = Field(None, max_length=300)


class CoinGroupSkipped(BaseModel):
    student_id: int
    student_name: Optional[str] = None
    reason: str


class CoinTransactionRead(BaseModel):
    automatic: bool = False
    id: int
    student_id: int
    student_name: Optional[str] = None
    group_name: Optional[str] = None
    teacher_id: int
    teacher_name: Optional[str] = None
    amount: int
    reason: Optional[str] = None
    created_at: datetime


class StudentCoinTotal(BaseModel):
    student_id: int
    student_name: str
    total: int


class CoinDeduct(BaseModel):
    """Admin talabadan coin yechadi (jarima/tuzatish) — manfiy yozuv sifatida saqlanadi."""
    student_id: int
    amount: int = Field(..., ge=1, le=100000)
    reason: Optional[str] = Field(None, max_length=300)


# ── Staff warnings (audit) ────────────────────────────────────────────────────

class StaffOption(BaseModel):
    id: int
    full_name: Optional[str] = None
    username: str
    role: str
    telegram_chat_id: Optional[str] = None
    is_active: bool = True

    class Config:
        orm_mode = True


class StaffTelegramUpdate(BaseModel):
    telegram_chat_id: Optional[str] = Field(None, max_length=50)


class DisciplineCodeRead(BaseModel):
    id: int
    code: str
    severity: str
    short_name: str
    text: str
    is_active: bool

    class Config:
        orm_mode = True


class StaffWarningRead(BaseModel):
    id: int
    staff_id: int
    staff_name: Optional[str] = None
    issued_by_id: int
    issued_by_name: Optional[str] = None
    discipline_code_id: Optional[int] = None
    code: Optional[str] = None
    severity: str
    reason: str
    photo_path: Optional[str] = None
    created_at: datetime
    notified_at: Optional[datetime] = None
    notify_error: Optional[str] = None
    cancelled_at: Optional[datetime] = None
    cancelled_by_name: Optional[str] = None

    class Config:
        orm_mode = True


class StaffWarningCreate(BaseModel):
    staff_id: int
    discipline_code_id: Optional[int] = None
    # discipline_code_id berilmasa, severity+reason qo'lda kiritiladi (erkin ogohlantirish)
    severity: Optional[str] = Field(None, regex="^(gray|yellow|red)$")
    reason: Optional[str] = Field(None, max_length=2000)


# ── Bot boshqaruvi (Employee/Role/Sozlama/Taklif havolalari — bot.db'dan) ────────

class BotRoleRead(BaseModel):
    id: int
    name: str
    is_active: bool
    is_parent: bool

    class Config:
        orm_mode = True


class BotRoleCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    is_parent: bool = False


class BotEmployeeRead(BaseModel):
    id: int
    telegram_id: int
    full_name: str
    username: Optional[str] = None
    role_id: Optional[int] = None
    role_name: Optional[str] = None
    is_admin: bool
    is_superadmin: bool

    class Config:
        orm_mode = True


class BotEmployeeRoleSet(BaseModel):
    role_id: Optional[int] = None  # None = rolni olib tashlash


class BotEmployeeAdminSet(BaseModel):
    tier: Optional[str] = Field(None, regex="^(admin|superadmin)$")  # None = adminlikdan olish


class BotSettingValue(BaseModel):
    value: str = Field(..., max_length=255)


class BotInviteLinkCreate(BaseModel):
    tier: str = Field(..., regex="^(admin|superadmin)$")


class BotInviteLinkRead(BaseModel):
    token: str
    tier: str
    link: str
    used: bool


class BotChatRead(BaseModel):
    chat_id: int
    display_name: str
    kind: str               # student | staff | unknown
    last_text: Optional[str] = None
    last_direction: Optional[str] = None
    last_sent_ok: bool = True
    last_at: Optional[datetime] = None
    message_count: int = 0
    branch_id: Optional[int] = None    # suhbat filiali (Toshkent/Buxoro inbox'lari alohida)
    branch_name: Optional[str] = None


class BotMessageRead(BaseModel):
    id: int
    chat_id: int
    direction: str
    full_name: Optional[str] = None
    username: Optional[str] = None
    text: Optional[str] = None
    message_type: str
    sent_ok: bool
    created_at: datetime

    class Config:
        orm_mode = True


# ── Kompyuter berish (bron) ──────────────────────────────────────────────────

class ComputerCreate(BaseModel):
    number: int = Field(..., ge=1, le=9999)
    name: Optional[str] = Field(None, max_length=120)
    note: Optional[str] = None


class ComputerUpdate(BaseModel):
    number: Optional[int] = Field(None, ge=1, le=9999)
    name: Optional[str] = Field(None, max_length=120)
    note: Optional[str] = None


class ComputerGive(BaseModel):
    student_id: int
    note: Optional[str] = None


class ComputerReturn(BaseModel):
    note: Optional[str] = None


class ComputerBulkCreate(BaseModel):
    number_from: int = Field(..., ge=1, le=9999)
    number_to: int = Field(..., ge=1, le=9999)


# ── Filiallar ─────────────────────────────────────────────────────────────────

class BranchBase(BaseModel):
    name:    str = Field(..., min_length=2, max_length=120)
    city:    Optional[str] = Field(None, max_length=120)
    address: Optional[str] = Field(None, max_length=300)
    phone:   Optional[str] = Field(None, max_length=30)


class BranchCreate(BranchBase):
    pass


class BranchUpdate(BaseModel):
    name:       Optional[str]  = Field(None, min_length=2, max_length=120)
    city:       Optional[str]  = Field(None, max_length=120)
    address:    Optional[str]  = Field(None, max_length=300)
    phone:      Optional[str]  = Field(None, max_length=30)
    is_active:  Optional[bool] = None
    is_default: Optional[bool] = None


class BranchRead(BranchBase):
    id:         int
    is_default: bool
    is_active:  bool
    created_at: datetime
    students_count: int = 0
    groups_count:   int = 0
    staff_count:    int = 0

    class Config:
        orm_mode = True


class BranchMove(BaseModel):
    branch_id: int


class CoinGroupGiveResult(BaseModel):
    given: int
    total_amount: int
    transactions: List[CoinTransactionRead]
    skipped: List[CoinGroupSkipped]
