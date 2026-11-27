"""Search-volume-weighted visibility and observed stock from audited data.

All sections share one SQLite snapshot, run, filter scope and trust decision.
No model calls, network requests or writes to the source database are performed.
"""

from collections import Counter, defaultdict
from datetime import date, timedelta

from part2.checks.coverage import database_snapshot, build_snapshot_coverage_report
from part2.config import DATABASE_PATH


CHANNELS = ("overall", "organic", "sponsored")


def percent(numerator, denominator):
    return 100 * numerator / denominator if denominator else None


def difference(current, previous):
    return current - previous if current is not None and previous is not None else None


def coverage(jobs):
    trusted = sum(j["trusted"] for j in jobs)
    return dict(expected_searches=len(jobs), trusted_searches=trusted,
                coverage_percent=percent(trusted, len(jobs)),
                valid_empty_searches=sum(j["trusted"] and j["expected_total"] == 0 for j in jobs))


def visibility(jobs, results, brand):
    """Return exact supporting weighted counts; divide only after aggregation."""
    numerator, denominator, raw = Counter(), Counter(), Counter()
    for job in jobs:
        if not job["trusted"]:
            continue
        for row in results[job["job_id"]]:
            if row["position"] > 8:
                continue
            for channel in ("overall", "sponsored" if row["sponsored"] else "organic"):
                denominator[channel] += job["monthly_searches"]
                if row["brand"] == brand:
                    numerator[channel] += job["monthly_searches"]
                    raw[channel] += 1
    return {channel: dict(share_percent=percent(numerator[channel], denominator[channel]),
                          weighted_brand_slots=numerator[channel],
                          weighted_total_slots=denominator[channel], brand_slots=raw[channel])
            for channel in CHANNELS}


def stock_observations(jobs, results, brand):
    """One product/store/day observation; keyword appearances are evidence."""
    groups = {}
    for job in jobs:
        if not job["trusted"]:
            continue
        for row in results[job["job_id"]]:
            if row["brand"] != brand:
                continue
            key = (row["product_id"], job["store_id"], job["search_date"])
            entry = groups.setdefault(key, dict(
                product_id=row["product_id"], title=row["title"], store_id=job["store_id"],
                store_name=job["store_name"], city=job["city"], search_date=job["search_date"],
                states=set(), keywords=set(), job_ids=set(),
            ))
            entry["states"].add(bool(row["in_stock"]))
            entry["keywords"].add(job["keyword"])
            entry["job_ids"].add(job["job_id"])
    output = []
    for key in sorted(groups):
        entry = groups[key]
        states = entry.pop("states")
        entry["state"] = "conflicting" if len(states) > 1 else "in_stock" if True in states else "out_of_stock"
        entry["keywords"] = sorted(entry["keywords"])
        entry["job_ids"] = sorted(entry["job_ids"])
        output.append(entry)
    return output


def stock_summary(observations):
    counts = Counter(row["state"] for row in observations)
    known = counts["in_stock"] + counts["out_of_stock"]
    return dict(availability_percent=percent(counts["in_stock"], known),
                observed_product_store_days=len(observations), consistent_product_store_days=known,
                in_stock=counts["in_stock"], out_of_stock=counts["out_of_stock"],
                conflicting=counts["conflicting"])


def stock_issues(observations):
    grouped = defaultdict(list)
    for row in observations:
        grouped[(row["product_id"], row["store_id"])].append(row)
    issues = []
    for group in grouped.values():
        group.sort(key=lambda row: row["search_date"])
        out = [row["search_date"] for row in group if row["state"] == "out_of_stock"]
        conflicts = [row["search_date"] for row in group if row["state"] == "conflicting"]
        if not out and not conflicts:
            continue
        latest = group[-1]
        issues.append({k: latest[k] for k in ("product_id", "title", "store_id", "store_name", "city")} | dict(
            last_observed_date=latest["search_date"], last_observed_state=latest["state"],
            last_out_of_stock_date=max(out) if out else None,
            observed_out_of_stock_days=len(out), out_of_stock_dates=out, conflicting_dates=conflicts,
            related_keywords=sorted({k for row in group for k in row["keywords"]}),
        ))
    return sorted(issues, key=lambda row: (-row["observed_out_of_stock_days"], row["store_id"], row["product_id"]))


