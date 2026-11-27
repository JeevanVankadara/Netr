"""Import all models to register the complete schema in Base.metadata.

After creating an engine and enabling SQLite foreign keys, call
Base.metadata.create_all(engine) to initialize the database.
"""

from .base import Base
from .crawl_run import CrawlRun
from .keyword import Keyword
from .quality_issue import QualityIssue
from .search_job import SearchJob
from .search_page import SearchPage
from .search_result import SearchResult
from .store import Store

__all__ = [
    "Base", "Store", "Keyword", "CrawlRun", "SearchJob", "SearchPage",
    "SearchResult", "QualityIssue",
]
