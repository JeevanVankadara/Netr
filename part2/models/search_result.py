"""Product appearances; position belongs to the complete search, not the page."""

from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class SearchResult(Base):
    __tablename__ = "search_results"
    __table_args__ = (
        UniqueConstraint("job_id", "position"),
        ForeignKeyConstraint(
            ["page_attempt_id", "job_id"],
            ["search_pages.page_attempt_id", "search_pages.job_id"],
        ),
        CheckConstraint("position BETWEEN 1 AND 24", name="position_range"),
        CheckConstraint("price >= 0", name="nonnegative_price"),
        CheckConstraint("mrp >= 0", name="nonnegative_mrp"),
        CheckConstraint("in_stock IN (0, 1)", name="boolean_in_stock"),
        CheckConstraint("sponsored IN (0, 1)", name="boolean_sponsored"),
    )

    result_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("search_jobs.job_id"))
    page_attempt_id: Mapped[int] = mapped_column(Integer, index=True)
    position: Mapped[int] = mapped_column(Integer)
    product_id: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    brand: Mapped[str] = mapped_column(Text, index=True)
    price: Mapped[int] = mapped_column(Integer)
    mrp: Mapped[int] = mapped_column(Integer)
    in_stock: Mapped[int] = mapped_column(Integer)
    sponsored: Mapped[int] = mapped_column(Integer)
