"""Serve the local dashboard's audited collection over HTTP."""
import json
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from part2.checks.coverage import database_snapshot, build_snapshot_coverage_report


def dashboard_data():
    with database_snapshot() as (db, path):
        if not db.execute("SELECT 1 FROM crawl_runs LIMIT 1").fetchone():
            return None
        audit = build_snapshot_coverage_report(db, path)
        run = audit["run"]
        rid = (run["run_id"],)
        start = date.fromisoformat(run["start_date"])
        days = (date.fromisoformat(run["end_date"]) - start).days + 1
        dates = [(start + timedelta(days=i)).isoformat() for i in range(days)]
        trusted = set(audit["trusted_job_ids"])
        jobs, stores, keywords, products = {}, {}, {}, {}
        for j in db.execute("SELECT j.*,s.name,s.city FROM search_jobs j JOIN stores s USING(store_id) WHERE run_id=?", rid):
            sid, term = j["store_id"], j["keyword"]
            stores[sid] = dict(id=sid, name=j["name"], city=j["city"])
            keywords[term] = dict(id=term, term=term, monthly=j["monthly_searches"])
            jobs[j["job_id"]] = dict(id=str(j["job_id"]), storeId=sid, keywordId=term,
                day=dates.index(j["search_date"]), status=j["status"], blocked=j["status"]=="completed" and j["job_id"] not in trusted,
                weight=j["monthly_searches"], results=[], collectedAt=j["updated_at"])
        for r in db.execute("SELECT r.* FROM search_results r JOIN search_jobs j USING(job_id) WHERE run_id=? ORDER BY job_id,position", rid):
            products[r["product_id"]] = dict(id=r["product_id"], title=r["title"], brand=r["brand"])
            jobs[r["job_id"]]["results"].append(dict(position=r["position"], productId=r["product_id"],
                title=r["title"], brand=r["brand"], sponsored=bool(r["sponsored"]), inStock=bool(r["in_stock"]), price=r["price"]))
        issues = []
        for q in db.execute("""SELECT q.*,p.page_number,p.attempt_number,p.http_status,p.duration_ms,p.response_body,p.returned_store_id
                FROM quality_issues q JOIN search_jobs j USING(job_id) LEFT JOIN search_pages p USING(page_attempt_id)
                WHERE j.run_id=? ORDER BY q.issue_id DESC""", rid):
            job = jobs[q["job_id"]]
            issues.append(dict(id=str(q["issue_id"]), day=job["day"], storeId=job["storeId"], keywordId=job["keywordId"],
                page=q["page_number"], attempt=q["attempt_number"], http=q["http_status"], code=q["issue_code"],
                explanation=q["message"], resolved=bool(q["resolved_at"]), returnedStore=q["returned_store_id"],
                raw=q["response_body"] or "", timingMs=q["duration_ms"]))
        return dict(run=dict(id=str(run["run_id"]), status=run["status"], collectedAt=run["finished_at"] or max((j["collectedAt"] for j in jobs.values()), default=run["started_at"])),
            dates=dates, jobs=list(jobs.values()), issues=issues, stores=list(stores.values()), keywords=list(keywords.values()),
            brands=sorted({p["brand"] for p in products.values()}), products=list(products.values()))


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/api/dashboard":
            self.send_error(404)
            return
        try:
            payload = json.dumps(dashboard_data(), separators=(",", ":")).encode()
        except Exception:
            self.send_error(503, "Dashboard database unavailable")
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8766), Handler).serve_forever()