def period_comparison(current, previous, results, brand, start, end, run_start):
    days = (end - start).days + 1
    previous_start, previous_end = start - timedelta(days=days), start - timedelta(days=1)
    base = dict(start_date=previous_start.isoformat(), end_date=previous_end.isoformat(),
                expected_pairs=len(current), matched_pairs=0, paired_coverage_percent=None)
    if previous_start < run_start:
        return base | dict(available=False, reason="Previous equal-length period is outside the selected run"), [], []
    old = {(j["search_date"], j["store_id"], j["keyword"]): j for j in previous if j["trusted"]}
    paired_current, paired_previous = [], []
    for job in current:
        key = ((date.fromisoformat(job["search_date"]) - timedelta(days=days)).isoformat(),
               job["store_id"], job["keyword"])
        if job["trusted"] and key in old:
            paired_current.append(job)
            paired_previous.append(old[key])
    base.update(matched_pairs=len(paired_current),
                paired_coverage_percent=percent(len(paired_current), len(current)))
    if not paired_current:
        return base | dict(available=False, reason="No trusted matched searches in both periods"), [], []
    now, before = visibility(paired_current, results, brand), visibility(paired_previous, results, brand)
    metrics = {channel: dict(current=now[channel], previous=before[channel],
                            change_pp=difference(now[channel]["share_percent"], before[channel]["share_percent"]),
                            weighted_slot_change=now[channel]["weighted_brand_slots"] - before[channel]["weighted_brand_slots"])
               for channel in CHANNELS}
    # Stock comparisons also require the same product/store keys on paired days.
    now_stock = stock_observations(paired_current, results, brand)
    old_stock = stock_observations(paired_previous, results, brand)
    old_keys = {(r["product_id"], r["store_id"], r["search_date"]): r for r in old_stock if r["state"] != "conflicting"}
    paired_now_stock, paired_old_stock = [], []
    for row in now_stock:
        key = (row["product_id"], row["store_id"],
               (date.fromisoformat(row["search_date"]) - timedelta(days=days)).isoformat())
        if row["state"] != "conflicting" and key in old_keys:
            paired_now_stock.append(row)
            paired_old_stock.append(old_keys[key])
    stock_now, stock_old = stock_summary(paired_now_stock), stock_summary(paired_old_stock)
    return base | dict(available=True, reason=None, visibility=metrics, stock=dict(
        current=stock_now, previous=stock_old, matched_product_store_day_pairs=len(paired_now_stock),
        change_pp=difference(stock_now["availability_percent"], stock_old["availability_percent"]),
    )), paired_current, paired_previous


