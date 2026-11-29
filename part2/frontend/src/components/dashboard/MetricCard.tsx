import type { ReactNode } from "react";
import { InfoTip } from "./primitives";

export function MetricCard({ label, value, info, change, footer }: { label: string; value: string; info: string; change: ReactNode; footer: ReactNode }) {
  return (
    <div className="min-w-0 rounded-xl border bg-card p-5 shadow-(--shadow-card)">
      <p className="flex items-center gap-1.5 text-sm font-medium text-muted-foreground">
        {label}
        <InfoTip text={info} />
      </p>
      <p className="mt-2 font-display text-3xl font-semibold tracking-tight text-card-foreground tabular-nums">{value}</p>
      <div className="mt-1 min-h-5">{change}</div>
      <div className="mt-3 border-t pt-3 text-xs text-muted-foreground">{footer}</div>
    </div>
  );
}
