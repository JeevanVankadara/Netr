import { fmtDate, stockIssues, stockKeys } from "@/lib/analytics";
import { useDashboard } from "./dashboard-context";
import { EmptyNote, Pill, TableWrap, td, th } from "./primitives";

export function StockTable() {
  const { data, scope, openDrawer } = useDashboard();
  const issues = stockIssues(stockKeys(data, scope));
  if (!issues.length) return <EmptyNote>No out-of-stock or conflicting observations for Peakfuel in this scope.</EmptyNote>;
  return (
    <TableWrap>
      <table className="w-full min-w-[640px]">
        <thead className="border-b">
          <tr><th className={th}>Product</th><th className={th}>Store</th><th className={th}>Last observed OOS</th><th className={th}>OOS days</th><th className={th}>Related keywords</th><th className={th}>Details</th></tr>
        </thead>
        <tbody>
          {issues.slice(0, 8).map((i) => {
            const s = data.stores.find((x) => x.id === i.storeId);
            return (
              <tr key={`${i.productId}-${i.storeId}`} className="border-b last:border-0">
                <td className={td}><span className="line-clamp-2 font-medium">{i.title}</span><span className="text-xs text-muted-foreground">{i.productId}</span></td>
                <td className={td}>{s?.name}<span className="block text-xs text-muted-foreground">{s?.city}</span></td>
                <td className={td}>{i.lastDay >= 0 ? fmtDate(data.dates[i.lastDay]) : "—"}</td>
                <td className={td}><span className="tabular-nums">{i.days}</span>{i.conflicts > 0 && <span className="ml-2"><Pill tone="warning">{i.conflicts} conflicting</Pill></span>}</td>
                <td className={`${td} text-xs text-muted-foreground`}>{i.keywords.map((k) => data.keywords.find((x) => x.id === k)?.term).join(", ")}</td>
                <td className={td}><button onClick={() => openDrawer({ type: "product", id: i.productId })} className="text-sm font-medium text-primary hover:underline">View</button></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </TableWrap>
  );
}
