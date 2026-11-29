import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { compare, coverage, fmtPct, fmtRange, scopedJobs, stockAvailability, stockKeys, trend, type Kind } from "@/lib/analytics";
import { FOCUS, type Job } from "@/lib/sample-data";
import { useDashboard } from "./dashboard-context";
import { EvidenceTable } from "./EvidenceTable";
import { Delta } from "./primitives";
import { TrendChart } from "./TrendChart";

function Stat({ label, value, children }: { label: string; value: string; children?: React.ReactNode }) {
  return (
    <div className="rounded-lg border p-3">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="mt-1 font-display text-xl font-semibold tabular-nums">{value}</p>
      {children}
    </div>
  );
}

export function DetailDrawer() {
  const { data, scope, drawer, openDrawer } = useDashboard();
  if (!drawer) return <Sheet open={false} />;
  let title = "";
  let sub = "";
  let extra: (j: Job) => boolean = () => true;
  let brand = FOCUS;
  let filter: ((b: string, p: string) => boolean) | undefined;
  if (drawer.type === "keyword") {
    const k = data.keywords.find((x) => x.id === drawer.id);
    title = `Keyword: ${k?.term}`;
    sub = `${k?.monthly.toLocaleString("en-IN")} monthly searches`;
    extra = (j) => j.keywordId === drawer.id;
  } else if (drawer.type === "store") {
    const s = data.stores.find((x) => x.id === drawer.id);
    title = `Store: ${s?.name}`;
    sub = `${s?.city} · ${s?.id}`;
    extra = (j) => j.storeId === drawer.id;
  } else if (drawer.type === "competitor") {
    brand = drawer.id;
    title = `Brand: ${drawer.id}`;
    sub = drawer.id === FOCUS ? "Focus brand" : "Competitor, compared with Peakfuel";
    filter = (b) => b === drawer.id;
  } else {
    const p = data.products.find((x) => x.id === drawer.id);
    title = p?.title ?? drawer.id;
    sub = `Product ${drawer.id}`;
    filter = (_b, pid) => pid === drawer.id;
  }
  const jobs = scopedJobs(data, scope, extra);
  const cov = coverage(jobs);
  const kinds: Kind[] = ["overall", "organic", "sponsored"];
  const stock = stockAvailability(stockKeys(data, scope, extra).filter((k) => drawer.type !== "product" || k.productId === drawer.id));
  return (
    <Sheet open onOpenChange={(o) => !o && openDrawer(null)}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-2xl">
        <SheetHeader>
          <SheetTitle className="font-display pr-6">{title}</SheetTitle>
          <SheetDescription>{sub} · {fmtRange(data, scope.start, scope.end)} · coverage {cov.trusted}/{cov.expected}</SheetDescription>
        </SheetHeader>
        <div className="space-y-6 px-4 pb-8">
          {drawer.type !== "product" ? (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              {kinds.map((k) => {
                const c = compare(data, scope, brand, k, extra);
                return (
                  <Stat key={k} label={`${brand} ${k} share`} value={c.available ? fmtPct(c.cur.value) : "N/A"}>
                    <Delta value={c.available ? c.delta : null} {...(k === "sponsored" || brand !== FOCUS ? {} : { favourable: "up" as const })} className="text-xs" />
                    {c.available && <p className="text-[11px] text-muted-foreground">prev {fmtPct(c.prev.value)} · {c.retained}/{c.expected} pairs</p>}
                  </Stat>
                );
              })}
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <Stat label="Observed availability" value={fmtPct(stock.value)} />
              <Stat label="In-stock keys" value={String(stock.inStock)} />
              <Stat label="Out-of-stock keys" value={String(stock.outOfStock)} />
              <Stat label="Conflicting keys" value={String(stock.conflicts)} />
            </div>
          )}
          {drawer.type !== "product" && (
            <div>
              <h3 className="mb-2 text-sm font-semibold">Daily trend · {brand}</h3>
              <TrendChart points={trend(data, scope, brand, extra)} height={200} />
            </div>
          )}
          <div>
            <h3 className="mb-2 text-sm font-semibold">Supporting observations (first screen)</h3>
            <EvidenceTable jobs={jobs} {...(filter ? { filter } : {})} />
          </div>
        </div>
      </SheetContent>
    </Sheet>
  );
}
