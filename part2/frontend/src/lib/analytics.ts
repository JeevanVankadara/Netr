import { FOCUS, type Job, type SampleData } from "./sample-data";

export type Kind = "overall" | "organic" | "sponsored";
export type Scope = { start: number; end: number; city: string; storeId: string; keywordId: string };
export const ALL = "all";
export const FIRST_SCREEN = 8;

export const defaultScope = (days: number): Scope => ({
  start: Math.max(0, days - 7),
  end: days - 1,
  city: ALL,
  storeId: ALL,
  keywordId: ALL,
});

export const isTrusted = (j: Job) => j.status === "completed" && !j.blocked;

export function scopedJobs(data: SampleData, scope: Scope, extra?: (j: Job) => boolean): Job[] {
  const cityOf = new Map(data.stores.map((s) => [s.id, s.city]));
  return data.jobs.filter(
    (j) =>
      j.day >= scope.start &&
      j.day <= scope.end &&
      (scope.city === ALL || cityOf.get(j.storeId) === scope.city) &&
      (scope.storeId === ALL || j.storeId === scope.storeId) &&
      (scope.keywordId === ALL || j.keywordId === scope.keywordId) &&
      (!extra || extra(j)),
  );
}

export type ShareResult = { value: number | null; num: number; den: number; slots: number };

/** Weighted first-screen share. Untrusted jobs are ignored; empty denominators give null (N/A). */
export function share(jobs: Job[], brand: string, kind: Kind): ShareResult {
  let num = 0;
  let den = 0;
  let slots = 0;
  for (const j of jobs) {
    if (!isTrusted(j)) continue;
    for (const r of j.results) {
      if (r.position > FIRST_SCREEN) continue;
      if (kind === "organic" && r.sponsored) continue;
      if (kind === "sponsored" && !r.sponsored) continue;
      den += j.weight;
      slots++;
      if (r.brand === brand) num += j.weight;
    }
  }
  return { value: den === 0 ? null : (100 * num) / den, num, den, slots };
}

export type Comparison =
  | { available: false; reason: string }
  | {
      available: true;
      cur: ShareResult;
      prev: ShareResult;
      delta: number | null;
      retained: number;
      expected: number;
      prevStart: number;
      prevEnd: number;
    };

/** Compares with the preceding equal-length period using only pairs trusted in both. */
export function compare(data: SampleData, scope: Scope, brand: string, kind: Kind, extra?: (j: Job) => boolean): Comparison {
  const len = scope.end - scope.start + 1;
  const prevStart = scope.start - len;
  if (prevStart < 0) return { available: false, reason: "The preceding period falls outside this collection." };
  const cur = scopedJobs(data, scope, extra);
  const prevIdx = new Map<string, Job>();
  for (const j of scopedJobs(data, { ...scope, start: prevStart, end: scope.start - 1 }, extra))
    prevIdx.set(`${j.storeId}|${j.keywordId}|${j.day}`, j);
  const pc: Job[] = [];
  const pp: Job[] = [];
  for (const j of cur) {
    const p = prevIdx.get(`${j.storeId}|${j.keywordId}|${j.day - len}`);
    if (p && isTrusted(j) && isTrusted(p)) {
      pc.push(j);
      pp.push(p);
    }
  }
  const a = share(pc, brand, kind);
  const b = share(pp, brand, kind);
  return {
    available: true,
    cur: a,
    prev: b,
    delta: a.value !== null && b.value !== null ? a.value - b.value : null,
    retained: pc.length,
    expected: cur.length,
    prevStart,
    prevEnd: scope.start - 1,
  };
}

export type Coverage = { trusted: number; expected: number; pct: number | null; empty: number };
export function coverage(jobs: Job[]): Coverage {
  const trusted = jobs.filter(isTrusted);
  return {
    trusted: trusted.length,
    expected: jobs.length,
    pct: jobs.length === 0 ? null : (100 * trusted.length) / jobs.length,
    empty: trusted.filter((j) => j.results.length === 0).length,
  };
}

export type TrendPoint = {
  day: number;
  date: string;
  overall: number | null;
  organic: number | null;
  sponsored: number | null;
  organicSlots: number;
  sponsoredSlots: number;
  coverage: number | null;
};
export function trend(data: SampleData, scope: Scope, brand = FOCUS, extra?: (j: Job) => boolean): TrendPoint[] {
  const out: TrendPoint[] = [];
  for (let d = scope.start; d <= scope.end; d++) {
    const jobs = scopedJobs(data, { ...scope, start: d, end: d }, extra);
    const o = share(jobs, brand, "organic");
    const s = share(jobs, brand, "sponsored");
    out.push({
      day: d,
      date: data.dates[d] ?? "",
      overall: share(jobs, brand, "overall").value,
      organic: o.value,
      sponsored: s.value,
      organicSlots: o.slots,
      sponsoredSlots: s.slots,
      coverage: coverage(jobs).pct,
    });
  }
  return out;
}

export function competitors(data: SampleData, scope: Scope, kind: Kind, extra?: (j: Job) => boolean) {
  const jobs = scopedJobs(data, scope, extra);
  return data.brands
    .map((b) => {
      const c = compare(data, scope, b, kind, extra);
      return { brand: b, value: share(jobs, b, kind).value, delta: c.available ? c.delta : null };
    })
    .sort((a, b) => (b.value ?? -1) - (a.value ?? -1));
}

