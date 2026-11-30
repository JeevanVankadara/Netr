"""Plain-English assistant: Gemini chooses analytics tools, code computes every number.

question -> Gemini function calls -> build_analytics_report (audited, deterministic)
-> Gemini writes the answer from the tool results -> every number in the answer is
checked against those results (one rewrite allowed) -> answer, evidence, verified flag.

The model never sees raw crawl rows and never writes SQL. It can only pick filters
for the same analytics function the dashboard and CLI use, so a wrong answer is a
wrong choice of tool/filter (visible in the evidence), not a wrong formula.
"""
import json
import os
import re
import time
from datetime import date
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from part2.analytics import build_analytics_report

MAX_MODEL_CALLS = 8
MAX_HISTORY = 6
DROP_KEYS = {"weighted_brand_slots", "weighted_total_slots", "weighted_slot_change", "job_ids",
             "trusted_job_ids", "search_volume_snapshots", "generated_at"}
CHANNELS = ("overall", "organic", "sponsored")


class AssistantError(Exception):
    """A problem the manager should see verbatim (bad data state, model gave up)."""


class ToolError(Exception):
    """Invalid tool arguments; returned to the model so it can correct itself."""


# --------------------------------------------------------------------------- model

def gemini(system, contents, tools):
    """One Gemini generateContent call; returns the candidate's content dict."""
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("Set GEMINI_API_KEY on the dashboard API server to enable Gemini.")
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents,
            "tools": [{"functionDeclarations": tools}]}
    request = Request(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                      data=json.dumps(body).encode(),
                      headers={"x-goog-api-key": key, "Content-Type": "application/json"})
    for attempt in range(3):
        try:
            with urlopen(request, timeout=30) as response:
                data = json.load(response)
            candidates = data.get("candidates") or []
            if not candidates or not candidates[0].get("content", {}).get("parts"):
                reason = candidates[0].get("finishReason") if candidates else data.get("promptFeedback")
                raise AssistantError(f"Gemini returned no answer ({reason}). Try rephrasing the question.")
            return candidates[0]["content"]
        except HTTPError as exc:
            if exc.code not in {500, 502, 503, 504} or attempt == 2:
                raise
            exc.close()
        except (URLError, TimeoutError):
            if attempt == 2:
                raise
        time.sleep(2 ** attempt)


# --------------------------------------------------------------------------- tools

FILTER_PROPERTIES = {
    "start_date": {"type": "string", "description": "First day, YYYY-MM-DD. Omit to use the dashboard period."},
    "end_date": {"type": "string", "description": "Last day, YYYY-MM-DD. For one day pass the same date as start_date."},
    "city": {"type": "string", "description": "City name, or 'all'. Omit to use the dashboard filter."},
    "store": {"type": "string", "description": "Store name or ID, or 'all'. Omit to use the dashboard filter."},
    "keyword": {"type": "string", "description": "Exact search keyword, or 'all'. Omit to use the dashboard filter."},
}


def declaration(name, description, extra=None, required=()):
    return {"name": name, "description": description,
            "parameters": {"type": "object", "properties": FILTER_PROPERTIES | (extra or {}),
                           "required": list(required)}}


TOOL_DECLARATIONS = [
    declaration("get_performance",
                "Peakfuel headline for a scope: measurement coverage; first-screen share overall, organic "
                "and sponsored (separate denominators); change in percentage points versus the preceding "
                "equal-length period on matched searches; observed stock availability and its change; "
                "investigation candidates. Use for 'how did we do' questions."),
    declaration("get_breakdown",
                "One row per keyword or per store in the scope: coverage, Peakfuel shares by channel, change "
                "versus the preceding period, leading organic competitor and organic weighted-slot loss "
                "(priority index). Use for 'which keyword/store' questions.",
                {"dimension": {"type": "string", "enum": ["keyword", "store"]}}, ["dimension"]),
    declaration("get_competitors",
                "Every brand's first-screen share by channel and its change in percentage points versus the "
                "preceding period on matched searches. Use for 'who took our slots' or competitor questions."),
    declaration("get_daily_trend",
                "One row per day in the period: coverage and Peakfuel shares by channel. Unmeasured days are null."),
    declaration("get_stock",
                "Observed Peakfuel stock: availability, change versus the preceding period, and product/store "
                "stock issues with out-of-stock dates and latest observed state. Pass date to list products "
                "observed out of stock or conflicting on that one day.",
                {"date": {"type": "string", "description": "One day, YYYY-MM-DD (optional)."}}),
    declaration("get_data_gaps",
                "Searches expected in the scope that were not measured or not trusted, grouped by store, "
                "keyword, date and reason. Use for data quality or 'what wasn't measured' questions."),
]


