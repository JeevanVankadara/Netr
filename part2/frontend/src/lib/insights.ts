import { ALL, byKeyword, byStore, competitors, compare, coverage, fmtPct, fmtPp, fmtRange, scopedJobs, stockAvailability, stockIssues, stockKeys, type Scope } from "./analytics";
import { FOCUS, type SampleData } from "./sample-data";

export type DrawerTarget = { type: "keyword" | "store" | "competitor" | "product"; id: string } | null;

export type Finding = { tone: "change" | "limit"; title: string; detail: string; target: DrawerTarget };

/** Rule: largest organic decline among keyword × city combos with ≥ 50% of pairs retained. */
export function mainFinding(data: SampleData, scope: Scope): Finding {
  const cities = [...new Set(data.stores.map((s) => s.city))].filter((c) => scope.city === ALL || c === scope.city);
  const kws = data.keywords.filter((k) => scope.keywordId === ALL || k.id === scope.keywordId);
  let best: { kw: string; kwId: string; city: string; delta: number; prevStart: number; prevEnd: number } | null = null;
  for (const city of cities)
    for (const k of kws) {
      const c = compare(data, { ...scope, city }, FOCUS, "organic", (j) => j.keywordId === k.id);
      if (!c.available || c.delta === null || c.retained < c.expected * 0.5) continue;
      if (!best || c.delta < best.delta) best = { kw: k.term, kwId: k.id, city, delta: c.delta, prevStart: c.prevStart, prevEnd: c.prevEnd };
    }
  if (!best) {
    return { tone: "limit", title: "No comparison available for this scope", detail: "The preceding period is outside the collection or too few searches were measured in both periods.", target: null };
  }
  const { kwId, city } = best;
  const comp = competitors(data, { ...scope, city }, "organic", (j) => j.keywordId === kwId)
    .filter((c) => c.brand !== FOCUS && c.delta !== null)
    .sort((a, b) => (b.delta ?? 0) - (a.delta ?? 0))[0];
  return {
    tone: "change",
    title: `Organic first-screen share fell most for "${best.kw}" in ${best.city} (${fmtPp(best.delta)})`,
    detail: `${fmtRange(data, scope.start, scope.end)} vs ${fmtRange(data, best.prevStart, best.prevEnd)}.${comp && (comp.delta ?? 0) > 0 ? ` ${comp.brand} gained ${fmtPp(comp.delta)} in the same measured searches — a coincident change, not proof of cause.` : ""}`,
    target: { type: "keyword", id: kwId },
  };
}

export type Priority = { title: string; scope: string; number: string; target: DrawerTarget };

/** Rules: organic loss ≤ −3 pp on a keyword; ≥ 2 observed out-of-stock days; sponsored up ≥ 3 pp while organic down. */
export function priorities(data: SampleData, scope: Scope): Priority[] {
  const out: Priority[] = [];
  const kw = byKeyword(data, scope).filter((r) => r.delta !== null && r.delta <= -3).sort((a, b) => (b.priority ?? 0) - (a.priority ?? 0))[0];
  const range = fmtRange(data, scope.start, scope.end);
  if (kw) out.push({ title: `Organic loss on "${kw.label}"`, scope: `${kw.monthly?.toLocaleString("en-IN")} monthly searches · ${range}`, number: `${fmtPp(kw.delta)} organic share`, target: { type: "keyword", id: kw.id } });
  const st = stockIssues(stockKeys(data, scope)).find((s) => s.days >= 2);
  if (st) {
    const store = data.stores.find((s) => s.id === st.storeId);
    out.push({ title: `Repeated out-of-stock: ${st.title}`, scope: `${store?.name}, ${store?.city} · ${range}`, number: `${st.days} observed out-of-stock days`, target: { type: "product", id: st.productId } });
  }
  const o = compare(data, scope, FOCUS, "organic");
  const s = compare(data, scope, FOCUS, "sponsored");
  if (o.available && s.available && o.delta !== null && s.delta !== null && s.delta >= 3 && o.delta < 0)
    out.push({ title: "Rising dependence on paid visibility", scope: `All selected searches · ${range}`, number: `Sponsored ${fmtPp(s.delta)}, organic ${fmtPp(o.delta)}`, target: null });
  return out.slice(0, 3);
}

