"""Audit a consistent SQLite snapshot without changing crawl data or statuses."""

from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from datetime import date, timedelta
import json
from pathlib import Path
import sqlite3

from part2.config import DATABASE_PATH
from part2.crawler.crawler import validate_page
from part2.models.base import utc_now


RESULT_FIELDS = (
    "position", "product_id", "title", "brand", "price", "mrp", "in_stock", "sponsored",
)


def _duplicates(rows, keys):
    return [dict(key=list(key), count=count)
            for key, count in Counter(tuple(row[k] for k in keys) for row in rows).items()
            if count > 1]


def _summary(jobs):
    counts = Counter(j["status"] for j in jobs)
    trusted = [j for j in jobs if j["trusted"]]
    return {
        "expected_searches": len(jobs),
        "completed_searches": counts["completed"],
        "trusted_searches": len(trusted),
        "missing_or_untrusted_searches": len(jobs) - len(trusted),
        "coverage_percent": round(100 * len(trusted) / len(jobs), 2) if jobs else None,
        "valid_empty_searches": sum(j["expected_total"] == 0 for j in trusted),
        "excluded_completed_searches": sum(j["status"] == "completed" and not j["trusted"] for j in jobs),
        "status_counts": dict(counts),
    }


def build_coverage_report(database_path=DATABASE_PATH, run_id=None, start_date=None,
                          end_date=None, city=None, store_id=None, keyword=None):
    """Return JSON-compatible coverage, evidence checks, gaps and issue history.

    Creates an in-memory snapshot using SQLite's backup API and audits only the
    selected run. No schema initialization, network requests or status updates.
    A snapshot avoids reporting contradictory counts while a crawl is active.
    """
    with database_snapshot(database_path) as (snapshot, path):
        return build_snapshot_coverage_report(snapshot, path, run_id, start_date, end_date, city, store_id, keyword)


@contextmanager
def database_snapshot(database_path=DATABASE_PATH):
    """Yield an isolated read-only reporting snapshot and its original path."""
    path = Path(database_path).expanduser().resolve()
    if not path.is_file():
        raise ValueError(f"Database does not exist: {path}")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=10)) as source:
        with closing(sqlite3.connect(":memory:")) as snapshot:
            source.backup(snapshot)
            snapshot.row_factory = sqlite3.Row
            yield snapshot, path