def compact(value):
    """Round floats and drop internal fields so tool output stays small and readable."""
    if isinstance(value, dict):
        return {k: compact(v) for k, v in value.items() if k not in DROP_KEYS}
    if isinstance(value, list):
        return [compact(v) for v in value]
    if isinstance(value, float):
        return round(value, 2)
    return value


def shares(visibility):
    return {channel: visibility[channel]["share_percent"] for channel in CHANNELS}


def changes(by_channel):
    return {channel: dict(current_share_percent=by_channel[channel]["current"]["share_percent"],
                          previous_share_percent=by_channel[channel]["previous"]["share_percent"],
                          change_pp=by_channel[channel]["change_pp"]) for channel in CHANNELS}


def period_change(comparison):
    if not comparison or not comparison.get("available"):
        return {"available": False, "reason": (comparison or {}).get("reason") or "No matched previous period"}
    return dict(available=True, previous_period=f"{comparison['start_date']} to {comparison['end_date']}",
                matched_pairs=comparison["matched_pairs"], expected_pairs=comparison["expected_pairs"],
                **changes(comparison["visibility"]))


class Toolbox:
    """Resolves the model's filters against the collection and runs the analytics."""

    def __init__(self, scope, report=build_analytics_report):
        self.report_fn = report
        self.dashboard = {k: scope.get(k) for k in ("start_date", "end_date", "city", "store_id", "keyword")}
        self.run_id = scope.get("run_id")
        self.cache = {}
        first = report(run_id=self.run_id)
        run = first["run"]
        self.run_id, self.run_start, self.run_end = run["run_id"], run["start_date"], run["end_date"]
        whole = self.report(start_date=self.run_start, end_date=self.run_end)
        if not whole["quality"]["checks"]["passed"]:
            raise AssistantError("The collection failed its integrity checks, so the assistant will not "
                                 "answer from it. Review Data quality.")
        self.latest = max((t["search_date"] for t in whole["trend"] if t["coverage"]["trusted_searches"]),
                          default=self.run_end)
        self.run_status = run["status"]
        self.stores = [dict(id=s["store_id"], name=s["store_name"], city=s["city"]) for s in whole["by_store"]]
        self.keywords = [dict(keyword=k["keyword"], monthly_searches=k["monthly_searches"]) for k in whole["by_keyword"]]
        self.cities = sorted({s["city"] for s in self.stores})
        self.definitions = whole["definitions"]

    def report(self, **params):
        params = {"run_id": self.run_id} | params
        key = json.dumps(params, sort_keys=True)
        if key not in self.cache:
            self.cache[key] = self.report_fn(**params)
        return self.cache[key]

    def context(self):
        store_names = {s["id"]: s["name"] for s in self.stores}
        return dict(brand="Peakfuel", run_id=self.run_id, run_status=self.run_status,
                    collected_dates=f"{self.run_start} to {self.run_end}", latest_measured_date=self.latest,
                    dashboard_selection=dict(start_date=self.dashboard["start_date"], end_date=self.dashboard["end_date"],
                                             city=self.dashboard["city"] or "all",
                                             store=store_names.get(self.dashboard["store_id"], "all"),
                                             keyword=self.dashboard["keyword"] or "all"),
                    stores=self.stores, keywords=self.keywords, definitions=self.definitions)

    def resolve(self, args):
        params = dict(self.dashboard)
        if args.get("start_date") or args.get("end_date"):
            start = args.get("start_date") or None
            end = args.get("end_date") or (start if start and start > (params["end_date"] or self.latest) else params["end_date"])
            for value in (start, end):
                try:
                    if value:
                        date.fromisoformat(value)
                except ValueError:
                    raise ToolError(f"Dates must be YYYY-MM-DD, got {value!r}.") from None
                if value and not self.run_start <= value <= self.run_end:
                    raise ToolError(f"Only {self.run_start} to {self.run_end} was collected; {value} is outside it.")
            if start and end and start > end:
                raise ToolError("start_date must not be after end_date.")
            params.update(start_date=start, end_date=end)
        if "city" in args:
            params["city"] = self.match(args["city"], self.cities, "city")
        if "store" in args:
            choice = str(args["store"]).strip().lower()
            if choice in ("all", ""):
                params["store_id"] = None
            else:
                found = [s for s in self.stores if choice in (s["id"].lower(), s["name"].lower())]
                if not found:
                    raise ToolError(f"Unknown store {args['store']!r}. Stores: "
                                    + ", ".join(f"{s['name']} ({s['id']})" for s in self.stores))
                params["store_id"] = found[0]["id"]
        if "keyword" in args:
            params["keyword"] = self.match(args["keyword"], [k["keyword"] for k in self.keywords], "keyword")
        return params

    @staticmethod
    def match(value, options, label):
        value = str(value).strip()
        if value.lower() in ("all", ""):
            return None
        for option in options:
            if option.lower() == value.lower():
                return option
        raise ToolError(f"Unknown {label} {value!r}. Collected {label}s: {', '.join(options)}.")

    def run(self, name, args):
        handler = getattr(self, "tool_" + name.removeprefix("get_"), None)
        if handler is None:
            raise ToolError(f"Unknown tool {name}.")
        args = dict(args or {})
        extra = {k: args.pop(k) for k in ("dimension", "date") if k in args}
        unknown = set(args) - set(FILTER_PROPERTIES)
        if unknown:
            raise ToolError(f"Unknown arguments: {', '.join(sorted(unknown))}.")
        if extra.get("date"):
            args.update(start_date=extra["date"], end_date=extra["date"])
        params = self.resolve(args)
        try:
            report = self.report(**params)
        except ValueError as exc:
            raise ToolError(str(exc)) from None
        scope = dict(report["scope"], store=next((s["name"] for s in self.stores if s["id"] == params["store_id"]), None))
        scope.pop("store_id", None)
        result = handler(report, **{k: v for k, v in extra.items() if k == "dimension"}, day=extra.get("date"))
        return compact(dict(scope=scope, coverage=report["coverage"]) | result)

    def tool_performance(self, r, day=None):
        return dict(visibility_share_percent=shares(r["visibility"]),
                    vs_previous_period=period_change(r["comparison"]) | (
                        {"stock": r["comparison"]["stock"]} if r["comparison"].get("stock") else {}),
                    stock=r["stock"], investigations=r["investigations"],
                    unmeasured_searches_in_period=len(r["quality"]["gaps"]))

    def tool_breakdown(self, r, dimension="keyword", day=None):
        rows = []
        for row in r["by_store" if dimension == "store" else "by_keyword"]:
            label = (dict(store=row["store_name"], store_id=row["store_id"], city=row["city"]) if dimension == "store"
                     else dict(keyword=row["keyword"], monthly_searches=row["monthly_searches"]))
            rows.append(label | dict(coverage_percent=row["coverage"]["coverage_percent"],
                                     trusted_searches=row["coverage"]["trusted_searches"],
                                     expected_searches=row["coverage"]["expected_searches"],
                                     share_percent=shares(row["visibility"]),
                                     vs_previous_period=period_change(row["comparison"]),
                                     leading_organic_competitors=row["leading_organic_competitors"],
                                     organic_weighted_slot_loss=row["organic_weighted_slot_loss"]))
        return dict(dimension=dimension, sorted_by="organic_weighted_slot_loss (largest loss first)", rows=rows)

    def tool_competitors(self, r, day=None):
        comparison = r["comparison"]
        return dict(previous_period=period_change(comparison).get("previous_period"),
                    matched_pairs=comparison.get("matched_pairs"),
                    brands=[dict(brand=c["brand"], is_focus_brand=c["brand"] == r["scope"]["brand"],
                                 share_percent=shares(c["visibility"]),
                                 change_vs_previous_period=changes(c["comparison"]) if c["comparison"] else None)
                            for c in r["competitors"]])

    def tool_daily_trend(self, r, day=None):
        return dict(days=[dict(date=t["search_date"], coverage_percent=t["coverage"]["coverage_percent"],
                               trusted_searches=t["coverage"]["trusted_searches"],
                               expected_searches=t["coverage"]["expected_searches"],
                               share_percent=shares(t["visibility"])) for t in r["trend"]])

    def tool_stock(self, r, day=None):
        issues = sorted(r["stock_issues"], key=lambda i: (i["last_observed_state"] != "out_of_stock",
                                                          -i["observed_out_of_stock_days"], i["title"], i["store_name"]))
        result = dict(availability=r["stock"], vs_previous_period=r["comparison"].get("stock"),
                      issue_count=len(issues), issues=issues[:40], issues_truncated=len(issues) > 40)
        if day:
            seen = [o for o in r["stock_observations"] if o["search_date"] == day]
            problems = [dict(title=o["title"], store=o["store_name"], city=o["city"], state=o["state"],
                             keywords=o["keywords"]) for o in seen if o["state"] != "in_stock"]
            result |= dict(date=day, observed_product_store_pairs=len(seen), not_in_stock=problems[:60],
                           not_in_stock_truncated=len(problems) > 60)
        return result

    def tool_data_gaps(self, r, day=None):
        gaps = r["quality"]["gaps"]

        def count(key):
            totals = {}
            for gap in gaps:
                totals[str(gap.get(key))] = totals.get(str(gap.get(key)), 0) + 1
            return totals
        return dict(unmeasured_searches=len(gaps), by_store=count("store_name"), by_keyword=count("keyword"),
                    by_date=count("search_date"), by_status=count("status"), by_error=count("error_code"),
                    examples=[{k: g.get(k) for k in ("search_date", "store_name", "keyword", "status", "reason")}
                              for g in gaps[:10]])


