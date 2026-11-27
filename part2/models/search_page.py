"""Every HTTP attempt, including failures and rejected successful responses."""

from sqlalchemy import CheckConstraint, Float, ForeignKey, Index, Integer, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, utc_now


class SearchPage(Base):
    __tablename__ = "search_pages"
    __table_args__ = (
        UniqueConstraint("job_id", "page_number", "attempt_number"),
        # This key also lets child rows enforce that page and job agree.
        UniqueConstraint("page_attempt_id", "job_id"),
        Index(
            "uq_search_pages_accepted_page", "job_id", "page_number",
            unique=True, sqlite_where=text("validation_status = 'accepted'"),
        ),
        CheckConstraint("page_number BETWEEN 1 AND 3", name="page_range"),
        CheckConstraint("attempt_number >= 1", name="positive_attempt_number"),
        CheckConstraint("http_status BETWEEN 100 AND 599", name="http_status_range"),
        CheckConstraint("reported_total >= 0", name="nonnegative_total"),
        CheckConstraint("has_next IN (0, 1)", name="boolean_has_next"),
        CheckConstraint("result_count >= 0", name="nonnegative_result_count"),
        CheckConstraint("duration_ms >= 0", name="nonnegative_duration"),
        CheckConstraint("retry_after_seconds >= 0", name="nonnegative_retry_after"),
        CheckConstraint(
            "validation_status IN ('accepted', 'rejected')", name="valid_validation_status",
        ),
        CheckConstraint(
            "validation_status != 'accepted' OR "
            "(http_status = 200 AND http_status IS NOT NULL "
            "AND returned_store_id IS NOT NULL AND reported_total IS NOT NULL "
            "AND has_next IS NOT NULL AND result_count IS NOT NULL "
            "AND response_body IS NOT NULL AND received_at IS NOT NULL "
            "AND error_code IS NULL AND error_message IS NULL)",
            name="accepted_response_fields",
        ),
    )

    page_attempt_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("search_jobs.job_id"))
    page_number: Mapped[int] = mapped_column(Integer)
    attempt_number: Mapped[int] = mapped_column(Integer)
    http_status: Mapped[int | None] = mapped_column(Integer)
    returned_store_id: Mapped[str | None] = mapped_column(Text)
    reported_total: Mapped[int | None] = mapped_column(Integer)
    has_next: Mapped[int | None] = mapped_column(Integer)
    result_count: Mapped[int | None] = mapped_column(Integer)
    validation_status: Mapped[str] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    response_body: Mapped[str | None] = mapped_column(Text)
    retry_after_seconds: Mapped[float | None] = mapped_column(Float)
    requested_at: Mapped[str] = mapped_column(Text, default=utc_now)
    received_at: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[int] = mapped_column(Integer)
