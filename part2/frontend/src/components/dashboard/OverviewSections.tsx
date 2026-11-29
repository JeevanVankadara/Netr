import { Link } from "@tanstack/react-router";
import { AlertTriangle, ArrowRight, Sparkles } from "lucide-react";
import { coverage, fmtPct, scopedJobs } from "@/lib/analytics";
import { mainFinding, priorities } from "@/lib/insights";
import { cn } from "@/lib/utils";
import { useDashboard } from "./dashboard-context";
import { EmptyNote } from "./primitives";

export function FindingBanner() {
  const { data, scope, openDrawer } = useDashboard();
  const f = mainFinding(data, scope);
  return (
    <div className={cn("flex flex-wrap items-center justify-between gap-4 rounded-xl p-5", f.tone === "change" ? "bg-(image:--gradient-hero) text-primary-foreground" : "border border-warning/40 bg-warning/10")}>
      <div className="flex min-w-0 items-start gap-3">
        {f.tone === "change" ? <Sparkles className="mt-0.5 size-5 shrink-0" /> : <AlertTriangle className="mt-0.5 size-5 shrink-0 text-warning-foreground" />}
        <div className="min-w-0">
          <p className="text-xs font-medium uppercase tracking-wider opacity-80">Main finding</p>
          <p className="mt-1 font-display text-lg font-semibold leading-snug">{f.title}</p>
          <p className="mt-1 text-sm opacity-85">{f.detail}</p>
        </div>
      </div>
      {f.target && (
        <button onClick={() => openDrawer(f.target)} className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-card px-4 py-2 text-sm font-semibold text-foreground hover:opacity-90">
          View breakdown <ArrowRight className="size-4" />
        </button>
      )}
    </div>
  );
}

export function CoverageAlert() {
  const { data, scope } = useDashboard();
  const c = coverage(scopedJobs(data, scope));
  if (c.pct === null || c.pct >= 95) return null;
  return (
    <p className="flex items-center gap-2 rounded-lg border border-warning/40 bg-warning/10 px-4 py-2 text-sm">
      <AlertTriangle className="size-4 shrink-0 text-warning-foreground" />
      <span>Coverage is {fmtPct(c.pct)} ({c.expected - c.trusted} searches missing or untrusted). Results reflect measured searches only. <Link to="/data-quality" className="font-medium text-primary underline">Details</Link></span>
    </p>
  );
}

export function PriorityList() {
  const { data, scope, openDrawer } = useDashboard();
  const items = priorities(data, scope);
  if (!items.length) return <EmptyNote>No supported issues meet the investigation rules for this scope.</EmptyNote>;
  return (
    <ol className="space-y-3">
      {items.map((p, i) => (
        <li key={p.title} className="rounded-lg border p-3.5">
          <div className="flex gap-3">
            <span className="grid size-6 shrink-0 place-items-center rounded-full bg-accent text-xs font-bold text-accent-foreground">{i + 1}</span>
            <div className="min-w-0">
              <p className="text-sm font-semibold">{p.title}</p>
              <p className="text-xs text-muted-foreground">{p.scope}</p>
              <p className="mt-1 text-sm font-medium tabular-nums">{p.number}</p>
              {p.target && <button onClick={() => openDrawer(p.target)} className="mt-1 text-xs font-medium text-primary hover:underline">Investigate →</button>}
            </div>
          </div>
        </li>
      ))}
    </ol>
  );
}

export function CoverageSummary() {
  const { data, scope } = useDashboard();
  const c = coverage(scopedJobs(data, scope));
  const items = [
    ["Completed / expected", `${c.trusted} / ${c.expected}`],
    ["Coverage", fmtPct(c.pct)],
    ["Valid empty searches", String(c.empty)],
    ["Remaining gaps", String(c.expected - c.trusted)],
  ];
  return (
    <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border bg-card p-5">
      <dl className="flex flex-wrap gap-x-8 gap-y-3">
        {items.map(([k, v]) => (
          <div key={k}><dt className="text-xs text-muted-foreground">{k}</dt><dd className="font-display text-lg font-semibold tabular-nums">{v}</dd></div>
        ))}
      </dl>
      <Link to="/data-quality" className="inline-flex items-center gap-1.5 text-sm font-semibold text-primary hover:underline">View data quality <ArrowRight className="size-4" /></Link>
    </div>
  );
}
