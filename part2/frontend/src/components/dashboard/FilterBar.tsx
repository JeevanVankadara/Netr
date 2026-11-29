import { RotateCcw } from "lucide-react";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ALL, fmtRange } from "@/lib/analytics";
import { useDashboard } from "./dashboard-context";

function Field({ label, value, onChange, options, wide }: { wide?: boolean; label: string; value: string; onChange: (v: string) => void; options: { value: string; label: string }[] }) {
  const id = `f-${label.replace(/\s/g, "")}`;
  return (
    <div className="flex min-w-36 flex-1 flex-col gap-1 sm:flex-none">
      <label htmlFor={id} className="text-xs font-medium text-muted-foreground">{label}</label>
      <Select value={value} onValueChange={onChange}>
        <SelectTrigger id={id} className={wide ? "h-9 bg-card sm:w-64" : "h-9 bg-card sm:w-48"}><SelectValue /></SelectTrigger>
        <SelectContent>
          {options.map((o) => <SelectItem key={o.value} value={o.value}>{o.label}</SelectItem>)}
        </SelectContent>
      </Select>
    </div>
  );
}

export function FilterBar() {
  const { data, scope, setScope, reset } = useDashboard();
  const n = data.dates.length;
  const ranges = [
    [Math.max(0, n - 7), n - 1, "Latest 7 days"],
    [0, Math.min(6, n - 1), "First 7 days"],
    [0, n - 1, "Full collection"],
    [Math.max(0, n - 3), n - 1, "Latest 3 days"],
  ] as const;
  const cities = [...new Set(data.stores.map((s) => s.city))];
  const stores = data.stores.filter((s) => scope.city === ALL || s.city === scope.city);
  return (
    <div className="border-b bg-background/80 backdrop-blur">
      <div className="mx-auto flex max-w-7xl flex-wrap items-end gap-3 px-4 py-3 sm:px-6">
        <Field
          wide
          label="Date range"
          value={`${scope.start}-${scope.end}`}
          onChange={(v) => {
            const [a, b] = v.split("-").map(Number);
            setScope({ ...scope, start: a ?? 0, end: b ?? n - 1 });
          }}
          options={ranges.map(([a, b, l]) => ({ value: `${a}-${b}`, label: `${l} (${fmtRange(data, a, b)})` }))}
        />
        <Field label="City" value={scope.city} onChange={(city) => setScope({ ...scope, city, storeId: ALL })} options={[{ value: ALL, label: "All cities" }, ...cities.map((c) => ({ value: c, label: c }))]} />
        <Field label="Store" value={scope.storeId} onChange={(storeId) => setScope({ ...scope, storeId })} options={[{ value: ALL, label: "All stores" }, ...stores.map((s) => ({ value: s.id, label: `${s.name}, ${s.city}` }))]} />
        <Field label="Keyword" value={scope.keywordId} onChange={(keywordId) => setScope({ ...scope, keywordId })} options={[{ value: ALL, label: "All keywords" }, ...data.keywords.map((k) => ({ value: k.id, label: k.term }))]} />
        <button onClick={reset} className="inline-flex h-9 items-center gap-1.5 rounded-md px-3 text-sm font-medium text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring">
          <RotateCcw className="size-3.5" /> Reset filters
        </button>
      </div>
    </div>
  );
}
