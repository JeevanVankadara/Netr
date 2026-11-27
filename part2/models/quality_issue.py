"""Validation findings retained even after a successful retry resolves them."""

from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, utc_now


class QualityIssue(Base):
    __tablename__ = "quality_issues"
    __table_args__ = (
        ForeignKeyConstraint(
            ["page_attempt_id", "job_id"],
            ["search_pages.page_attempt_id", "search_pages.job_id"],
        ),
        CheckConstraint("severity IN ('warning', 'error')", name="valid_severity"),
        Index("ix_quality_issues_job_resolved", "job_id", "resolved_at"),
    )

    issue_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("search_jobs.job_id"))
    page_attempt_id: Mapped[int | None] = mapped_column(Integer, index=True)
    issue_code: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(Text)
    message: Mapped[str] = mapped_column(Text)
    details_json: Mapped[str | None] = mapped_column(Text)
    detected_at: Mapped[str] = mapped_column(Text, default=utc_now)
    resolved_at: Mapped[str | None] = mapped_column(Text)