def build_snapshot_coverage_report(conn, path, run_id=None, start_date=None, end_date=None,
                                   city=None, store_id=None, keyword=None):
    def rows(sql, params=()):
        return [dict(row) for row in conn.execute(sql, params)]

    if run_id is None:
        run_id = conn.execute("SELECT max(run_id) FROM crawl_runs").fetchone()[0]
    runs = rows("SELECT * FROM crawl_runs WHERE run_id=?", (run_id,))
    if not runs:
        raise ValueError("No matching crawl run found")
    run = runs[0]
    start = date.fromisoformat(start_date or run["start_date"])
    end = date.fromisoformat(end_date or run["end_date"])
    if not date.fromisoformat(run["start_date"]) <= start <= end <= date.fromisoformat(run["end_date"]):
        raise ValueError("Report dates must be ordered and within the selected run")

    all_jobs = rows("SELECT j.*, s.name store_name, s.city FROM search_jobs j "
                    "LEFT JOIN stores s USING(store_id) WHERE j.run_id=?", (run_id,))
    jobs = [j for j in all_jobs if start.isoformat() <= j["search_date"] <= end.isoformat()
            and (city is None or j["city"] == city)
            and (store_id is None or j["store_id"] == store_id)
            and (keyword is None or j["keyword"] == keyword)]
    ids = {j["job_id"] for j in jobs}
    pages = [p for p in rows("SELECT p.* FROM search_pages p JOIN search_jobs j USING(job_id) "
                            "WHERE j.run_id=?", (run_id,)) if p["job_id"] in ids]
    results = [r for r in rows("SELECT r.* FROM search_results r JOIN search_jobs j USING(job_id) "
                              "WHERE j.run_id=?", (run_id,)) if r["job_id"] in ids]
    issues = [q for q in rows("SELECT q.* FROM quality_issues q JOIN search_jobs j USING(job_id) "
                             "WHERE j.run_id=? ORDER BY q.issue_id", (run_id,)) if q["job_id"] in ids]
    by_job, by_page, issues_by_job, results_by_job = (defaultdict(list) for _ in range(4))
    for page in pages:
        by_job[page["job_id"]].append(page)
    for result in results:
        by_page[result["page_attempt_id"]].append(result)
        results_by_job[result["job_id"]].append(result)
    for issue in issues:
        issues_by_job[issue["job_id"]].append(issue)

    anomalies = []
    counters = Counter()
    gaps = []
    for job in jobs:
        job_errors = []
        attempts = sorted(by_job[job["job_id"]], key=lambda p: p["page_attempt_id"])
        accepted = sorted((p for p in attempts if p["validation_status"] == "accepted"),
                          key=lambda p: p["page_number"])
        if job["attempt_count"] != len(attempts):
            job_errors.append("Attempt counter differs from saved request count")
        if [p["page_number"] for p in accepted] != list(range(1, len(accepted) + 1)):
            job_errors.append("Accepted pages are duplicated or nonconsecutive")
        if accepted and job["expected_total"] is None:
            job_errors.append("Accepted pages exist without a checkpoint total")
        for page in attempts:
            saved = sorted(by_page[page["page_attempt_id"]], key=lambda r: r["position"])
            if page["validation_status"] != "accepted":
                if saved:
                    job_errors.append(f"Rejected attempt {page['page_attempt_id']} has observations")
                continue
            counters["accepted_pages_checked"] += 1
            try:
                data = json.loads(page["response_body"])
                if not isinstance(data, dict):
                    raise ValueError("Raw response is not an object")
                validate_page(data, job, page["page_number"], job["expected_total"])
                if ([{k: r[k] for k in RESULT_FIELDS} for r in saved]
                        != [{k: r[k] for k in RESULT_FIELDS} for r in data["results"]]):
                    raise ValueError("Stored observations differ from raw response")
                if (page["reported_total"] != data["total"] or page["has_next"] != data["has_next"]
                        or page["result_count"] != len(saved)
                        or page["returned_store_id"] != data["store_id"]):
                    raise ValueError("Saved page metadata differs from raw response")
                counters["pages_matching_raw_response"] += 1
            except (ValueError, TypeError, KeyError) as exc:
                job_errors.append(f"Page {page['page_number']}: {exc}")
        if job["status"] == "completed":
            counters["completed_jobs_checked"] += 1
            total = job["expected_total"]
            if (type(total) is not int or not 0 <= total <= 24
                    or sorted(r["position"] for r in results_by_job[job["job_id"]]) != list(range(1, total + 1))):
                job_errors.append("Completed search has an invalid total, count or positions")
            if not accepted or accepted[-1]["has_next"] != 0:
                job_errors.append("Completed search has no accepted terminal page")
            if any(q["severity"] == "error" and q["resolved_at"] is None
                   for q in issues_by_job[job["job_id"]]):
                job_errors.append("Completed search has unresolved blocking quality errors")
        job["trusted"] = job["status"] == "completed" and not job_errors
        for error in job_errors:
            anomalies.append({"job_id": job["job_id"], "message": error})
        if not job["trusted"]:
            rejected = [p for p in attempts if p["validation_status"] == "rejected"]
            latest = rejected[-1] if rejected else None
            reason = ("; ".join(job_errors) if job_errors else
                      job["last_error"] or ("Collection in progress" if job["status"] == "running"
                                            else "Not collected yet"))
            gaps.append({k: job[k] for k in (
                "job_id", "search_date", "store_id", "store_name", "city", "keyword", "status",
            )} | {
                "reason": reason,
                "accepted_pages": [p["page_number"] for p in accepted],
                "saved_partial_observations": len(results_by_job[job["job_id"]]),
                "failed_page": latest["page_number"] if latest else None,
                "last_http_status": latest["http_status"] if latest else None,
                "error_code": latest["error_code"] if latest else None,
            })

    # Audit the task matrix using identities already saved for this run. For old
    # runs this cannot detect an entire store or keyword absent from every job.
    identities = {j["store_id"]: (j["store_name"], j["city"]) for j in all_jobs}
    keywords = {j["keyword"] for j in all_jobs}
    present = {(j["search_date"], j["store_id"], j["keyword"]) for j in jobs}
    missing_jobs = []
    for offset in range((end - start).days + 1):
        day = (start + timedelta(days=offset)).isoformat()
        for sid, (name, town) in sorted(identities.items()):
            if (store_id is not None and sid != store_id) or (city is not None and town != city):
                continue
            for term in sorted(keywords):
                if keyword is not None and term != keyword:
                    continue
                if (day, sid, term) not in present:
                    missing = dict(job_id=None, search_date=day, store_id=sid, store_name=name,
                                   city=town, keyword=term, status="missing_job", trusted=False,
                                   expected_total=None)
                    missing_jobs.append(missing)
                    gaps.append({k: v for k, v in missing.items() if k not in ("trusted", "expected_total")}
                                | {"reason": "Expected task is missing from the saved job matrix",
                                   "accepted_pages": [], "saved_partial_observations": 0,
                                   "failed_page": None, "last_http_status": None, "error_code": "MISSING_JOB"})
    jobs.extend(missing_jobs)
    duplicate_checks = {
        "search_jobs": _duplicates(jobs, ("search_date", "store_id", "keyword")),
        "accepted_pages": _duplicates([p for p in pages if p["validation_status"] == "accepted"],
                                      ("job_id", "page_number")),
        "result_positions": _duplicates(results, ("job_id", "position")),
        "attempt_numbers": _duplicates(pages, ("job_id", "page_number", "attempt_number")),
    }
    integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    foreign_keys = [list(row) for row in conn.execute("PRAGMA foreign_key_check")]
    check_ok = not (anomalies or missing_jobs or any(duplicate_checks.values())
                    or integrity != "ok" or foreign_keys)

    def breakdown(key):
        groups = defaultdict(list)
        for job in jobs:
            groups[job[key]].append(job)
        return [{key: value, **_summary(group)}
                for value, group in sorted(groups.items(), key=lambda pair: str(pair[0]))]

    failure_groups = defaultdict(list)
    for gap in gaps:
        failure_groups[(gap["search_date"], gap["store_id"], gap["reason"], gap["failed_page"])].append(gap)
    grouped_gaps = [dict(search_date=key[0], store_id=key[1], reason=key[2], failed_page=key[3],
                        searches=len(group), keywords=sorted(g["keyword"] for g in group))
                    for key, group in sorted(failure_groups.items(), key=lambda item: str(item[0]))]
    return {
        "generated_at": utc_now(), "database": str(path),
        "run": {k: run[k] for k in ("run_id", "status", "start_date", "end_date", "started_at",
                                   "last_resumed_at", "finished_at")},
        "scope": {"start_date": start.isoformat(), "end_date": end.isoformat(),
                  "city": city, "store_id": store_id, "keyword": keyword},
        "summary": _summary(jobs) | {
            "saved_observations": len(results),
            "trusted_observations": sum(len(results_by_job[j["job_id"]]) for j in jobs if j["trusted"]),
            "rejected_attempts": sum(p["validation_status"] == "rejected" for p in pages),
            "unresolved_issues": sum(q["resolved_at"] is None for q in issues),
            "resolved_issues": sum(q["resolved_at"] is not None for q in issues),
        },
        "by_date": breakdown("search_date"), "by_store": breakdown("store_id"),
        "by_city": breakdown("city"), "by_keyword": breakdown("keyword"),
        "trusted_job_ids": sorted(j["job_id"] for j in jobs if j["trusted"]),
        "gap_groups": grouped_gaps, "gaps": sorted(gaps, key=lambda g: (g["search_date"], g["store_id"], g["keyword"])),
        "issues": issues,
        "checks": {"passed": check_ok, "counts": dict(counters), "anomalies": anomalies,
                   "duplicates": duplicate_checks, "missing_job_count": len(missing_jobs),
                   "sqlite_integrity": integrity, "foreign_key_violations": foreign_keys},
        "limitations": [
            "Job-matrix checks infer stores and keywords from the selected run's saved jobs; "
            "they cannot identify an entire store or keyword omitted from every job.",
            "Coverage is measurement coverage, not inventory or sales coverage.",
            "A consistent partial collection can pass integrity checks while coverage remains below 100%.",
        ],
    }


