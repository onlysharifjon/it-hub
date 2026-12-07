"""Minar Space jadvallari. Barcha nomlar `minar_` bilan boshlanadi (CRM jadvallari bilan aralashmasin)."""
from datetime import datetime

from sqlalchemy import (
    BigInteger, Boolean, Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint,
)

from ..database import Base


class MinarAccount(Base):
    """O'quvchining Minar Space akkaunti (CRM `students` bilan 1:1)."""
    __tablename__ = "minar_accounts"

    id = Column(Integer, primary_key=True, index=True)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False, unique=True)
    login_id = Column(String(20), nullable=False, unique=True, index=True)   # "MA0042" (katta harf)
    password_hash = Column(String(255), nullable=False)
    course = Column(String(20), nullable=False, default="HTML")              # HTML | CSS | JavaScript
    course_override = Column(String(20), nullable=True)
    age_band = Column(String(10), nullable=True)
    active_group_id = Column(Integer, ForeignKey("groups.id", ondelete="SET NULL"), nullable=True)
    character = Column(String(10), nullable=False, default="robo")           # robo | foxy | drako
    equipment = Column(Text, nullable=False, default="{}")                   # {"hat": "cap", ...} JSON
    xp = Column(BigInteger, nullable=False, default=0)
    streak = Column(Integer, nullable=False, default=0)
    last_login = Column(String(10), nullable=True)                           # YYYY-MM-DD (Toshkent)
    is_active = Column(Boolean, nullable=False, default=True)
    # Test akkaunt: arxivlangan "talaba"ga bog'langan (CRM hisoblari va reytingga kirmaydi),
    # lekin login qila oladi.
    is_test = Column(Boolean, nullable=False, default=False)
    # Ommaviy o'chirish ("Space'ni o'chirish" tugmasi) tufayli is_active=False bo'lgan akkaunt.
    # Qayta yoqilganda faqat shu belgili akkauntlar tiklanadi (qo'lda bloklanganlar emas).
    bulk_suspended = Column(Boolean, nullable=False, default=False, server_default="false")
    failed_attempts = Column(Integer, nullable=False, default=0)
    locked_until = Column(DateTime, nullable=True)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    last_login_at = Column(DateTime, nullable=True)
    password_changed_at = Column(DateTime, nullable=True)


