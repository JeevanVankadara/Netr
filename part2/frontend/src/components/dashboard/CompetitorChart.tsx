import { useState } from "react";
import { competitors, fmtPct, type Kind } from "@/lib/analytics";
import { FOCUS } from "@/lib/sample-data";
import { cn } from "@/lib/utils";
import { useDashboard } from "./dashboard-context";
import { Delta, Segmented } from "./primitives";

export function CompetitorChart() {
  const { data, scope, openDrawer } = useDashboard();
  const [kind, setKind] = useState<Kind>("overall");
  const rows = competitors(data, scope, kind);
  const max = Math.max(1, ...rows.map((r) => r.value ?? 0));
  return (
    <div>
      <Segmented label="Metric" value={kind} onChange={setKind} options={[{ value: "overall", label: "Overall" }, { value: "organic", label: "Organic" }, { value: "sponsored", label: "Sponsored" }]} />
      <ul className="mt-4 space-y-3">
        {rows.map((r) => {
          const focus = r.brand === FOCUS;
          return (
            <li key={r.brand}>
              <button onClick={() => openDrawer({ type: "competitor", id: r.brand })} className="w-full rounded-md p-1 text-left hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring">
                <div className="flex items-baseline justify-between gap-2 text-sm">
                  <span className={cn("truncate", focus ? "font-semibold text-primary" : "text-foreground")}>{r.brand}{focus && " (you)"}</span>
                  <span className="flex shrink-0 items-baseline gap-2 tabular-nums">
                    <span className="font-medium">{fmtPct(r.value)}</span>
                    <Delta value={r.delta} className="text-xs" />
                  </span>
                </div>
                <div className="mt-1 h-2 overflow-hidden rounded-full bg-muted">
                  <div className={cn("h-full rounded-full", focus ? "bg-primary" : "bg-muted-foreground/40")} style={{ width: `${((r.value ?? 0) / max) * 100}%` }} />
                </div>
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
