"""Tracked search phrases and their monthly search volumes."""

from sqlalchemy import CheckConstraint, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, utc_now


class Keyword(Base):
    __tablename__ = "keywords"
    __table_args__ = (
        CheckConstraint("monthly_searches >= 0", name="nonnegative_volume"),
    )

    keyword: Mapped[str] = mapped_column(Text, primary_key=True)
    monthly_searches: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[str] = mapped_column(Text, default=utc_now, onupdate=utc_now)
