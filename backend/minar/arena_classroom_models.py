"""Durable teacher-managed Arena rooms shared by the CRM and Space services."""

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text

from .. import tz
from ..database import Base


class ClassroomDuel(Base):
    __tablename__ = "minar_arena_classrooms"
    code = Column(String(8), primary_key=True)
    group_id = Column(Integer, ForeignKey("groups.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    content_id = Column(Integer, ForeignKey("minar_content.id", ondelete="SET NULL"))
    title = Column(String(120), nullable=False)
    topic = Column(String(250), nullable=False)
    created_at = Column(DateTime, nullable=False, default=tz.utcnow)
    closed_at = Column(DateTime)
    questions = Column(Text, nullable=False)
    seats = Column(Text, nullable=False, default="{}")
