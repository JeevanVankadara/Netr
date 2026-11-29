import { createFileRoute } from "@tanstack/react-router";
import { compare, coverage, share, fmtPct, fmtRange, scopedJobs, stockAvailability, stockKeys, trend, type Kind } from "@/lib/analytics";
import { FOCUS } from "@/lib/sample-data";
import { BreakdownTable } from "@/components/dashboard/BreakdownTable";
import { CompetitorChart } from "@/components/dashboard/CompetitorChart";
import { useDashboard } from "@/components/dashboard/dashboard-context";
import { MetricCard } from "@/components/dashboard/MetricCard";
import { CoverageAlert, CoverageSummary, FindingBanner, PriorityList } from "@/components/dashboard/OverviewSections";
import { Delta, Panel } from "@/components/dashboard/primitives";
import { StockTable } from "@/components/dashboard/StockTable";
import { TrendChart } from "@/components/dashboard/TrendChart";

export const Route = createFileRoute("/")({
  head: () => ({
    meta: [
      { title: "Overview · Peakfuel Search Performance" },
      { name: "description", content: "Peakfuel visibility, competitors and stock on QuickShelf." },
      { property: "og:title", content: "Overview · Peakfuel Search Performance" },
      { property: "og:description", content: "Peakfuel visibility, competitors and stock on QuickShelf." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  component: Overview,
});

const CARDS: { kind: Kind; label: string; info: string }[] = [
  { kind: "overall", label: "Overall first-screen share", info: "Peakfuel's share of positions 1–8, weighted by keyword monthly searches. Trusted searches only." },
  { kind: "organic", label: "Organic first-screen share", info: "Share of organic slots within positions 1–8. Separate denominator from sponsored — never add them." },
  { kind: "sponsored", label: "Sponsored first-screen share", info: "Share of sponsored slots within positions 1–8. A rise is not automatically good or bad." },
];

function Overview() {
  const { data, scope } = useDashboard();
  const cov = coverage(scopedJobs(data, scope));
  const stock = stockAvailability(stockKeys(data, scope));
  const range = fmtRange(data, scope.start, scope.end);
  return (
    <div className="space-y-6">
      <CoverageAlert />
      <FindingBanner />
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {CARDS.map(({ kind, label, info }) => {
          const c = compare(data, scope, FOCUS, kind);
          const cur = scopedJobs(data, scope);
          return (
            <MetricCard
              key={kind}
              label={label}
              info={info}
              value={fmtPct(share(cur, FOCUS, kind).value)}
              change={<span className="flex flex-wrap items-baseline gap-1.5"><Delta value={c.available ? c.delta : null} {...(kind === "sponsored" ? {} : { favourable: "up" as const })} />{c.available && <span className="text-xs text-muted-foreground">vs {fmtRange(data, c.prevStart, c.prevEnd)}</span>}</span>}
              footer={<>{range} · coverage {cov.trusted}/{cov.expected}{c.available && ` · ${c.retained} pairs compared`}</>}
            />
          );
        })}
        <MetricCard
          label="Observed stock availability"
          info="In-stock ÷ consistently observed Peakfuel product/store/day keys. Not weighted. Not full inventory: absence from search isn't proof of out-of-stock."
          value={fmtPct(stock.value)}
          change={<span className="text-xs text-muted-foreground">{stock.outOfStock} out-of-stock keys</span>}
          footer={<>{stock.inStock + stock.outOfStock} consistent observations · {stock.conflicts} conflicting</>}
        />
      </div>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Panel className="lg:col-span-2" title="Visibility trend" subtitle={`Daily Peakfuel first-screen share · ${range}`} info="Shares reflect measured searches; daily coverage may vary.">
          <TrendChart points={trend(data, scope)} />
        </Panel>
        <Panel title="Competitor comparison" subtitle="Who gained or lost share" info="Same formulas with each brand as numerator. Click a brand for its breakdown.">
          <CompetitorChart />
        </Panel>
      </div>
      <Panel title="Where we lost ground" subtitle="Sorted by lost exposure on important keywords" info="Change compares matched store/keyword/day pairs trusted in both periods.">
        <BreakdownTable />
      </Panel>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Panel className="lg:col-span-2" title="Stock issues" subtitle="Observed out-of-stock Peakfuel products" info="Deduplicated by product × store × day. Old observations don't prove current unavailability.">
          <StockTable />
        </Panel>
        <Panel title="Priority investigations" subtitle="Up to three, rule-based">
          <PriorityList />
        </Panel>
      </div>
      <CoverageSummary />
    </div>
  );
}

