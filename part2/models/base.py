"""Shared metadata and ISO 8601 UTC timestamp defaults.

Import Base from part2.models so all seven tables are registered. Connection
setup must enable SQLite's PRAGMA foreign_keys=ON on every connection.
"""

from datetime import datetime, timezone

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase


def utc_now() -> str:
    """Return a timezone-aware timestamp stored as SQLite TEXT."""
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention={
        "ix": "ix_%(table_name)s_%(column_0_name)s",
        "uq": "uq_%(table_name)s_%(column_0_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    })