# --------------------------------------------------------------------------- verification

ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
NUMBER = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")
TOKEN = re.compile(r"[\w.,\-]*\d[\w.,\-]*")
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
         r"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b\.?")
DAY = r"\d{1,2}(?:st|nd|rd|th)?"
SPAN = r"\s*(?:[–-]|to)\s*"
MONTH_DAY = re.compile(
    rf"\b(?P<m1>{MONTH})\s+(?P<d1>{DAY})(?:{SPAN}(?P<d2>{DAY}))?\b(?:,?\s+\d{{4}})?"
    rf"|\b(?P<d3>{DAY})(?:{SPAN}(?P<d4>{DAY}))?\s+(?P<m2>{MONTH})(?:,?\s+\d{{4}})?", re.IGNORECASE)


def evidence_values(sources, results):
    values, dates = set(), set()
    for source in sources:
        dates.update(ISO_DATE.findall(source))
        values.update(float(n.replace(",", "")) for n in NUMBER.findall(ISO_DATE.sub(" ", source)))

    def lengths(value):
        if isinstance(value, list):
            values.add(float(len(value)))
            for item in value:
                lengths(item)
        elif isinstance(value, dict):
            for item in value.values():
                lengths(item)
    lengths(results)
    dates = {date.fromisoformat(d) for d in dates}
    values.update(float(d.year) for d in dates)  # "in 2026"; days stay out so they can't vouch for metrics
    return values, dates


