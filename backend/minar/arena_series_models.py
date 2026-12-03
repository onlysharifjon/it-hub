"""Persistent clocks, prompts and seats for multi-round Arena contests."""
from datetime import datetime
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from ..database import Base


class ArenaContest(Base):
    __tablename__ = 'minar_arena_contests'
    id = Column(String(32), primary_key=True)
    code = Column(String(8), nullable=False, unique=True, index=True)
    kind = Column(String(8), nullable=False)
    host_id = Column(Integer, ForeignKey('minar_accounts.id', ondelete='CASCADE'), nullable=False)
    status = Column(String(12), nullable=False)
    state = Column(Text, nullable=False)
    version = Column(Integer, nullable=False, default=1)
    expires_at = Column(DateTime, nullable=False, index=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class ArenaContestSeat(Base):
    __tablename__ = 'minar_arena_contest_seats'
    __table_args__ = (UniqueConstraint('contest_id', 'seat', name='uq_arena_contest_seat'),)
    contest_id = Column(String(32), ForeignKey('minar_arena_contests.id', ondelete='CASCADE'), primary_key=True)
    account_id = Column(Integer, ForeignKey('minar_accounts.id', ondelete='CASCADE'), primary_key=True, index=True)
    seat = Column(Integer, nullable=False)
