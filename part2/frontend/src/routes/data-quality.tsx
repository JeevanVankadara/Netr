import { createFileRoute } from "@tanstack/react-router";
import { useState } from "react";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { useDashboard } from "@/components/dashboard/dashboard-context";
import { Panel, Pill, Segmented, TableWrap, td, th } from "@/components/dashboard/primitives";
import { ALL, coverage, fmtDate, fmtPct, scopedJobs } from "@/lib/analytics";
import type { Issue, Job } from "@/lib/sample-data";

export const Route = createFileRoute("/data-quality")({
  head: () => ({
    meta: [
      { title: "Data quality · Peakfuel Search Performance" },
      { name: "description", content: "Coverage and collection failures behind the Peakfuel dashboard." },
      { property: "og:title", content: "Data quality · Peakfuel Search Performance" },
      { property: "og:description", content: "Coverage and collection failures behind the Peakfuel dashboard." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  component: DataQuality,
});

function CoverageBars({ groups }: { groups: { label: string; jobs: Job[] }[] }) {
  return (
    <ul className="space-y-2.5">
      {groups.map((g) => {
        const c = coverage(g.jobs);
        return (
          <li key={g.label} className="grid grid-cols-[minmax(0,7rem)_1fr_auto] items-center gap-3 text-sm">
            <span className="truncate">{g.label}</span>
            <span className="h-2 overflow-hidden rounded-full bg-muted"><span className="block h-full rounded-full bg-primary" style={{ width: `${c.pct ?? 0}%` }} /></span>
            <span className="text-xs tabular-nums text-muted-foreground">{c.trusted}/{c.expected} · {fmtPct(c.pct)}</span>
          </li>
        );
      })}
    </ul>
  );
}

function DataQuality() {
  const { data, scope } = useDashboard();
  const [dim, setDim] = useState<"date" | "city" | "store" | "keyword">("date");
  const [status, setStatus] = useState<"all" | "open" | "resolved">("all");
  const [open, setOpen] = useState<Issue | null>(null);
  const jobs = scopedJobs(data, scope);
  const cov = coverage(jobs);
  const count = (f: (j: Job) => boolean) => jobs.filter(f).length;
  const stats = [
    ["Expected", jobs.length],
    ["Trusted completed", cov.trusted],
    ["Pending", count((j) => j.status === "pending")],
    ["Incomplete", count((j) => j.status === "incomplete")],
    ["Failed", count((j) => j.status === "failed")],
    ["Excluded (blocking issue)", count((j) => j.status === "completed" && j.blocked)],
    ["Valid empty", cov.empty],
  ] as const;
  const cityOf = (id: string) => data.stores.find((s) => s.id === id)?.city;
  const groups =
    dim === "date"
      ? Array.from({ length: scope.end - scope.start + 1 }, (_, i) => scope.start + i).map((d) => ({ label: fmtDate(data.dates[d]), jobs: jobs.filter((j) => j.day === d) }))
      : dim === "city"
        ? [...new Set(data.stores.map((s) => s.city))].map((c) => ({ label: c, jobs: jobs.filter((j) => cityOf(j.storeId) === c) }))
        : dim === "store"
          ? data.stores.map((s) => ({ label: s.name, jobs: jobs.filter((j) => j.storeId === s.id) }))
          : data.keywords.map((k) => ({ label: k.term, jobs: jobs.filter((j) => j.keywordId === k.id) }));
  const issues = data.issues.filter(
    (i) =>
      i.day >= scope.start && i.day <= scope.end &&
      (scope.city === ALL || cityOf(i.storeId) === scope.city) &&
      (scope.storeId === ALL || i.storeId === scope.storeId) &&
      (scope.keywordId === ALL || i.keywordId === scope.keywordId) &&
      (status === "all" || (status === "open") !== i.resolved),
  );
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
        {stats.map(([k, v]) => (
          <div key={k} className="rounded-xl border bg-card p-4"><p className="text-xs text-muted-foreground">{k}</p><p className="mt-1 font-display text-2xl font-semibold tabular-nums">{v}</p></div>
        ))}
      </div>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Panel className="lg:col-span-2" title="Coverage breakdown" subtitle="Trusted completed ÷ expected searches" actions={<Segmented label="Group by" value={dim} onChange={setDim} options={[{ value: "date", label: "Date" }, { value: "city", label: "City" }, { value: "store", label: "Store" }, { value: "keyword", label: "Keyword" }]} />}>
          <CoverageBars groups={groups} />
        </Panel>
        <Panel title="Latest collection" subtitle={`${data.run.id}`}>
          <dl className="space-y-3 text-sm">
            <div className="flex justify-between gap-2"><dt className="text-muted-foreground">Status</dt><dd><Pill tone="warning">{data.run.status}</Pill></dd></div>
            <div className="flex justify-between gap-2"><dt className="text-muted-foreground">Requested range</dt><dd>{data.dates[0]} – {data.dates[data.dates.length - 1]}</dd></div>
            <div className="flex justify-between gap-2"><dt className="text-muted-foreground">Collected at</dt><dd>{new Date(data.run.collectedAt).toLocaleString()}</dd></div>
            <div className="flex justify-between gap-2"><dt className="text-muted-foreground">Open issues</dt><dd>{data.issues.filter((i) => !i.resolved).length}</dd></div>
            <div className="flex justify-between gap-2"><dt className="text-muted-foreground">Resolved retries</dt><dd>{data.issues.filter((i) => i.resolved).length}</dd></div>
          </dl>
        </Panel>
      </div>
      <Panel title="Collection issues" subtitle="Resolved retries are history, not current gaps" actions={<Segmented label="Status" value={status} onChange={setStatus} options={[{ value: "all", label: "All" }, { value: "open", label: "Unresolved" }, { value: "resolved", label: "Resolved" }]} />}>
        <TableWrap>
          <table className="w-full min-w-[900px]">
            <thead className="border-b"><tr>{["Date", "Store", "Keyword", "Page", "Attempt", "HTTP", "Issue", "Explanation", "State", ""].map((h) => <th key={h} className={th}>{h}</th>)}</tr></thead>
            <tbody>
              {issues.map((i) => (
                <tr key={i.id} className="border-b last:border-0">
                  <td className={td}>{fmtDate(data.dates[i.day])}</td>
                  <td className={td}>{data.stores.find((s) => s.id === i.storeId)?.name}{i.returnedStore && <span className="block text-xs text-negative">returned {i.returnedStore}</span>}</td>
                  <td className={td}>{data.keywords.find((k) => k.id === i.keywordId)?.term}</td>
                  <td className={`${td} tabular-nums`}>{i.page}</td>
                  <td className={`${td} tabular-nums`}>{i.attempt}</td>
                  <td className={`${td} tabular-nums`}>{i.http ?? "—"}</td>
                  <td className={td}><code className="text-xs">{i.code}</code></td>
                  <td className={`${td} text-muted-foreground`}>{i.explanation}</td>
                  <td className={td}>{i.resolved ? <Pill tone="positive">✓ Resolved</Pill> : <Pill tone="negative">● Unresolved</Pill>}</td>
                  <td className={td}><button onClick={() => setOpen(i)} className="text-sm font-medium text-primary hover:underline">Request</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableWrap>
      </Panel>
      <Dialog open={!!open} onOpenChange={(o) => !o && setOpen(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Request details · {open?.code}</DialogTitle>
            <DialogDescription>Attempt {open?.attempt} · page {open?.page} · {open?.timingMs} ms</DialogDescription>
          </DialogHeader>
          <pre className="max-h-72 overflow-auto rounded-lg bg-muted p-3 text-xs whitespace-pre-wrap">{open?.raw}</pre>
        </DialogContent>
      </Dialog>
    </div>
  );
}
