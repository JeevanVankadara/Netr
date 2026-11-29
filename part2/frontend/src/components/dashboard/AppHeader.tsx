import { Link } from "@tanstack/react-router";
import { coverage, fmtDate, fmtPct, fmtRange, isTrusted, scopedJobs } from "@/lib/analytics";
import { useDashboard } from "./dashboard-context";
import { Pill } from "./primitives";

export function AppHeader() {
  const { data, scope } = useDashboard();
  const jobs = scopedJobs(data, scope);
  const cov = coverage(jobs);
  const lastTrusted = Math.max(-1, ...jobs.filter(isTrusted).map((j) => j.day));
  const nav = "rounded-md px-3 py-1.5 text-sm font-medium text-muted-foreground hover:text-foreground data-[status=active]:bg-primary/10 data-[status=active]:text-primary";
  return (
    <header className="border-b bg-card">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-4 sm:px-6">
        <div className="flex min-w-0 items-center gap-3">
          <div className="grid size-9 shrink-0 place-items-center rounded-lg bg-primary font-display text-lg font-bold text-primary-foreground">P</div>
          <div className="min-w-0">
            <h1 className="truncate font-display text-lg font-semibold">Peakfuel · Search Performance</h1>
            <p className="text-xs text-muted-foreground">
              {fmtRange(data, scope.start, scope.end)} · Data through {lastTrusted >= 0 ? fmtDate(data.dates[lastTrusted]) : "no trusted measurements yet"} · Collected {new Date(data.run.collectedAt).toLocaleString()}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          
          <Pill tone="muted">{data.run.id} · {data.run.status}</Pill>
          <Pill tone={cov.pct !== null && cov.pct < 90 ? "warning" : "positive"}>
            Coverage {fmtPct(cov.pct)} ({cov.trusted}/{cov.expected})
          </Pill>
        </div>
      </div>
      <nav className="mx-auto flex max-w-7xl gap-1 px-4 pb-2 sm:px-6" aria-label="Main">
        <Link to="/" className={nav} activeOptions={{ exact: true }}>Overview</Link>
        <Link to="/data-quality" className={nav}>Data quality</Link>
      </nav>
    </header>
  );
}