export type BreakdownRow = {
  id: string;
  label: string;
  sub: string;
  monthly: number | null;
  organic: number | null;
  delta: number | null;
  sponsored: number | null;
  leader: string;
  cov: Coverage;
  retained: number;
  priority: number | null;
};

function rowFor(data: SampleData, scope: Scope, id: string, label: string, sub: string, monthly: number | null, extra: (j: Job) => boolean): BreakdownRow {
  const jobs = scopedJobs(data, scope, extra);
  const c = compare(data, scope, FOCUS, "organic", extra);
  const comp = data.brands
    .filter((b) => b !== FOCUS)
    .map((b) => ({ b, v: share(jobs, b, "organic").value }))
    .filter((x) => x.v !== null) as { b: string; v: number }[];
  const top = comp.length ? Math.max(...comp.map((x) => x.v)) : null;
  const leaders = top === null ? [] : comp.filter((x) => Math.abs(x.v - top) < 1e-9).map((x) => x.b);
  return {
    id,
    label,
    sub,
    monthly,
    organic: share(jobs, FOCUS, "organic").value,
    delta: c.available ? c.delta : null,
    sponsored: share(jobs, FOCUS, "sponsored").value,
    leader: leaders.length === 0 ? "N/A" : `${leaders.join(" / ")} (${top!.toFixed(1)}%)`,
    cov: coverage(jobs),
    retained: c.available ? c.retained : 0,
    priority: c.available ? (c.prev.num - c.cur.num) / 1000 : null,
  };
}

export function byKeyword(data: SampleData, scope: Scope): BreakdownRow[] {
  return data.keywords
    .filter((k) => scope.keywordId === ALL || k.id === scope.keywordId)
    .map((k) => rowFor(data, scope, k.id, k.term, "", k.monthly, (j) => j.keywordId === k.id));
}
export function byStore(data: SampleData, scope: Scope): BreakdownRow[] {
  return data.stores
    .filter((s) => (scope.city === ALL || s.city === scope.city) && (scope.storeId === ALL || s.id === scope.storeId))
    .map((s) => rowFor(data, scope, s.id, s.name, s.city, null, (j) => j.storeId === s.id));
}

export type StockKey = { productId: string; title: string; storeId: string; day: number; state: "in" | "out" | "conflict"; keywords: string[] };
export function stockKeys(data: SampleData, scope: Scope, extra?: (j: Job) => boolean): StockKey[] {
  const m = new Map<string, { productId: string; title: string; storeId: string; day: number; vals: Set<boolean>; kws: Set<string> }>();
  for (const j of scopedJobs(data, scope, extra)) {
    if (!isTrusted(j)) continue;
    for (const r of j.results) {
      if (r.brand !== FOCUS) continue;
      const k = `${r.productId}|${j.storeId}|${j.day}`;
      const e = m.get(k) ?? { productId: r.productId, title: r.title, storeId: j.storeId, day: j.day, vals: new Set<boolean>(), kws: new Set<string>() };
      e.vals.add(r.inStock);
      e.kws.add(j.keywordId);
      m.set(k, e);
    }
  }
  return [...m.values()].map((e) => ({
    productId: e.productId,
    title: e.title,
    storeId: e.storeId,
    day: e.day,
    state: e.vals.size > 1 ? "conflict" : e.vals.has(true) ? "in" : "out",
    keywords: [...e.kws],
  }));
}

export function stockAvailability(keys: StockKey[]) {
  const inS = keys.filter((k) => k.state === "in").length;
  const out = keys.filter((k) => k.state === "out").length;
  const conflicts = keys.filter((k) => k.state === "conflict").length;
  return { value: inS + out === 0 ? null : (100 * inS) / (inS + out), inStock: inS, outOfStock: out, conflicts, observed: keys.length };
}

export type StockIssue = { productId: string; title: string; storeId: string; days: number; lastDay: number; keywords: string[]; conflicts: number };
export function stockIssues(keys: StockKey[]): StockIssue[] {
  const g = new Map<string, StockIssue>();
  for (const k of keys) {
    if (k.state === "in") continue;
    const id = `${k.productId}|${k.storeId}`;
    const e = g.get(id) ?? { productId: k.productId, title: k.title, storeId: k.storeId, days: 0, lastDay: -1, keywords: [], conflicts: 0 };
    if (k.state === "out") {
      e.days++;
      e.lastDay = Math.max(e.lastDay, k.day);
    } else e.conflicts++;
    for (const w of k.keywords) if (!e.keywords.includes(w)) e.keywords.push(w);
    g.set(id, e);
  }
  return [...g.values()].sort((a, b) => b.days - a.days || b.lastDay - a.lastDay);
}

export const fmtPct = (v: number | null | undefined) => (v === null || v === undefined ? "N/A" : `${v.toFixed(1)}%`);
export const fmtPp = (v: number | null | undefined) =>
  v === null || v === undefined ? "—" : `${v > 0 ? "+" : v < 0 ? "−" : "±"}${Math.abs(v).toFixed(1)} pp`;
export const fmtDate = (iso: string | undefined) =>
  iso ? new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN", { month: "short", day: "numeric" }) : "—";
export const fmtRange = (data: SampleData, a: number, b: number) => `${fmtDate(data.dates[a])} – ${fmtDate(data.dates[b])}`;