class MinarSpaceLock(Base):
    """Space kirishini ommaviy o'chirish: scope = "all" (barcha akkauntlar) yoki "group:<id>"."""
    __tablename__ = "minar_space_locks"

    scope = Column(String(40), primary_key=True)
    group_id = Column(Integer, ForeignKey("groups.id", ondelete="CASCADE"), nullable=True, index=True)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class MinarSession(Base):
    __tablename__ = "minar_sessions"

    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey("minar_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String(64), nullable=False, unique=True, index=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=False)
    last_seen_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    # QR orqali kirilganda: shu vaqtgacha eski parolsiz yangi parol o'rnatish mumkin
    password_reset_until = Column(DateTime, nullable=True)


class MinarLedger(Base):
    """Ilova ichida topilgan/sarflangan coinlar. Uniqueness: (account_id, ref_key)."""
    __tablename__ = "minar_ledger"
    __table_args__ = (UniqueConstraint("account_id", "ref_key", name="uq_minar_ledger_ref"),)

    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey("minar_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    ref_key = Column(String(120), nullable=False)      # checkin:DATE | game:ID | lesson:COURSE-N | quest:DATE:Q | purchase:REQ
    kind = Column(String(12), nullable=False)          # checkin | game | lesson | quest | purchase
    title = Column(String(200), nullable=False)
    amount = Column(Integer, nullable=False)
    local_date = Column(String(10), nullable=False, index=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class MinarResult(Base):
    __tablename__ = "minar_results"
    __table_args__ = (UniqueConstraint("account_id", "result_id", name="uq_minar_result"),)

    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey("minar_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    result_id = Column(String(64), nullable=False)
    game = Column(String(12), nullable=False)
    payload = Column(Text, nullable=False)             # tekshirilgan maydonlar (JSON)
    award = Column(Integer, nullable=False, default=0)
    xp = Column(Integer, nullable=False, default=0)
    local_date = Column(String(10), nullable=False, index=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class MinarLesson(Base):
    __tablename__ = "minar_lessons"
    __table_args__ = (UniqueConstraint("account_id", "course", "lesson_index", name="uq_minar_lesson"),)

    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey("minar_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    course = Column(String(20), nullable=False)
    lesson_index = Column(Integer, nullable=False)
    completed_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class MinarQuest(Base):
    __tablename__ = "minar_quests"
    __table_args__ = (UniqueConstraint("account_id", "local_date", "quest", name="uq_minar_quest"),)

    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey("minar_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    local_date = Column(String(10), nullable=False)
    quest = Column(String(12), nullable=False)
    claimed_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class MinarPurchase(Base):
    __tablename__ = "minar_purchases"
    __table_args__ = (UniqueConstraint("account_id", "request_id", name="uq_minar_purchase_req"),)

    id = Column(String(36), primary_key=True)          # buyurtma ID (uuid)
    account_id = Column(Integer, ForeignKey("minar_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    request_id = Column(String(64), nullable=False)    # client `requestId` (idempotentlik)
    product_id = Column(String(30), nullable=False)
    name = Column(String(200), nullable=False)
    price = Column(Integer, nullable=False)
    status = Column(String(12), nullable=False)        # hero: delivered | shop: pending -> ready -> collected
    local_date = Column(String(10), nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)


class MinarBattle(Base):
    __tablename__ = "minar_battles"

    id = Column(Integer, primary_key=True)
    code = Column(String(12), nullable=False, unique=True, index=True)
    room_id = Column(String(36), nullable=False, unique=True)
    mode = Column(String(10), nullable=False)          # typing | quiz
    course = Column(String(20), nullable=False)
    host_account_id = Column(Integer, ForeignKey("minar_accounts.id"), nullable=False, index=True)
    guest_account_id = Column(Integer, ForeignKey("minar_accounts.id"), nullable=True)
    status = Column(String(12), nullable=False, default="waiting")   # waiting | ready | playing | finished | abandoned
    match_id = Column(String(36), nullable=True, index=True)
    winner_account_id = Column(Integer, ForeignKey("minar_accounts.id"), nullable=True)
    draw = Column(Boolean, nullable=False, default=False)
    host_score = Column(Integer, nullable=True)
    guest_score = Column(Integer, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)


class MinarGameSession(Base):
    """O'yinlar olami sessiyasi: kontent (savollar, so'zlar, kartalar) seed'dan serverda yasaladi,
    javoblar/kartalar serverda tekshiriladi. Natija shu sessiya id'si bilan bir marta saqlanadi."""
    __tablename__ = "minar_game_sessions"

    id = Column(String(32), primary_key=True)
    account_id = Column(Integer, ForeignKey("minar_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    game = Column(String(12), nullable=False)
    course = Column(String(20), nullable=False)
    difficulty = Column(String(10), nullable=True)
    duration = Column(Integer, nullable=True)            # typing: tanlangan 30/60 s
    seed = Column(Integer, nullable=False)
    state = Column(Text, nullable=False, default="{}")   # quiz/bug: {"answers": [...]}, memory: {"open", "matched", "moves"}
    started_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    finished_at = Column(DateTime, nullable=True)


class MinarNotification(Base):
    """O'quvchi bildirishnomasi (ustoz coini, buyurtma holati, uy vazifasi, yutuq...)."""
    __tablename__ = "minar_notifications"

    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey("minar_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(20), nullable=False)          # coin | order | homework | achievement | tournament | system
    title = Column(String(200), nullable=False)
    body = Column(Text, nullable=True)
    link = Column(String(40), nullable=True)           # Space sahifasi: shop | homework | achievements | ...
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
    read_at = Column(DateTime, nullable=True)


class MinarAchievement(Base):
    """Ochilgan yutuq (nishon). Ro'yxat va shartlar — achievements.py katalogida."""
    __tablename__ = "minar_achievements"
    __table_args__ = (UniqueConstraint("account_id", "code", name="uq_minar_achievement"),)

    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey("minar_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    code = Column(String(40), nullable=False)
    unlocked_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class MinarPlaygroundSolve(Base):
    """Kod maydoni topshirig'ining yechimi (mukofot bir marta; oxirgi to'g'ri kod saqlanadi)."""
    __tablename__ = "minar_playground_solves"
    __table_args__ = (UniqueConstraint("account_id", "task_id", name="uq_minar_playground_solve"),)

    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey("minar_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    task_id = Column(String(20), nullable=False)
    code = Column(Text, nullable=False)                # {"html": ..., "css": ..., "js": ...}
    xp = Column(Integer, nullable=False, default=0)
    solved_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)


class MinarTournamentAward(Base):
    """Haftalik turnir mukofoti (guruhdagi 1–3-o'rin)."""
    __tablename__ = "minar_tournament_awards"
    __table_args__ = (UniqueConstraint("week_start", "account_id", name="uq_minar_tournament_award"),)

    id = Column(Integer, primary_key=True)
    week_start = Column(String(10), nullable=False, index=True)    # YYYY-MM-DD (dushanba, Toshkent)
    account_id = Column(Integer, ForeignKey("minar_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    group_id = Column(Integer, ForeignKey("groups.id", ondelete="SET NULL"), nullable=True)
    group_name = Column(String(200), nullable=True)
    place = Column(Integer, nullable=False)
    points = Column(Integer, nullable=False)
    coins = Column(Integer, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class MinarJobRun(Base):
    """Bir martalik fon ishlari belgisi (masalan "tournament:2026-09-28") — qayta bajarilmasin."""
    __tablename__ = "minar_job_runs"

    key = Column(String(60), primary_key=True)
    done_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class MinarLoginToken(Base):
    """QR-kod orqali kirish uchun bir martalik token (bazada faqat sha256)."""
    __tablename__ = "minar_login_tokens"

    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey("minar_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String(64), nullable=False, unique=True, index=True)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime, nullable=True)


class MinarGroupCourse(Base):
    __tablename__ = 'minar_group_courses'
    group_id = Column(Integer, ForeignKey('groups.id', ondelete='CASCADE'), primary_key=True)
    course = Column(String(20), nullable=False)


class MinarContent(Base):
    """Student-facing content, intentionally separate from confidential teacher guides."""
    __tablename__ = 'minar_content'
    id = Column(Integer, primary_key=True)
    slug = Column(String(80), nullable=False, unique=True)
    lesson_id = Column(Integer, ForeignKey('lessons.id', ondelete='SET NULL'), nullable=True, index=True)
    course = Column(String(20), nullable=False, index=True)
    topic = Column(String(80), nullable=False)
    title = Column(String(200), nullable=False)
    body = Column(Text, nullable=False)
    video_url = Column(String(500), nullable=True)
    resource_url = Column(String(500), nullable=True)
    exercise = Column(Text, nullable=False, default='')
    questions = Column(Text, nullable=False, default='[]')
    position = Column(Integer, nullable=False, default=0)
    published = Column(Boolean, nullable=False, default=False)
    updated_by_id = Column(Integer, ForeignKey('users.id'), nullable=True)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class MinarProgress(Base):
    __tablename__ = 'minar_progress'
    __table_args__ = (UniqueConstraint('account_id', 'content_id', name='uq_minar_progress'),)
    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey('minar_accounts.id', ondelete='CASCADE'), nullable=False, index=True)
    content_id = Column(Integer, ForeignKey('minar_content.id', ondelete='CASCADE'), nullable=False)
    best_score = Column(Integer, nullable=False, default=0)
    last_score = Column(Integer, nullable=False, default=0)
    attempts = Column(Integer, nullable=False, default=0)
    review_level = Column(Integer, nullable=False, default=0)
    completed_at = Column(DateTime, nullable=True)
    next_review_at = Column(DateTime, nullable=True)
    last_attempt_at = Column(DateTime, nullable=True)


class MinarLearningAttempt(Base):
    __tablename__ = 'minar_learning_attempts'
    __table_args__ = (UniqueConstraint('account_id', 'request_id', name='uq_minar_attempt_req'),)
    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey('minar_accounts.id', ondelete='CASCADE'), nullable=False, index=True)
    content_id = Column(Integer, ForeignKey('minar_content.id', ondelete='CASCADE'), nullable=False)
    request_id = Column(String(64), nullable=False)
    score = Column(Integer, nullable=False)
    mistakes = Column(Text, nullable=False, default='[]')
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class MinarDraft(Base):
    __tablename__ = 'minar_drafts'
    __table_args__ = (UniqueConstraint('account_id', 'homework_id', name='uq_minar_draft'),)
    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey('minar_accounts.id', ondelete='CASCADE'), nullable=False, index=True)
    homework_id = Column(Integer, ForeignKey('homeworks.id', ondelete='CASCADE'), nullable=False)
    payload = Column(Text, nullable=False, default='{}')
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class MinarRevision(Base):
    __tablename__ = 'minar_revisions'
    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey('minar_accounts.id', ondelete='CASCADE'), nullable=False, index=True)
    homework_id = Column(Integer, ForeignKey('homeworks.id', ondelete='CASCADE'), nullable=False, index=True)
    payload = Column(Text, nullable=False)
    status = Column(String(20), nullable=False)
    staff_id = Column(Integer, ForeignKey('users.id'), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class MinarAttachment(Base):
    __tablename__ = 'minar_attachments'
    id = Column(String(36), primary_key=True)
    account_id = Column(Integer, ForeignKey('minar_accounts.id', ondelete='CASCADE'), nullable=False, index=True)
    name = Column(String(200), nullable=False)
    mime = Column(String(50), nullable=False)
    size = Column(Integer, nullable=False)
    path = Column(String(200), nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class MinarProject(Base):
    __tablename__ = 'minar_projects'
    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey('minar_accounts.id', ondelete='CASCADE'), nullable=False, index=True)
    title = Column(String(120), nullable=False)
    description = Column(Text, nullable=False)
    url = Column(String(500), nullable=False)
    status = Column(String(20), nullable=False, default='pending')
    feedback = Column(Text, nullable=True)
    share_token = Column(String(64), nullable=True, unique=True)
    reviewed_by_id = Column(Integer, ForeignKey('users.id'), nullable=True)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class MinarHelpThread(Base):
    __tablename__ = 'minar_help_threads'
    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey('minar_accounts.id', ondelete='CASCADE'), nullable=False, index=True)
    group_id = Column(Integer, ForeignKey('groups.id', ondelete='SET NULL'), nullable=True)
    homework_id = Column(Integer, ForeignKey('homeworks.id', ondelete='SET NULL'), nullable=True)
    content_id = Column(Integer, ForeignKey('minar_content.id', ondelete='SET NULL'), nullable=True)
    subject = Column(String(120), nullable=False)
    status = Column(String(20), nullable=False, default='open')
    assigned_to_id = Column(Integer, ForeignKey('users.id'), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class MinarHelpMessage(Base):
    __tablename__ = 'minar_help_messages'
    id = Column(Integer, primary_key=True)
    thread_id = Column(Integer, ForeignKey('minar_help_threads.id', ondelete='CASCADE'), nullable=False, index=True)
    staff_id = Column(Integer, ForeignKey('users.id'), nullable=True)
    body = Column(Text, nullable=False)
    attachments = Column(Text, nullable=False, default='[]')
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class MinarStock(Base):
    __tablename__ = 'minar_stock'
    product_id = Column(String(30), primary_key=True)
    quantity = Column(Integer, nullable=False, default=0)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class MinarTableRoom(Base):
    """Durable, server-authoritative board/card room; state contains private hands."""
    __tablename__ = 'minar_table_rooms'
    id = Column(String(36), primary_key=True)
    code = Column(String(8), nullable=False, unique=True, index=True)
    game = Column(String(12), nullable=False)
    host_id = Column(Integer, ForeignKey('minar_accounts.id', ondelete='CASCADE'), nullable=False)
    status = Column(String(12), nullable=False, default='waiting', index=True)
    state = Column(Text, nullable=False, default='{}')
    version = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=False, index=True)


class MinarTablePlayer(Base):
    __tablename__ = 'minar_table_players'
    __table_args__ = (UniqueConstraint('room_id', 'account_id', name='uq_table_member'),)
    id = Column(Integer, primary_key=True)
    room_id = Column(String(36), ForeignKey('minar_table_rooms.id', ondelete='CASCADE'), nullable=False, index=True)
    account_id = Column(Integer, ForeignKey('minar_accounts.id', ondelete='CASCADE'), nullable=False, index=True)
    ready = Column(Boolean, nullable=False, default=False)
