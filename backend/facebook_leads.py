"""Shared CRM storage for direct Meta Lead Ads and the legacy Make webhook.

Har bir kelgan lid ikki joyga yoziladi:
  1. facebook_leads — xom capture jadvali (dedup/audit uchun).
  2. leads (CRM) — Lidlar bo'limida hunter/sales/call_center ko'radigan asosiy
     jadval, "Facebook" manba (LeadSource) bilan, umumiy havzaga (is_shared=True).
CRM lead faqat raqam bazada YO'Q bo'lsa yaratiladi. Raqam allaqachon bo'lsa
(qaysi bosqichda bo'lishidan qat'i nazar — "Demo"da ham, "Rad etildi"da ham)
yangi lid OCHILMAYDI: takroriy ariza mavjud lidning tarixiga va izohiga
yoziladi, xodimlarga bildirishnoma ketadi. Aks holda bitta odam bir vaqtning
o'zida "Yangi" va "Demo" ustunlarida turib, ikki xodim unga qo'ng'iroq qilardi.
Xodim qo'lda yozgan izohlar hech qachon bosib yozilmaydi.

Telefon raqami: ba'zi Facebook formalar faqat email so'raydi, telefon
umuman kelmasligi mumkin — bunday holda ham lid rad etilmaydi (422 emas),
CRM'da vaqtinchalik "no-phone-<id>" belgisi bilan saqlanadi va izohda
xodimga aniq ko'rsatiladi.
"""
import logging
import os
import re
import secrets
from datetime import datetime, timedelta
from typing import Optional

from dotenv import load_dotenv
from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from . import models, schemas
from .models import UserRole
from .phone_utils import dedup_key

load_dotenv()

FACEBOOK_WEBHOOK_TOKEN = os.getenv("FACEBOOK_WEBHOOK_TOKEN", "")

# Loyihada markazlashgan logging config yo'q — pm2/uvicorn stderr'ga chiqishi uchun
# shu yerda o'zimiz sozlaymiz (root logger'da handler bo'lmasa, basicConfig qo'shadi).
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logger = logging.getLogger("facebook_leads")
logger.setLevel(logging.INFO)

DEDUP_WINDOW = timedelta(minutes=5)


def _require_webhook_token(x_webhook_token: Optional[str]) -> None:
    if (not FACEBOOK_WEBHOOK_TOKEN or not x_webhook_token
            or not secrets.compare_digest(x_webhook_token.encode(), FACEBOOK_WEBHOOK_TOKEN.encode())):
        logger.warning("Rad etildi: noto'g'ri yoki yo'q X-Webhook-Token")
        raise HTTPException(status_code=401, detail="Noto'g'ri webhook token")


