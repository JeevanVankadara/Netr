// SAMPLE DATA: deterministic fixture standing in for the SQLite backend.
// Replace getSampleData() with real API calls once the backend is wired.
export type Store = { id: string; name: string; city: string };
export type Keyword = { id: string; term: string; monthly: number };
export type Product = { id: string; brand: string; title: string };
export type Result = {
  position: number;
  brand: string;
  productId: string;
  title: string;
  sponsored: boolean;
  inStock: boolean;
  price: number;
};
export type JobStatus = "completed" | "incomplete" | "failed" | "pending";
export type Job = {
  id: string;
  storeId: string;
  keywordId: string;
  day: number;
  status: JobStatus;
  blocked: boolean;
  weight: number;
  results: Result[];
  collectedAt: string;
};
export type Issue = {
  id: string;
  day: number;
  storeId: string;
  keywordId: string;
  page: number;
  attempt: number;
  http: number | null;
  code: string;
  explanation: string;
  resolved: boolean;
  returnedStore?: string;
  raw: string;
  timingMs: number;
};
export type Run = { id: string; status: "completed" | "partial" | "running" | "failed"; collectedAt: string };
export type SampleData = {
  run: Run;
  dates: string[];
  stores: Store[];
  keywords: Keyword[];
  brands: string[];
  products: Product[];
  jobs: Job[];
  issues: Issue[];
};

export const FOCUS = "Peakfuel";

const STORES: Store[] = [
  { id: "blr-1", name: "Indiranagar", city: "Bengaluru" },
  { id: "blr-2", name: "HSR Layout", city: "Bengaluru" },
  { id: "mum-1", name: "Bandra West", city: "Mumbai" },
  { id: "mum-2", name: "Powai", city: "Mumbai" },
  { id: "hyd-1", name: "Gachibowli", city: "Hyderabad" },
  { id: "hyd-2", name: "Jubilee Hills", city: "Hyderabad" },
];
const KEYWORDS: Keyword[] = [
  { id: "kw-pb", term: "protein bar", monthly: 48000 },
  { id: "kw-wp", term: "whey protein", monthly: 36000 },
  { id: "kw-ps", term: "protein shake", monthly: 21000 },
  { id: "kw-ed", term: "electrolyte drink", monthly: 14000 },
  { id: "kw-eo", term: "energy oats", monthly: 9000 },
  { id: "kw-hs", term: "healthy snacks", monthly: 27000 },
];
const PRODUCTS: Product[] = [
  { id: "PF-0101", brand: "Peakfuel", title: "Peakfuel Protein Bar Choco Fudge 60g" },
  { id: "PF-0207", brand: "Peakfuel", title: "Peakfuel Whey Protein Isolate Double Rich Chocolate 1kg" },
  { id: "PF-0315", brand: "Peakfuel", title: "Peakfuel Energy Oats Crunch 400g" },
  { id: "BR-0011", brand: "Brawn", title: "Brawn Protein Bar Peanut Butter 55g" },
  { id: "BR-0024", brand: "Brawn", title: "Brawn Whey Blend Vanilla 1kg" },
  { id: "NM-0102", brand: "NutriMax", title: "NutriMax Electrolyte Mix Lemon 500ml" },
  { id: "NM-0110", brand: "NutriMax", title: "NutriMax Protein Shake Cold Coffee 200ml" },
  { id: "FB-0003", brand: "FitBite", title: "FitBite Millet Crunch Bar 40g" },
  { id: "WC-0040", brand: "Wholesome Co", title: "Wholesome Co Trail Mix 200g" },
  { id: "WC-0041", brand: "Wholesome Co", title: "Wholesome Co Oat Clusters 350g" },
];
const BRANDS = ["Peakfuel", "Brawn", "NutriMax", "FitBite", "Wholesome Co"];

