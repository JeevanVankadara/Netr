import { useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { fmtDate, fmtPct, type TrendPoint } from "@/lib/analytics";
import { Segmented } from "./primitives";

type Mode = "split" | "overall";

export function TrendChart({ points, height = 260 }: { points: TrendPoint[]; height?: number }) {
  const [mode, setMode] = useState<Mode>("split");
  const [table, setTable] = useState(false);
  const rows = points.map((p) => ({ ...p, label: fmtDate(p.date) }));
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <Segmented label="Series" value={mode} onChange={setMode} options={[{ value: "split", label: "Organic vs sponsored" }, { value: "overall", label: "Overall" }]} />
        <button onClick={() => setTable(!table)} className="text-xs font-medium text-primary underline-offset-2 hover:underline">
          {table ? "Show chart" : "Show as table"}
        </button>
      </div>
      {table ? (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead><tr className="text-left text-xs text-muted-foreground"><th className="py-1">Date</th><th>Organic</th><th>Sponsored</th><th>Overall</th><th>Coverage</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.day} className="border-t tabular-nums"><td className="py-1.5">{r.label}</td><td>{fmtPct(r.organic)}</td><td>{fmtPct(r.sponsored)}</td><td>{fmtPct(r.overall)}</td><td>{fmtPct(r.coverage)}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div style={{ height }} role="img" aria-label="Daily visibility share chart">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={rows} margin={{ top: 8, right: 8, bottom: 4, left: -8 }}>
              <CartesianGrid stroke="var(--border)" vertical={false} />
              <XAxis dataKey="label" tick={{ fontSize: 11, fill: "var(--muted-foreground)" }} tickLine={false} axisLine={false} />
              <YAxis unit="%" domain={[0, "auto"]} tick={{ fontSize: 11, fill: "var(--muted-foreground)" }} tickLine={false} axisLine={false} />
              <Tooltip
                contentStyle={{ background: "var(--popover)", border: "1px solid var(--border)", borderRadius: 8, fontSize: 12 }}
                formatter={(v: number, name: string) => [fmtPct(v), name]}
                labelFormatter={(l, p) => {
                  const d = p?.[0]?.payload as TrendPoint | undefined;
                  return d ? `${l} · ${d.organicSlots} organic / ${d.sponsoredSlots} sponsored slots · coverage ${fmtPct(d.coverage)}` : l;
                }}
              />
              <Line hide={mode !== "split"} name="Organic" dataKey="organic" stroke="var(--organic)" strokeWidth={2.5} dot={{ r: 3 }} connectNulls={false} isAnimationActive={false} />
              <Line hide={mode !== "split"} name="Sponsored" dataKey="sponsored" stroke="var(--sponsored)" strokeWidth={2.5} strokeDasharray="5 3" dot={{ r: 3 }} connectNulls={false} isAnimationActive={false} />
              <Line hide={mode !== "overall"} name="Overall" dataKey="overall" stroke="var(--primary)" strokeWidth={2.5} dot={{ r: 3 }} connectNulls={false} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
      <div className="mt-2 flex flex-wrap gap-4 text-xs text-muted-foreground">
        {mode === "split" ? (
          <>
            <span className="flex items-center gap-1.5"><span className="h-0.5 w-4 bg-organic" /> Organic</span>
            <span className="flex items-center gap-1.5"><span className="h-0.5 w-4 border-t-2 border-dashed border-sponsored" /> Sponsored</span>
          </>
        ) : (
          <span className="flex items-center gap-1.5"><span className="h-0.5 w-4 bg-primary" /> Overall</span>
        )}
        <span>Gaps mean no trusted measurement that day.</span>
      </div>
    </div>
  );
}