def build_analytics_report(database_path=DATABASE_PATH, run_id=None, start_date=None,
                           end_date=None, city=None, store_id=None, keyword=None, brand="Peakfuel"):
    """Build dashboard/assistant data from one audited collection and snapshot.

    Default period is the latest seven days ending at the last trusted date in
    the filtered scope (clipped to the run). Explicit dates override this default.
    Percentages are unrounded so downstream displays choose their own precision.
    """
    if not isinstance(brand, str) or not brand.strip():
        raise ValueError("brand must be a nonempty string")
    with database_snapshot(database_path) as (conn, path):
        audit = build_snapshot_coverage_report(conn, path, run_id=run_id, city=city,
                                                store_id=store_id, keyword=keyword)
        if audit["checks"]["sqlite_integrity"] != "ok" or audit["checks"]["foreign_key_violations"]:
            raise ValueError("Database integrity checks failed; inspect the coverage report")
        run = audit["run"]
        trusted_ids = set(audit["trusted_job_ids"])
        jobs = [dict(row) for row in conn.execute(
            "SELECT j.*, s.name store_name, s.city FROM search_jobs j LEFT JOIN stores s USING(store_id) WHERE j.run_id=?",
            (run["run_id"],)) if (city is None or row["city"] == city)
            and (store_id is None or row["store_id"] == store_id)
            and (keyword is None or row["keyword"] == keyword)]
        for job in jobs:
            job["trusted"] = job["job_id"] in trusted_ids
        for gap in audit["gaps"]:
            if gap["status"] == "missing_job":
                jobs.append(gap | dict(trusted=False, expected_total=None))
        run_start, run_end = date.fromisoformat(run["start_date"]), date.fromisoformat(run["end_date"])
        latest = max((date.fromisoformat(j["search_date"]) for j in jobs if j["trusted"]), default=run_end)
        end = date.fromisoformat(end_date) if end_date else latest
        start = date.fromisoformat(start_date) if start_date else max(run_start, end - timedelta(days=6))
        if not run_start <= start <= end <= run_end:
            raise ValueError("Analytics dates must be ordered and within the selected run")
        current = [j for j in jobs if start.isoformat() <= j["search_date"] <= end.isoformat()]
        results = defaultdict(list)
        for row in conn.execute("SELECT r.* FROM search_results r JOIN search_jobs j USING(job_id) WHERE j.run_id=?", (run["run_id"],)):
            if row["job_id"] in trusted_ids:
                results[row["job_id"]].append(dict(row))

        def compare(group, previous):
            return period_comparison(group, previous, results, brand, start, end, run_start)[0]

        comparison, matched_current, matched_previous = period_comparison(current, jobs, results, brand, start, end, run_start)
        current_ids = {j["job_id"] for j in current if j["trusted"]}
        brands = sorted({r["brand"] for j in (current + matched_previous) if j["trusted"] for r in results[j["job_id"]]} | {brand})
        competitors = []
        for name in brands:
            now = visibility(current, results, name)
            entry = dict(brand=name, visibility=now, comparison=None)
            if comparison["available"]:
                a, b = visibility(matched_current, results, name), visibility(matched_previous, results, name)
                entry["comparison"] = {channel: dict(current=a[channel], previous=b[channel],
                    change_pp=difference(a[channel]["share_percent"], b[channel]["share_percent"])) for channel in CHANNELS}
            competitors.append(entry)
        competitors.sort(key=lambda row: (-(row["visibility"]["overall"]["share_percent"] or 0), row["brand"]))

        def breakdown(key):
            entries = []
            for value in sorted({j[key] for j in current}, key=str):
                group = [j for j in current if j[key] == value]
                prior = [j for j in jobs if j[key] == value]
                comp = compare(group, prior)
                scores = [(name, visibility(group, results, name)["organic"]["share_percent"])
                          for name in brands if name != brand]
                top = max((score for _, score in scores if score is not None), default=0)
                entry = {key: value, "coverage": coverage(group), "visibility": visibility(group, results, brand),
                         "comparison": comp,
                         "leading_organic_competitors": sorted(name for name, score in scores if top > 0 and score == top),
                         "organic_weighted_slot_loss": max(0, -comp["visibility"]["organic"]["weighted_slot_change"]) if comp["available"] else None}
                if key == "store_id":
                    entry.update(store_name=group[0]["store_name"], city=group[0]["city"])
                if key == "keyword":
                    volumes = sorted({j["monthly_searches"] for j in group if "monthly_searches" in j})
                    entry["monthly_searches"] = volumes[0] if len(volumes) == 1 else None
                    entry["search_volume_snapshots"] = volumes
                entries.append(entry)
            return sorted(entries, key=lambda row: (-(row["organic_weighted_slot_loss"] or 0), str(row[key])))

        trend = []
        for offset in range((end - start).days + 1):
            day = (start + timedelta(days=offset)).isoformat()
            group = [j for j in current if j["search_date"] == day]
            trend.append(dict(search_date=day, coverage=coverage(group), visibility=visibility(group, results, brand)))
        observed_stock = stock_observations(current, results, brand)
        by_keyword, by_store = breakdown("keyword"), breakdown("store_id")
        investigations = []
        for row in by_keyword:
            if (row["organic_weighted_slot_loss"] or 0) > 0:
                investigations.append(dict(kind="organic_visibility_loss", keyword=row["keyword"],
                    weighted_slot_loss=row["organic_weighted_slot_loss"],
                    change_pp=row["comparison"]["visibility"]["organic"]["change_pp"],
                    matched_pairs=row["comparison"]["matched_pairs"], scope=scope_dates(start, end)))
        stock_problem_rows = stock_issues(observed_stock)
        for row in stock_problem_rows:
            if row["observed_out_of_stock_days"] >= 2:
                investigations.append(dict(kind="repeated_observed_stock_issue", product_id=row["product_id"],
                    store_id=row["store_id"], observed_out_of_stock_days=row["observed_out_of_stock_days"],
                    last_observed_state=row["last_observed_state"], scope=scope_dates(start, end)))
                break
        return dict(
            generated_at=audit["generated_at"], run=run,
            scope=scope_dates(start, end) | dict(city=city, store_id=store_id, keyword=keyword, brand=brand),
            coverage=coverage(current), visibility=visibility(current, results, brand), comparison=comparison,
            trend=trend, competitors=competitors, by_keyword=by_keyword, by_store=by_store,
            stock=stock_summary(observed_stock), stock_observations=observed_stock, stock_issues=stock_problem_rows,
            investigations=investigations[:3], trusted_job_ids=sorted(current_ids),
            quality=dict(checks=audit["checks"], gaps=[g for g in audit["gaps"] if start.isoformat() <= g["search_date"] <= end.isoformat()]),
            definitions=dict(first_screen="Positions 1–8, including out-of-stock appearances",
                weighting="Monthly search volume snapshot per job; equal store/day weight otherwise",
                visibility="100 × weighted brand slots / weighted all-brand slots, separately by channel",
                stock="Consistent product/store/day observations; conflicts excluded from availability denominator",
                comparison="Equal-length preceding period; paired store/keyword/day offsets trusted in both periods",
                missing="No denominator means null (N/A); incomplete searches excluded, measured empty searches counted in coverage"),
            limitations=audit["limitations"] + [
                "Visibility is measured slot share, not actual shopper impressions or sales.",
                "Stock describes returned products only; missing products are not assumed unavailable.",
                "Daily coverage can vary; comparisons use matched searches and expose pair coverage.",
            ],
        )


