import { fmtDate, isTrusted } from "@/lib/analytics";
import type { Job } from "@/lib/sample-data";
import { useDashboard } from "./dashboard-context";
import { Pill, TableWrap, td, th } from "./primitives";

/** Supporting observations shared by every drawer. */
export function EvidenceTable({ jobs, filter, limit = 25 }: { jobs: Job[]; filter?: (brand: string, productId: string) => boolean; limit?: number }) {
  const { data } = useDashboard();
  const rows = jobs
    .filter(isTrusted)
    .flatMap((j) => j.results.filter((r) => r.position <= 8 && (!filter || filter(r.brand, r.productId))).map((r) => ({ j, r })))
    .sort((a, b) => b.j.day - a.j.day || a.r.position - b.r.position)
    .slice(0, limit);
  return (
    <TableWrap>
      <table className="w-full min-w-[640px]">
        <thead className="border-b"><tr>{["Date", "Store", "Keyword", "Pos", "Brand", "Type", "Stock", "Price", "Collected"].map((h) => <th key={h} className={th}>{h}</th>)}</tr></thead>
        <tbody>
          {rows.map(({ j, r }) => (
            <tr key={`${j.id}-${r.position}`} className="border-b last:border-0 text-xs">
              <td className={td}>{fmtDate(data.dates[j.day])}</td>
              <td className={td}>{data.stores.find((s) => s.id === j.storeId)?.name}</td>
              <td className={td}>{data.keywords.find((k) => k.id === j.keywordId)?.term}</td>
              <td className={`${td} tabular-nums`}>{r.position}</td>
              <td className={td}>{r.brand}</td>
              <td className={td}>{r.sponsored ? <Pill tone="primary">Sponsored</Pill> : "Organic"}</td>
              <td className={td}>{r.inStock ? "In stock" : <Pill tone="negative">Out of stock</Pill>}</td>
              <td className={`${td} tabular-nums`}>₹{r.price}</td>
              <td className={`${td} text-muted-foreground`}>{new Date(j.collectedAt).toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata" })} IST</td>
            </tr>
          ))}
        </tbody>
      </table>
    </TableWrap>
  );
}
