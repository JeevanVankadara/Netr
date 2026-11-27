"""Paths shared by the Part 2 pipeline."""

from pathlib import Path


PART2_DIR = Path(__file__).resolve().parent
DATABASE_PATH = PART2_DIR / "data" / "quickshelf.db"
API_BASE_URL = "http://127.0.0.1:8765"
START_DATE = "2026-11-01"
END_DATE = "2026-11-14"
REQUEST_TIMEOUT = 12.0
REQUEST_INTERVAL = 0.15
MAX_ATTEMPTS = 4
