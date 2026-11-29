import { ArrowDownRight, ArrowUpRight, Info, Minus } from "lucide-react";
import type { ReactNode } from "react";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import { fmtPp } from "@/lib/analytics";
import { cn } from "@/lib/utils";

export function Panel({ title, subtitle, info, actions, children, className }: { title: string; subtitle?: string; info?: string; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cn("min-w-0 rounded-xl border bg-card p-5 shadow-(--shadow-card)", className)}>
      <header className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="flex items-center gap-1.5 font-display text-base font-semibold text-card-foreground">
            {title}
            {info && <InfoTip text={info} />}
          </h2>
          {subtitle && <p className="mt-0.5 text-sm text-muted-foreground">{subtitle}</p>}
        </div>
        {actions}
      </header>
      {children}
    </section>
  );
}

export function InfoTip({ text }: { text: string }) {
  return (
    <TooltipProvider delayDuration={150}>
      <Tooltip>
        <TooltipTrigger aria-label="Definition" className="rounded-full text-muted-foreground hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring">
          <Info className="size-3.5" />
        </TooltipTrigger>
        <TooltipContent className="max-w-xs text-xs leading-relaxed">{text}</TooltipContent>
      </Tooltip>
    </TooltipProvider>
  );
}

/** Change in percentage points. `favourable` says whether a rise is good; omit for neutral metrics. */
export function Delta({ value, favourable, className }: { value: number | null; favourable?: "up" | "down"; className?: string }) {
  if (value === null) return <span className={cn("text-xs text-muted-foreground", className)}>Comparison unavailable</span>;
  const dir = Math.abs(value) < 0.05 ? 0 : value > 0 ? 1 : -1;
  const tone = !favourable || dir === 0 ? "text-muted-foreground" : (dir === 1) === (favourable === "up") ? "text-positive" : "text-negative";
  const Icon = dir === 1 ? ArrowUpRight : dir === -1 ? ArrowDownRight : Minus;
  return (
    <span className={cn("inline-flex items-center gap-0.5 text-sm font-medium tabular-nums", tone, className)}>
      <Icon className="size-3.5" aria-hidden />
      {fmtPp(value)}
    </span>
  );
}

export function Pill({ tone = "muted", children }: { tone?: "muted" | "warning" | "negative" | "positive" | "primary"; children: ReactNode }) {
  const map = {
    muted: "bg-muted text-muted-foreground",
    warning: "bg-warning/15 text-warning-foreground",
    negative: "bg-negative/12 text-negative",
    positive: "bg-positive/12 text-positive",
    primary: "bg-primary/12 text-primary",
  } as const;
  return <span className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap", map[tone])}>{children}</span>;
}

export function Segmented<T extends string>({ value, options, onChange, label }: { value: T; options: { value: T; label: string }[]; onChange: (v: T) => void; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-lg bg-muted p-0.5">
      {options.map((o) => (
        <button
          key={o.value}
          role="radio"
          aria-checked={value === o.value}
          onClick={() => onChange(o.value)}
          className={cn(
            "rounded-md px-2.5 py-1 text-xs font-medium transition-colors focus-visible:outline-2 focus-visible:outline-ring",
            value === o.value ? "bg-card text-foreground shadow-xs" : "text-muted-foreground hover:text-foreground",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function TableWrap({ children }: { children: ReactNode }) {
  return <div className="-mx-5 overflow-x-auto px-5">{children}</div>;
}
export const th = "px-3 py-2 text-left text-xs font-medium uppercase tracking-wide text-muted-foreground whitespace-nowrap";
export const td = "px-3 py-2.5 text-sm align-top";

export function EmptyNote({ children }: { children: ReactNode }) {
  return <p className="rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">{children}</p>;
}
