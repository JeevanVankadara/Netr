"""Check file initialization, connection settings and transaction boundaries."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError

from part2.database import initialize_database, session_scope
from part2.models import Base, Keyword, SearchJob


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        # Special characters exercise URL-safe filesystem handling.
        self.path = Path(self.temp.name) / "nested folder" / "quick #shelf.db"
        self.engine = initialize_database(self.path)

    def tearDown(self):
        self.engine.dispose()
        self.temp.cleanup()

    def test_creates_directory_file_and_all_tables(self):
        self.assertTrue(self.path.is_file())
        self.assertEqual(
            set(inspect(self.engine).get_table_names()), set(Base.metadata.tables),
        )

    def test_initializing_again_preserves_data(self):
        with session_scope(self.engine) as session:
            session.add(Keyword(keyword="protein bar", monthly_searches=92000))
        self.engine.dispose()
        self.engine = initialize_database(self.path)
        with session_scope(self.engine) as session:
            self.assertEqual(session.get(Keyword, "protein bar").monthly_searches, 92000)

    def test_foreign_keys_on_each_new_connection(self):
        with self.engine.connect() as first, self.engine.connect() as second:
            for connection in (first, second):
                self.assertEqual(connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one(), 1)
        with self.assertRaises(IntegrityError), session_scope(self.engine) as session:
            session.add(SearchJob(
                run_id=999, store_id="missing", keyword="missing",
                search_date="2026-11-01", monthly_searches=1,
            ))

    def test_exception_rolls_back_flushed_rows(self):
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            with session_scope(self.engine) as session:
                session.add(Keyword(keyword="protein bar", monthly_searches=92000))
                session.flush()
                raise RuntimeError("interrupted")
        with session_scope(self.engine) as session:
            self.assertIsNone(session.get(Keyword, "protein bar"))

    def test_constraint_failure_rolls_back_whole_transaction(self):
        with self.assertRaises(IntegrityError), session_scope(self.engine) as session:
            session.add(Keyword(keyword="protein bar", monthly_searches=92000))
            session.flush()
            session.add(Keyword(keyword="oats", monthly_searches=-1))
        with session_scope(self.engine) as session:
            self.assertEqual(session.scalars(select(Keyword)).all(), [])


if __name__ == "__main__":
    unittest.main()