export type Answer = { text: string; evidence: string[] };

/** Sample-mode assistant: routes questions to the same analytics the dashboard uses. */
export function answer(data: SampleData, scope: Scope, q: string): Answer {
  const t = q.toLowerCase();
  const range = fmtRange(data, scope.start, scope.end);
  const cov = coverage(scopedJobs(data, scope));
  const covLine = `Coverage: ${cov.trusted}/${cov.expected} searches (${fmtPct(cov.pct)}).`;
  if (/sales|revenue|units|inventory quantit|why|cause/.test(t))
    return { text: "This source can't answer that. It measures search placements and observed stock flags only — not sales, unit inventory or causes.", evidence: [] };
  const kw = data.keywords.find((k) => t.includes(k.term));
  if (kw) {
    const c = compare(data, scope, FOCUS, "organic", (j) => j.keywordId === kw.id);
    const s = compare(data, scope, FOCUS, "sponsored", (j) => j.keywordId === kw.id);
    if (!c.available) return { text: `Comparison unavailable for "${kw.term}": ${c.reason}`, evidence: [covLine] };
    return {
      text: `For "${kw.term}" (${range}), Peakfuel's organic first-screen share was ${fmtPct(c.cur.value)} (${fmtPp(c.delta)} vs ${fmtRange(data, c.prevStart, c.prevEnd)}). Sponsored share was ${s.available ? fmtPct(s.cur.value) : "N/A"} (${s.available ? fmtPp(s.delta) : "—"}).`,
      evidence: [
        "Metric: weighted organic share of positions 1–8, weights = monthly searches.",
        `Numerator ${c.cur.num.toLocaleString("en-IN")} / denominator ${c.cur.den.toLocaleString("en-IN")} (current, matched pairs).`,
        `Matched pairs retained: ${c.retained}/${c.expected}.`,
        covLine,
      ],
    };
  }
  if (t.includes("store")) {
    const rows = byStore(data, scope).filter((r) => r.delta !== null).sort((a, b) => (a.delta ?? 0) - (b.delta ?? 0)).slice(0, 3);
    return {
      text: rows.length ? `Largest organic declines (${range}): ${rows.map((r) => `${r.label}, ${r.sub} ${fmtPp(r.delta)}`).join("; ")}.` : "No store has a valid comparison in this scope.",
      evidence: rows.map((r) => `${r.label}: ${fmtPct(r.organic)} now, pairs ${r.retained}/${r.cov.expected}`).concat(covLine),
    };
  }
  if (t.includes("competitor") || t.includes("brand")) {
    const c = competitors(data, scope, "overall").filter((b) => b.brand !== FOCUS && b.delta !== null).sort((a, b) => (b.delta ?? 0) - (a.delta ?? 0));
    const top = c[0];
    return {
      text: top && (top.delta ?? 0) > 0 ? `${top.brand} gained the most overall first-screen share: ${fmtPct(top.value)} (${fmtPp(top.delta)}) for ${range}.` : "No competitor gained share in this scope.",
      evidence: c.map((b) => `${b.brand}: ${fmtPct(b.value)} (${fmtPp(b.delta)})`).concat(covLine),
    };
  }
  if (t.includes("stock")) {
    const keys = stockKeys(data, scope);
    const a = stockAvailability(keys);
    const iss = stockIssues(keys).slice(0, 3);
    return {
      text: `Observed availability was ${fmtPct(a.value)} across ${a.inStock + a.outOfStock} consistent product/store/day observations (${range}). ${iss.length ? `Most repeated: ${iss.map((i) => `${i.productId} at ${data.stores.find((s) => s.id === i.storeId)?.name} (${i.days} days)`).join("; ")}.` : "No out-of-stock observations."}`,
      evidence: [`In stock ${a.inStock}, out of stock ${a.outOfStock}, conflicting ${a.conflicts}.`, "Absence from search is not proof of out-of-stock.", covLine],
    };
  }
  return { text: "Could you clarify? I can answer about a keyword, stores, competitors or stock for the selected scope.", evidence: [] };
}
