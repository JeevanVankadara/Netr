"""Pipeline entry point. Currently initializes the database only."""

from part2.config import DATABASE_PATH
from part2.database import initialize_database


def main() -> None:
    engine = initialize_database()
    try:
        print(f"Database initialized: {DATABASE_PATH}")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