def _blank_to_none(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _parse_created_time(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    normalized = value.strip().replace("Z", "+00:00")
    # Facebook/Make ba'zan offset'ni ':' siz yuboradi (masalan +0000) — fromisoformat buni tushunmaydi
    normalized = re.sub(r'([+-]\d{2})(\d{2})$', r'\1:\2', normalized)
    try:
        return datetime.fromisoformat(normalized)
    except ValueError:
        logger.warning("Invalid Facebook created_time")
        return None


def _get_or_create_facebook_source(db: Session) -> models.LeadSource:
    src = db.query(models.LeadSource).filter(models.LeadSource.name == "Facebook").first()
    if not src:
        src = models.LeadSource(name="Facebook", is_campaign=True, is_default=False, is_active=True)
        db.add(src)
        db.flush()
    return src


def _default_stage(db: Session) -> Optional[models.LeadStage]:
    return (
        db.query(models.LeadStage)
        .filter(models.LeadStage.is_archived == False, models.LeadStage.kind == "lead")  # noqa: E712
        .order_by(models.LeadStage.order.asc())
        .first()
    )


def _current_period() -> str:
    return datetime.utcnow().strftime("%Y-%m")


def _bump_referral_stat(db: Session, referrer_id: Optional[int], *, leads_delta: int = 0, paid_delta: int = 0) -> None:
    """Manba egasi (masalan Facebook/Instagram'ni yurituvchi sales) uchun
    joriy oy statistikasini oshiradi — tarix saqlanishi uchun har oy alohida qator."""
    if not referrer_id:
        return
    period = _current_period()
    stat = (
        db.query(models.LeadReferralStat)
        .filter(models.LeadReferralStat.referrer_id == referrer_id, models.LeadReferralStat.period == period)
        .first()
    )
    if not stat:
        stat = models.LeadReferralStat(
            referrer_id=referrer_id, period=period, leads_count=0, paid_count=0,
            created_at=datetime.utcnow(), updated_at=datetime.utcnow(),
        )
        db.add(stat)
        db.flush()
    stat.leads_count += leads_delta
    stat.paid_count += paid_delta
    stat.updated_at = datetime.utcnow()


def _existing_lead_by_phone(db: Session, phone: str) -> Optional[models.Lead]:
    """Shu raqamli CRM lidi bormi — formatlash farqini hisobga olmay izlaydi.

    Ilgari bu yerda `Lead.phone == phone` aynan matn solishtiruvi turgan edi,
    shuning uchun "+998901234567" va "901234567" ikki alohida lid bo'lib
    tushib ketardi (bazada 111 ta shunday dublikat to'plangan edi).
    """
    key = dedup_key(phone)
    if not key:
        return None
    return (
        db.query(models.Lead)
        .filter(models.Lead.phone_key == key)
        .order_by(models.Lead.created_at.desc())
        .first()
    )


def _system_user_id(db: Session) -> Optional[int]:
    u = (
        db.query(models.User.id)
        .filter(models.User.role == UserRole.admin.value)
        .order_by(models.User.id.asc()).first()
    )
    if not u:
        u = db.query(models.User.id).order_by(models.User.id.asc()).first()
    return u[0] if u else None


def _crm_recipient_ids(db: Session):
    rows = (
        db.query(models.User.id)
        .filter(
            models.User.is_active == True,  # noqa: E712
            models.User.role.in_([UserRole.admin.value, UserRole.call_center.value]),
        ).all()
    )
    return [r[0] for r in rows]


def _create_crm_lead(db: Session, *, full_name: Optional[str], phone: str,
                      email: Optional[str], form_name: Optional[str],
                      created_time_raw: Optional[str], phone_missing: bool = False,
                      direct: bool = False, course: Optional[str] = None,
                      check_phone: bool = False) -> models.Lead:
    source = _get_or_create_facebook_source(db)
    # Takroriy ariza ham oddiy lid — u birinchi bosqichga ("Yangi") tushadi.
    # Ilgari bu yerda avtomatik yaratiladigan "Qayta ariza" bosqichi bor edi:
    # uni hech kim so'ramagan, voronkada bunday bosqich yo'q edi va lidlar
    # o'sha ko'rinmas ustunda yig'ilib qolardi. Takrorlik faktining o'zi
    # pastdagi izohda yoziladi — buning uchun alohida bosqich kerak emas.
    stage = _default_stage(db)
    owner_id = _system_user_id(db)

    via = "Meta webhook" if direct else "Make.com webhook"
    notes_lines = [f"Facebook Lead Ads orqali ({via}) avtomatik yaratildi."]
    if course:
        notes_lines.append(f"Yo'nalish: {course}")
    if check_phone:
        notes_lines.append("DIQQAT: Telefon raqami to'liq emas. Bog'lanishdan oldin tekshiring.")
    if phone_missing:
        notes_lines.append(
            "DIQQAT: Facebook'dan telefon raqami kelmagan (forma faqat email so'ragan bo'lishi mumkin) — "
            "mijoz bilan email orqali bog'laning yoki telefonni qo'lda toping va shu yerga kiriting."
        )
    if email:
        notes_lines.append(f"Email: {email}")
    if form_name:
        notes_lines.append(f"Forma: {form_name}")
    if created_time_raw:
        notes_lines.append(f"Facebook'da yaratilgan vaqt: {created_time_raw}")

    display_name = full_name or ("Facebook lid (telefon yo'q)" if phone_missing else f"Facebook lid ({phone})")
    lead = models.Lead(
        full_name=display_name,
        phone=phone,
        phone_key=None if check_phone else dedup_key(phone),
        course_interest=course,
        status=stage.slug if stage else models.LeadStatus.new.value,
        stage_id=stage.id if stage else None,
        source_id=source.id,
        notes="\n".join(notes_lines),
        is_shared=True,
        created_by_id=owner_id,
        referred_by_id=source.referrer_id,
        created_at=datetime.utcnow(),
    )
    db.add(lead)
    db.flush()
    _bump_referral_stat(db, source.referrer_id, leads_delta=1)

    db.add(models.LeadActivity(
        lead_id=lead.id,
        action="created",
        description="Facebook Lead Ads webhook orqali avtomatik yaratildi",
        author_id=None,
        created_at=datetime.utcnow(),
    ))
    recipients = _crm_recipient_ids(db)
    if recipients:
        now = datetime.utcnow()
        contact = f"email: {email}" if phone_missing and email else lead.phone
        for uid in set(recipients):
            db.add(models.Notification(
                user_id=uid, notification_type="new_lead",
                title="Facebook'dan yangi lid",
                body=f"{lead.full_name} · {contact}",
                link=f"/leads?lead={lead.id}",
                is_read=False, created_at=now,
            ))
    return lead


def _register_repeat_application(db: Session, lead: models.Lead, *, full_name: Optional[str],
                                 phone: str, email: Optional[str], form_name: Optional[str],
                                 created_time_raw: Optional[str], course: Optional[str] = None) -> None:
    """Raqam bazada allaqachon bor — YANGI lid ochilmaydi.

    Bir raqam CRM'da faqat bitta qator bo'lishi kerak: aks holda o'sha odam
    "Demo"da ham, "Yangi"da ham turib, ikki xodim bir mijozga qo'ng'iroq
    qiladi. Shuning uchun takroriy ariza mavjud lidning tarixiga (timeline)
    va izohiga yoziladi, xodimlarga bildirishnoma ketadi — lid esa o'z
    bosqichida qoladi, "Yangi"ga qaytmaydi.
    """
    now = datetime.utcnow()
    bits = [f"Facebook'dan takroriy ariza ({now.strftime('%Y-%m-%d %H:%M')} UTC) — yangi lid ochilmadi."]
    if course:
        bits.append(f"Yo'nalish: {course}")
    if full_name and full_name != lead.full_name:
        bits.append(f"Formada ko'rsatilgan ism: {full_name}")
    if email:
        bits.append(f"Email: {email}")
    if form_name:
        bits.append(f"Forma: {form_name}")
    if created_time_raw:
        bits.append(f"Facebook'da yaratilgan vaqt: {created_time_raw}")
    note_block = "\n".join(bits)
    lead.notes = f"{lead.notes}\n\n{note_block}" if lead.notes else note_block

    db.add(models.LeadActivity(
        lead_id=lead.id,
        action="duplicate",
        description=note_block,
        author_id=None,
        created_at=now,
    ))
    recipients = _crm_recipient_ids(db)
    for uid in set(recipients):
        db.add(models.Notification(
            user_id=uid, notification_type="new_lead",
            title="Takroriy ariza (raqam bazada bor)",
            body=f"{lead.full_name} · {phone} — lid #{lead.id}, bosqich: {lead.status}",
            link=f"/leads?lead={lead.id}",
            is_read=False, created_at=now,
        ))


def save_application(db: Session, fb_lead: models.FacebookLead, created_time_raw: Optional[str],
                     *, direct: bool = False, course: Optional[str] = None) -> bool:
    """Save a capture and its CRM changes in the caller's transaction."""
    db.add(fb_lead)
    db.flush()
    phone_missing = fb_lead.phone is None
    crm_phone = fb_lead.phone or f"no-phone-{fb_lead.id}"
    # Do not merge an incomplete +998 phone with an unrelated local number.
    digits = re.sub(r"\D", "", crm_phone)
    check_phone = direct and not phone_missing and (
        len(digits) < 9 or (crm_phone.startswith("+998") and len(digits) != 12)
    )
    existing_lead = None if phone_missing or check_phone else _existing_lead_by_phone(db, crm_phone)
    if existing_lead is not None:
        # Bir raqam — bitta lid. Takroriy ariza mavjud lidga yoziladi.
        _register_repeat_application(
            db, existing_lead,
            full_name=fb_lead.full_name,
            phone=crm_phone,
            email=fb_lead.email,
            form_name=fb_lead.form_name,
            created_time_raw=created_time_raw,
            course=course,
        )
        fb_lead.lead_id = existing_lead.id
    else:
        crm_lead = _create_crm_lead(
            db,
            full_name=fb_lead.full_name,
            phone=crm_phone,
            email=fb_lead.email,
            form_name=fb_lead.form_name,
            created_time_raw=created_time_raw,
            course=course,
            phone_missing=phone_missing,
            direct=direct,
            check_phone=check_phone,
        )
        fb_lead.lead_id = crm_lead.id
    return existing_lead is not None


def receive_facebook_lead(payload: schemas.FacebookLeadIn, db: Session):
    raw_phone = _blank_to_none(payload.phone)

    # Telefon bo'lmagan (faqat email so'ragan forma) lidlarni dedup qila olmaymiz —
    # bunday holatda har doim yangi yozuv sifatida saqlaymiz (hech narsa yo'qolmasin).
    existing = None
    if raw_phone is not None:
        cutoff = datetime.utcnow() - DEDUP_WINDOW
        key = dedup_key(raw_phone)
        recent = (
            db.query(models.FacebookLead)
            .filter(models.FacebookLead.received_at >= cutoff)
            .order_by(models.FacebookLead.received_at.desc())
            .all()
        )
        # Oyna kichik (5 daqiqa) — qatorlar sanoqli, formatlash farqini
        # hisobga olib Python tomonida solishtiramiz.
        existing = next((f for f in recent if key and dedup_key(f.phone) == key), None)
    if existing:
        # Merge: yangi qiymat bo'sh bo'lmasa yangilaymiz, bo'sh bo'lsa eski (mavjud)
        # ma'lumotni saqlab qolamiz. CRM'dagi Lead'ga tegilmaydi — xodim allaqachon
        # ustida ishlagan bo'lishi mumkin, qo'lda kiritilgan narsani bosib yozmaymiz.
        new_full_name = _blank_to_none(payload.full_name)
        new_email = _blank_to_none(payload.email)
        new_form_name = _blank_to_none(payload.form_name)
        new_created_time = _parse_created_time(payload.created_time)
        if new_full_name is not None:
            existing.full_name = new_full_name
        if new_email is not None:
            existing.email = new_email
        if new_form_name is not None:
            existing.form_name = new_form_name
        if new_created_time is not None:
            existing.created_time = new_created_time
        try:
            db.commit()
        except SQLAlchemyError:
            db.rollback()
            logger.error("Dublikatni birlashtirishda xatolik")
            raise HTTPException(status_code=400, detail="Lidni saqlab bo'lmadi")
        return {"status": "ok", "lead_id": existing.id, "duplicate": True}

    fb_lead = models.FacebookLead(
        full_name=_blank_to_none(payload.full_name),
        phone=raw_phone,
        email=_blank_to_none(payload.email),
        form_name=_blank_to_none(payload.form_name),
        source="facebook",
        created_time=_parse_created_time(payload.created_time),
        received_at=datetime.utcnow(),
    )
    try:
        duplicate_phone = save_application(db, fb_lead, payload.created_time)
        db.commit()
        db.refresh(fb_lead)
    except SQLAlchemyError:
        db.rollback()
        logger.error("Bazaga yozishda xatolik")
        raise HTTPException(status_code=400, detail="Lidni saqlab bo'lmadi")

    return {"status": "ok", "lead_id": fb_lead.id, "duplicate_phone": duplicate_phone}
