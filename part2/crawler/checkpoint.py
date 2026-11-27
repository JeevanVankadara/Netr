"""Persist runs, tasks, attempts and resume state in SQLite.

One worker owns a run. Never run two crawler processes against the same run.
Accepted pages and their observations/checkpoint always commit together.
"""

from datetime import date, timedelta
import json

from sqlalchemy import func, select, update

from part2.database import session_scope
from part2.models import (
    CrawlRun, Keyword, QualityIssue, SearchJob, SearchPage, SearchResult, Store,
)
from part2.models.base import utc_now


class Checkpoint:
    def __init__(self, engine):
        self.engine = engine

    def create_run(self, base_url, start_date, end_date, stores, keywords, settings):
        start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
        if start > end:
            raise ValueError("start_date must be on or before end_date")
        with session_scope(self.engine) as session:
            for row in stores:
                session.merge(Store(
                    store_id=row["store_id"], name=row["name"], city=row["city"],
                    latitude=row["lat"], longitude=row["lng"],
                ))
            for row in keywords:
                session.merge(Keyword(**row))
            run = CrawlRun(base_url=base_url, start_date=start_date, end_date=end_date,
                           config_json=json.dumps(settings))
            session.add(run)
            session.flush()
            for offset in range((end - start).days + 1):
                for store in stores:
                    for keyword in keywords:
                        session.add(SearchJob(
                            run_id=run.run_id, store_id=store["store_id"],
                            keyword=keyword["keyword"], monthly_searches=keyword["monthly_searches"],
                            search_date=(start + timedelta(days=offset)).isoformat(),
                        ))
            session.flush()
            return run.run_id

    def get_run(self, run_id):
        with self.engine.connect() as conn:
            row = conn.execute(select(CrawlRun.__table__).where(CrawlRun.run_id == run_id)).mappings().first()
            if row is None:
                raise ValueError(f"Run {run_id} does not exist")
            return dict(row)

    def latest_unfinished(self, base_url, start_date, end_date):
        with self.engine.connect() as conn:
            return conn.execute(select(CrawlRun.run_id).where(
                CrawlRun.base_url == base_url, CrawlRun.start_date == start_date,
                CrawlRun.end_date == end_date, CrawlRun.status != "completed",
            ).order_by(CrawlRun.run_id.desc()).limit(1)).scalar_one_or_none()

    def resume(self, run_id):
        with session_scope(self.engine) as session:
            run = session.get(CrawlRun, run_id)
            if run is None:
                raise ValueError(f"Run {run_id} does not exist")
            run.status, run.last_resumed_at, run.finished_at = "running", utc_now(), None
            session.execute(update(SearchJob).where(
                SearchJob.run_id == run_id, SearchJob.status != "completed",
            ).values(status="pending"))

    def pending_jobs(self, run_id):
        with self.engine.connect() as conn:
            return [dict(row) for row in conn.execute(select(SearchJob.__table__).where(
                SearchJob.run_id == run_id, SearchJob.status != "completed",
            ).order_by(SearchJob.search_date, SearchJob.store_id, SearchJob.keyword)).mappings()]

    def start_job(self, job_id):
        with session_scope(self.engine) as session:
            job = session.get(SearchJob, job_id)
            job.status = "running"
            job.started_at = job.started_at or utc_now()

    def next_page(self, job_id):
        with self.engine.connect() as conn:
            pages = conn.execute(select(SearchPage.page_number).where(
                SearchPage.job_id == job_id, SearchPage.validation_status == "accepted",
            )).scalars().all()
        return next((page for page in range(1, 4) if page not in pages), None)

    def record_attempt(self, job_id, page_number, attempt):
        with session_scope(self.engine) as session:
            job = session.get(SearchJob, job_id)
            number = session.scalar(select(func.max(SearchPage.attempt_number)).where(
                SearchPage.job_id == job_id, SearchPage.page_number == page_number,
            )) or 0
            accepted = attempt.error_code is None
            data = attempt.data if isinstance(attempt.data, dict) else {}
            # Invalid metadata stays in raw response, not constrained columns.
            page = SearchPage(
                job_id=job_id, page_number=page_number, attempt_number=number + 1,
                http_status=attempt.http_status, response_body=attempt.response_body,
                requested_at=attempt.requested_at, received_at=attempt.received_at,
                duration_ms=attempt.duration_ms, retry_after_seconds=attempt.retry_after_seconds,
                validation_status="accepted" if accepted else "rejected",
                returned_store_id=data.get("store_id") if isinstance(data.get("store_id"), str) else None,
                reported_total=data["total"] if accepted else None,
                has_next=int(data["has_next"]) if accepted else None,
                result_count=len(data["results"]) if accepted else None,
                error_code=attempt.error_code, error_message=attempt.error_message,
            )
            session.add(page)
            session.flush()
            job.attempt_count += 1
            job.updated_at = utc_now()
            if not accepted:
                job.last_error = attempt.error_message
                session.add(QualityIssue(
                    job_id=job_id, page_attempt_id=page.page_attempt_id,
                    issue_code=attempt.error_code, severity="error",
                    message=attempt.error_message,
                ))
                return
            session.add_all([SearchResult(
                job_id=job_id, page_attempt_id=page.page_attempt_id,
                **{key: row[key] for key in (
                    "position", "product_id", "title", "brand", "price", "mrp", "in_stock", "sponsored",
                )},
            ) for row in data["results"]])
            job.expected_total, job.last_error = data["total"], None
            # Resolve previous rejected attempts for this page only.
            rejected_ids = select(SearchPage.page_attempt_id).where(
                SearchPage.job_id == job_id, SearchPage.page_number == page_number,
                SearchPage.validation_status == "rejected",
            )
            session.execute(update(QualityIssue).where(
                QualityIssue.job_id == job_id, QualityIssue.page_attempt_id.in_(rejected_ids),
                QualityIssue.resolved_at.is_(None),
            ).values(resolved_at=utc_now()))
            session.flush()
            if not data["has_next"]:
                positions = session.scalars(select(SearchResult.position).where(
                    SearchResult.job_id == job_id,
                ).order_by(SearchResult.position)).all()
                if positions != list(range(1, data["total"] + 1)):
                    # Roll back this page and checkpoint if our own invariant fails.
                    raise RuntimeError("Whole-search count/position invariant failed")
                job.status, job.completed_at = "completed", utc_now()

    def mark_incomplete(self, job_id, message):
        with session_scope(self.engine) as session:
            job = session.get(SearchJob, job_id)
            job.status, job.last_error = "incomplete", message

    def finish_run(self, run_id):
        with session_scope(self.engine) as session:
            counts = dict(session.execute(select(SearchJob.status, func.count()).where(
                SearchJob.run_id == run_id,
            ).group_by(SearchJob.status)).all())
            run = session.get(CrawlRun, run_id)
            run.status = "completed" if set(counts) == {"completed"} else "partial"
            run.finished_at = utc_now()
            return {"run_id": run_id, "status": run.status, "jobs": counts}
