import { ArrowUpDown, ChevronRight } from "lucide-react";
import { useState } from "react";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { byKeyword, byStore, fmtPct, type BreakdownRow } from "@/lib/analytics";
import { useDashboard } from "./dashboard-context";
import { Delta, Pill, TableWrap, td, th } from "./primitives";

type SortKey = "priority" | "organic" | "delta" | "sponsored" | "monthly" | "label";

export function BreakdownTable() {
  const { data, scope, openDrawer } = useDashboard();
  const [tab, setTab] = useState<"keyword" | "store">("keyword");
  const [sort, setSort] = useState<{ key: SortKey; desc: boolean }>({ key: "priority", desc: true });
  const rows = (tab === "keyword" ? byKeyword(data, scope) : byStore(data, scope)).slice().sort((a, b) => {
    const av = a[sort.key] as number | string | null;
    const bv = b[sort.key] as number | string | null;
    const c = typeof av === "string" ? av.localeCompare(String(bv)) : (av ?? -Infinity) - ((bv as number | null) ?? -Infinity);
    return sort.desc ? -c : c;
  });
  const Head = ({ k, children }: { k: SortKey; children: string }) => (
    <th className={th} aria-sort={sort.key === k ? (sort.desc ? "descending" : "ascending") : "none"}>
      <button onClick={() => setSort({ key: k, desc: sort.key === k ? !sort.desc : true })} className="inline-flex items-center gap-1 uppercase hover:text-foreground">
        {children} <ArrowUpDown className="size-3" />
      </button>
    </th>
  );
  return (
    <div>
      <Tabs value={tab} onValueChange={(v) => setTab(v as "keyword" | "store")} className="mb-3">
        <TabsList><TabsTrigger value="keyword">By keyword</TabsTrigger><TabsTrigger value="store">By store</TabsTrigger></TabsList>
      </Tabs>
      <TableWrap>
        <table className="w-full min-w-[820px]">
          <thead className="border-b">
            <tr>
              <Head k="label">{tab === "keyword" ? "Keyword" : "Store"}</Head>
              {tab === "keyword" && <Head k="monthly">Monthly searches</Head>}
              <Head k="organic">Organic share</Head>
              <Head k="delta">Change</Head>
              <Head k="sponsored">Sponsored share</Head>
              <th className={th}>Leading competitor</th>
              <th className={th}>Coverage</th>
              <Head k="priority">Lost exposure index</Head>
              <th className={th}><span className="sr-only">Open</span></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r: BreakdownRow) => (
              <tr key={r.id} onClick={() => openDrawer({ type: tab, id: r.id })} className="cursor-pointer border-b last:border-0 hover:bg-muted/60">
                <td className={td}><span className="font-medium">{r.label}</span>{r.sub && <span className="block text-xs text-muted-foreground">{r.sub}</span>}</td>
                {tab === "keyword" && <td className={`${td} tabular-nums`}>{r.monthly?.toLocaleString("en-IN")}</td>}
                <td className={`${td} tabular-nums`}>{fmtPct(r.organic)}</td>
                <td className={td}><Delta value={r.delta} favourable="up" /></td>
                <td className={`${td} tabular-nums`}>{fmtPct(r.sponsored)}</td>
                <td className={`${td} text-muted-foreground`}>{r.leader}</td>
                <td className={td}>
                  <span className="tabular-nums">{r.cov.trusted}/{r.cov.expected}</span>
                  <span className="block text-xs text-muted-foreground">{r.retained} pairs compared</span>
                  {r.cov.pct !== null && r.cov.pct < 85 && <Pill tone="warning">Low coverage</Pill>}
                </td>
                <td className={`${td} tabular-nums`}>{r.priority === null ? "—" : r.priority.toFixed(1)}</td>
                <td className={td}>
                  <button aria-label={`Investigate ${r.label}`} onClick={(e) => { e.stopPropagation(); openDrawer({ type: tab, id: r.id }); }} className="rounded p-1 hover:bg-muted">
                    <ChevronRight className="size-4" />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableWrap>
      <p className="mt-3 text-xs text-muted-foreground">Lost exposure index = drop in Peakfuel's weighted organic first-screen slots across matched pairs (÷1,000). A relative index, not impressions or sales.</p>
    </div>
  );
}