def supported(raw, values):
    number = float(raw.replace(",", ""))
    decimals = len(raw.split(".")[1]) if "." in raw else 0
    tolerance = 0.5 * 10 ** -decimals + 1e-9
    return any(abs(abs(v) - number) <= tolerance for v in values)


def unsupported_numbers(text, sources, results=()):
    """Numbers in the answer that no source supports (rounding allowed, sign ignored)."""
    blob = "\n".join(sources).lower()
    values, dates = evidence_values(sources, results)
    bad = []

    def iso(match):
        if match.group().lower() not in blob:
            bad.append(match.group())
        return " "

    def month_day(match):
        month = MONTHS.index((match["m1"] or match["m2"]).lower()[:3]) + 1
        days = [int(re.match(r"\d+", d).group()) for d in (match["d1"], match["d2"], match["d3"], match["d4"]) if d]
        years = {d.year for d in dates}
        try:  # any day inside the dates the evidence spans is fine; dates are not metrics
            ok = bool(dates) and all(any(min(dates) <= date(y, month, day) <= max(dates) for y in years) for day in days)
        except ValueError:
            ok = False
        if not ok:
            bad.append(match.group())
        return " "
    work = MONTH_DAY.sub(month_day, ISO_DATE.sub(iso, text))
    for match in TOKEN.finditer(work):
        token = match.group().strip(".,-")
        if re.search(r"[A-Za-z]", token) and token.lower() in blob:
            continue  # store IDs, product sizes and other literal names copied from the data
        bad.extend(n for n in NUMBER.findall(token) if not supported(n, values))
    return list(dict.fromkeys(bad))