def format_coverage_report(report):
    """Concise terminal summary; JSON contains individual gaps and issue history."""
    summary, scope = report["summary"], report["scope"]
    coverage = summary["coverage_percent"]
    lines = [
        f"Run {report['run']['run_id']} ({report['run']['status']}): {scope['start_date']} to {scope['end_date']}",
        f"Trusted searches: {summary['trusted_searches']}/{summary['expected_searches']}",
        "Coverage: " + (f"{coverage:.2f}%" if coverage is not None else "N/A (no expected searches)"),
        f"Missing/untrusted: {summary['missing_or_untrusted_searches']}; valid empty searches: {summary['valid_empty_searches']}",
        f"Trusted observations: {summary['trusted_observations']}; saved observations: {summary['saved_observations']}",
        "Integrity checks: " + ("PASS" if report["checks"]["passed"] else "FAIL — inspect JSON details"),
        "", "Daily coverage:",
    ]
    for row in report["by_date"]:
        value = row["coverage_percent"]
        percentage = f"{value:.2f}%" if value is not None else "N/A"
        lines.append(f"  {row['search_date']}: {row['trusted_searches']}/{row['expected_searches']} ({percentage})")
    lines.extend(["", "Gap groups:"])
    for group in report["gap_groups"]:
        lines.append(f"  {group['search_date']} {group['store_id']}: {group['searches']} searches; "
                     f"page {group['failed_page'] or 'N/A'}; {group['reason']}")
    if not report["gap_groups"]:
        lines.append("  None")
    return "\n".join(lines)
