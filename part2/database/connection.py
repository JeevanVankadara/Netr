"""Create the SQLite schema and provide atomic database sessions.

Initialization creates missing tables; it does not migrate existing tables.
The models are the single source of schema definitions.
"""

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import Engine, URL, create_engine, event
from sqlalchemy.orm import Session

from part2.config import DATABASE_PATH
from part2.models import Base


def initialize_database(database_path: str | Path = DATABASE_PATH) -> Engine:
    """Create the directory and missing tables without deleting existing data.

    The caller owns the returned engine and should dispose it on shutdown.
    URL.create safely handles Windows paths and special characters in filenames.
    """
    path = Path(database_path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        URL.create("sqlite", database=str(path)),
        connect_args={"timeout": 30},
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_connection, _connection_record):
        # SQLite disables foreign keys by default. Enable them for every new
        # connection, before SQLAlchemy starts a transaction.
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
            if cursor.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
                raise RuntimeError("SQLite foreign-key enforcement could not be enabled")
        finally:
            cursor.close()

    try:
        Base.metadata.create_all(engine)
    except Exception:
        engine.dispose()
        raise
    return engine


@contextmanager
def session_scope(engine: Engine) -> Iterator[Session]:
    """Commit all changes together, or roll them back if any operation fails."""
    with Session(engine) as session:
        with session.begin():
            yield session