# --------------------------------------------------------------------------- conversation

SYSTEM = """You answer a Peakfuel brand manager's questions about quick-commerce search visibility and stock.
Use the tools for every fact. Rules:
- Every number you write must appear in a tool result. Do not calculate new numbers (no sums, averages, ratios or differences of your own). Changes are given as change_pp in percentage points; write them as "pp".
- Percentages to one decimal place. Write numbers in full, without k or M abbreviations.
- Keep organic (earned) and sponsored (paid) share separate and never add them. Overall share counts every first-screen slot (positions 1-8). Lead with organic share when discussing visibility.
- State the dates the answer covers and the measurement coverage (trusted of expected searches). If coverage is below 100%, say part was not measured. null means not measured: say so, never call it 0.
- Describe observed changes, not causes. You may point to evidence worth checking (a competitor gaining share, lower sponsored share, out-of-stock days), and say it does not prove the cause.
- The data is search positions and observed stock only. There are no sales, revenue, impressions, ad spend or units. Say so if asked.
- If the question is outside the collected dates, or names an unknown store or keyword, say what is available.
- "This week" means the 7 days ending on latest_measured_date; "last week" the 7 days before that; "yesterday" means latest_measured_date. Tools use the dashboard selection for any filter you leave out; pass "all" to remove a filter.
- Ask a short clarifying question only if no reasonable reading of the question can be answered.
- Style: one-sentence answer first, then one line per result starting with "- " if there are several, then one line on coverage. No headings, bold or tables. Under 150 words.

Context:
"""


def ask(question, scope, history=None, model=gemini, report=build_analytics_report):
    if model is gemini and not os.environ.get("GEMINI_API_KEY"):
        raise RuntimeError("Set GEMINI_API_KEY on the dashboard API server to enable Gemini.")
    tools = Toolbox(scope, report)
    system = SYSTEM + json.dumps(tools.context(), ensure_ascii=False)
    contents = [{"role": "model" if turn.get("role") == "assistant" else "user",
                 "parts": [{"text": str(turn.get("text", ""))[:4000]}]}
                for turn in (history or [])[-MAX_HISTORY:] if turn.get("text")]
    contents.append({"role": "user", "parts": [{"text": question}]})
    sources = [system, question] + [t["parts"][0]["text"] for t in contents if t["role"] == "user"]
    calls, rewritten = [], False
    for _ in range(MAX_MODEL_CALLS):
        content = model(system, contents, TOOL_DECLARATIONS)
        parts = content.get("parts") or []
        contents.append({"role": "model", "parts": parts})
        function_calls = [part["functionCall"] for part in parts if "functionCall" in part]
        if function_calls:
            responses = []
            for call in function_calls:
                try:
                    result = tools.run(call["name"], call.get("args"))
                except ToolError as exc:
                    result = {"error": str(exc)}
                calls.append(dict(tool=call["name"], args=call.get("args") or {}, result=result))
                responses.append({"functionResponse": {"name": call["name"], "response": result}})
            contents.append({"role": "user", "parts": responses})
            continue
        text = "".join(part.get("text", "") for part in parts if not part.get("thought")).strip()
        if not text:
            raise AssistantError("The model returned an empty answer. Try rephrasing the question.")
        results = [c["result"] for c in calls]
        bad = unsupported_numbers(text, sources + [json.dumps(r, ensure_ascii=False) for r in results], results)
        if bad and not rewritten:
            rewritten = True
            contents.append({"role": "user", "parts": [{"text":
                "Automatic check: these numbers do not appear in any tool result: " + ", ".join(bad)
                + ". Rewrite the answer using only numbers from the tool results (rounding is fine), "
                  "or call a tool to get them. Do not mention this check."}]})
            continue
        return dict(text=text, verified=not bad, unverified=bad,
                    tool_calls=[dict(tool=c["tool"], args=c["args"]) for c in calls],
                    evidence=[f"{c['tool']}({json.dumps(c['args'], ensure_ascii=False)})\n"
                              f"{json.dumps(c['result'], ensure_ascii=False, indent=1)}" for c in calls])
    raise AssistantError("The assistant could not finish that question. Try asking about one metric.")
