"""A resumable store x keyword x date measurement within a run."""

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, utc_now


class SearchJob(Base):
    __tablename__ = "search_jobs"
    __table_args__ = (
        UniqueConstraint("run_id", "store_id", "keyword", "search_date"),
        CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'incomplete', 'failed')",
            name="valid_status",
        ),
        CheckConstraint("monthly_searches >= 0", name="nonnegative_volume"),
        CheckConstraint("expected_total >= 0", name="nonnegative_total"),
        CheckConstraint("attempt_count >= 0", name="nonnegative_attempt_count"),
        Index("ix_search_jobs_run_status", "run_id", "status"),
        Index("ix_search_jobs_date_store_keyword", "search_date", "store_id", "keyword"),
    )

    job_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("crawl_runs.run_id"))
    store_id: Mapped[str] = mapped_column(ForeignKey("stores.store_id"))
    keyword: Mapped[str] = mapped_column(ForeignKey("keywords.keyword"))
    search_date: Mapped[str] = mapped_column(Text)
    monthly_searches: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text, default="pending")
    expected_total: Mapped[int | None] = mapped_column(Integer)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(Text, default=utc_now)
    started_at: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[str] = mapped_column(Text, default=utc_now, onupdate=utc_now)
    completed_at: Mapped[str | None] = mapped_column(Text)
