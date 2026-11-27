"""Paths shared by the Part 2 pipeline."""

from pathlib import Path


PART2_DIR = Path(__file__).resolve().parent
DATABASE_PATH = PART2_DIR / "data" / "quickshelf.db"