def scope_dates(start, end):
    return dict(start_date=start.isoformat(), end_date=end.isoformat())


def format_analytics_report(report):
    scope = report["scope"]
    lines = [f"{scope['brand']} — run {report['run']['run_id']}: {scope['start_date']} to {scope['end_date']}",
             f"Trusted searches: {report['coverage']['trusted_searches']}/{report['coverage']['expected_searches']}"]
    for channel in CHANNELS:
        value = report["visibility"][channel]["share_percent"]
        lines.append(f"{channel.title()} first-screen share: " + (f"{value:.2f}%" if value is not None else "N/A"))
    stock = report["stock"]
    value = stock["availability_percent"]
    lines.append("Observed stock availability: " + (f"{value:.2f}%" if value is not None else "N/A")
                 + f" ({stock['consistent_product_store_days']} consistent observations; {stock['conflicting']} conflicts)")
    comp = report["comparison"]
    lines.append(f"Comparison: {comp['start_date']} to {comp['end_date']}; {comp['matched_pairs']}/{comp['expected_pairs']} matched searches")
    if comp["available"]:
        for channel in CHANNELS:
            delta = comp["visibility"][channel]["change_pp"]
            lines.append(f"  {channel.title()} change: " + (f"{delta:+.2f} pp" if delta is not None else "N/A"))
    else:
        lines.append("  " + comp["reason"])
    return "\n".join(lines)