function mulberry32(seed: number) {
  let a = seed;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function pick<T>(rng: () => number, items: T[], weights: number[]): T {
  const total = weights.reduce((a, b) => a + b, 0);
  let r = rng() * total;
  for (let i = 0; i < items.length; i++) {
    r -= weights[i] ?? 0;
    if (r <= 0) return items[i]!;
  }
  return items[items.length - 1]!;
}

let cache: SampleData | null = null;

export function getSampleData(): SampleData {
  if (cache) return cache;
  const rng = mulberry32(20261114);
  const dates = Array.from({ length: 14 }, (_, i) => `2026-11-${String(i + 1).padStart(2, "0")}`);
  const jobs: Job[] = [];
  const issues: Issue[] = [];
  const stockKey = (p: string, s: string, d: number) => {
    if (p === "PF-0207" && s === "blr-2" && d >= 8) return d !== 10;
    if (p === "PF-0101" && s === "mum-2" && (d === 11 || d === 13)) return true;
    const h = mulberry32(p.length * 997 + s.charCodeAt(4) * 31 + d * 7)();
    return h < 0.03;
  };
  let issueN = 0;
  for (const s of STORES) {
    for (const k of KEYWORDS) {
      for (let d = 0; d < 14; d++) {
        const id = `job-${s.id}-${k.id}-${d}`;
        const r = rng();
        let status: JobStatus = "completed";
        if (d === 13 && r < 0.05) status = "pending";
        else if (r < 0.035) status = "failed";
        else if (r < 0.06) status = "incomplete";
        const blocked = status === "completed" && rng() < 0.012;
        const week2 = d >= 7;
        const empty = k.id === "kw-ed" && s.id === "hyd-1" && d % 4 === 0;
        const results: Result[] = [];
        const count = status === "failed" || status === "pending" || empty ? 0 : status === "incomplete" ? 5 : 12;
        for (let pos = 1; pos <= count; pos++) {
          const sponsored = pos === 1 || pos === 5 || pos === 10;
          let w = [0.27, 0.22, 0.2, 0.16, 0.15];
          if (!sponsored && week2 && k.id === "kw-pb" && s.city === "Bengaluru") w = [0.08, 0.42, 0.2, 0.16, 0.14];
          else if (!sponsored && week2 && s.city === "Mumbai") w = [0.22, 0.24, 0.2, 0.18, 0.16];
          if (sponsored) w = week2 ? [0.4, 0.25, 0.15, 0.1, 0.1] : [0.3, 0.28, 0.18, 0.12, 0.12];
          const brand = pick(rng, BRANDS, w);
          const options = PRODUCTS.filter((p) => p.brand === brand);
          const prod = options[Math.floor(rng() * options.length)] ?? options[0]!;
          let oos = stockKey(prod.id, s.id, d);
          if (prod.id === "PF-0315" && s.id === "hyd-2" && d === 9 && k.id === "kw-hs") oos = !oos;
          results.push({
            position: pos,
            brand,
            productId: prod.id,
            title: prod.title,
            sponsored,
            inStock: !oos,
            price: Math.round(80 + rng() * 1800),
          });
        }
        const hh = 6 + Math.floor(rng() * 3);
        const mm = Math.floor(rng() * 60);
        jobs.push({
          id,
          storeId: s.id,
          keywordId: k.id,
          day: d,
          status,
          blocked,
          weight: k.monthly,
          results,
          collectedAt: `2026-11-28T${String(hh).padStart(2, "0")}:${String(mm).padStart(2, "0")}:00+05:30`,
        });
        const base = { day: d, storeId: s.id, keywordId: k.id, page: 1, timingMs: Math.round(200 + rng() * 2400) };
        if (status === "failed") {
          issues.push({ ...base, id: `iss-${++issueN}`, attempt: 3, http: 503, code: "HTTP_ERROR", explanation: "Service unavailable after 3 attempts.", resolved: false, raw: '{"error":"upstream timeout"}' });
        } else if (status === "incomplete") {
          issues.push({ ...base, id: `iss-${++issueN}`, page: 2, attempt: 2, http: 200, code: "MALFORMED_RESPONSE", explanation: "Page 2 body missing 'results' array; job left incomplete.", resolved: false, raw: '{"page":2,"expected_total":12,"res' });
        } else if (blocked) {
          issues.push({ ...base, id: `iss-${++issueN}`, attempt: 1, http: 200, code: "STORE_MISMATCH", explanation: "Response store differs from requested store.", resolved: false, returnedStore: STORES[(STORES.indexOf(s) + 1) % STORES.length]!.id, raw: `{"store_id":"${STORES[(STORES.indexOf(s) + 1) % STORES.length]!.id}","results":[...]}` });
        } else if (rng() < 0.05) {
          issues.push({ ...base, id: `iss-${++issueN}`, attempt: 1, http: 429, code: "RATE_LIMITED", explanation: "Rate limited; retry on attempt 2 succeeded.", resolved: true, raw: '{"error":"too many requests"}' });
        }
      }
    }
  }
  cache = {
    run: { id: "run-0007", status: "partial", collectedAt: "2026-11-28T08:59:00+05:30" },
    dates,
    stores: STORES,
    keywords: KEYWORDS,
    brands: BRANDS,
    products: PRODUCTS,
    jobs,
    issues,
  };
  return cache;
}
