// Prints the eleven types ranked at every core site, a summary, the speed, and which assumed figures matter most.
// node scripts/check_risk.mjs            everything
// node scripts/check_risk.mjs --brief    summary only
import fs from "node:fs";
import { assess, rank } from "../js/risk.js";
const read = (p) => JSON.parse(fs.readFileSync(new URL("../" + p, import.meta.url)));
const has = (p) => fs.existsSync(new URL("../" + p, import.meta.url));
const D = read("data/site/site_scores.json"), brief = process.argv.includes("--brief"), settings = { money: 150000, hours: 20, pay: 0 };
let sites = [];
if (D.fixture) { const f = read("tests/score_fixture_sites.json"); sites = [...f.spaces, ...f.lots]; }
else { if (has("data/site/storefronts.json")) sites.push(...read("data/site/storefronts.json").spaces); if (has("data/site/land.json")) sites.push(...read("data/site/land.json").lots); }
sites = sites.filter((s) => s.core && D.sites[s.id]);
const usd = (n) => (n < 0 ? "-" : "") + "$" + Math.abs(Math.round(n)).toLocaleString("en-US"), T = D.types, KEYS = Object.keys(T);
const all = (types = T, S = D.sites, list = sites) => list.map((s) => [s, rank(s, types, settings, S[s.id])]);

const base = all();
if (!brief) for (const [s, r] of base) {
  console.log(`\n${s.id} ${s.address || "no address"}, ${s.sqft || "?"} sq ft, rent ${s.rent ?? "unknown"}, ${s.condition || s.group}`);
  for (const x of r) console.log(`  ${T[x.type].label.padEnd(19)} fails ${String(x.failed == null ? "?" : Math.round(x.failed / 10)).padStart(3)} of 100  ${x.level.padEnd(7)}${x.fit.padEnd(12)} needs ${usd(x.needed.mid).padStart(9)}  left ${usd(x.monthly_left.low).padStart(8)} to ${usd(x.monthly_left.high).padStart(8)}  ${x.allowed === "no" ? "NOT ALLOWED " : ""}${x.match === "ok" ? "" : `[${x.match}] `}${x.reasons[0]}`);
}
for (const kind of ["storefront", "land"]) {
  const b = base.filter(([s]) => s.kind === kind);
  if (!b.length) continue;
  console.log(`\n=== ${kind}: ${b.length} core sites, $150,000, 20 hours, $0 pay${D.fixture ? " (FIXTURE sites)" : ""}\n${"type".padEnd(20)}  fails of 100 (lowest, middle, highest)   fits tight over   low med high   needs (middle)   left (middle)`);
  for (const k of KEYS) {
    const r = b.map(([, x]) => x.find((q) => q.type === k)).filter((x) => x.failed != null), f = r.map((x) => x.failed / 10).sort((x, y) => x - y), n = (p) => r.filter(p).length, mid = (g) => r.map(g).sort((x, y) => x - y)[r.length >> 1];
    if (r.length) console.log(`${T[k].label.padEnd(20)}  ${f[0].toFixed(0).padStart(4)} ${f[f.length >> 1].toFixed(0).padStart(4)} ${f.at(-1).toFixed(0).padStart(4)}                          ${n((x) => x.fit === "fits")}    ${n((x) => x.fit === "tight")}    ${n((x) => x.fit === "over budget")}      ${n((x) => x.level === "low")}   ${n((x) => x.level === "medium")}   ${n((x) => x.level === "high")}     ${usd(mid((x) => x.needed.mid)).padStart(10)}   ${usd(mid((x) => x.monthly_left.mid)).padStart(8)}`);
  }
}
// Is it the money or the business? The same places with far more money, and with the owner there full time.
const ask = (st) => sites.filter((s) => s.kind === "storefront").map((s) => [s, rank(s, T, { ...settings, ...st }, D.sites[s.id])]);
const tests = [["$150,000, 20 hours", {}], ["$300,000", { money: 300000 }], ["$1,000,000", { money: 1000000 }], ["$1,000,000, 50 hours", { money: 1000000, hours: 50 }]].map(([n, s]) => [n, ask(s)]);
console.log(`\nFailures of 100 at the best and the middle storefront, by money and hours\n${"".padEnd(20)}${tests.map(([n]) => n.padStart(23)).join("")}`);
for (const k of KEYS) console.log(T[k].label.padEnd(20) + tests.map(([, b]) => { const f = b.map(([, r]) => r.find((x) => x.type === k).failed / 10).sort((x, y) => x - y); return `${f[0].toFixed(0)} / ${f[f.length >> 1].toFixed(0)}`.padStart(23); }).join(""));

const good = (b) => b.flatMap(([s, r]) => r.filter((x) => x.failed != null && !x.blocked && x.allowed !== "no" && x.fit !== "over budget" && x.level !== "high").map((x) => ({ id: s.id, type: x.type, failed: x.failed, left: x.monthly_left.low }))).sort((x, y) => x.failed - y.failed || y.left - x.left);
const g0 = good(base);
console.log(`\nPairs that fit the money with low or medium risk: ${g0.length} (low ${g0.filter((x) => x.failed < 200).length}).`);
for (const x of g0.slice(0, 15)) console.log(`  ${x.id} ${T[x.type].label}: fails ${Math.round(x.failed / 10)} of 100`);

// ---------------------------------------------------------------- speed
let t0 = performance.now(); for (let i = 0; i < 20; i++) rank(sites[i % sites.length], T, settings, D.sites[sites[i % sites.length].id]);
const one = (performance.now() - t0) / 20; t0 = performance.now();
let worst = 0; for (const k of KEYS) { const s0 = performance.now(); for (let i = 0; i < 200; i++) { const s = sites[i % sites.length]; assess({ type: k, site: s, sales: D.sites[s.id][k], cost: T[k], building: T[k].building, settings }); } worst = Math.max(worst, performance.now() - s0); }
console.log(`\nSpeed: all eleven types at one site ${one.toFixed(1)} ms (limit 60). One type at 200 sites ${worst.toFixed(0)} ms at worst (limit 700).`);

// ---------------------------------------------------------------- which assumed figures change the best choices
const copy = (o) => JSON.parse(JSON.stringify(o)), scale = (r, f) => { for (let i = 0; i < 3; i++) if (typeof r[i] === "number") r[i] *= f; };
const each = (fn) => (f) => { const t = copy(T); for (const k of KEYS) fn(t[k], f, k); return t; };
const TESTS = {
  "opening costs, except fitting out": each((t, f) => Object.values(t.startup).forEach((r) => scale(r, f))), "cost of fitting out or building": each((t, f) => { scale(t.fit_out_ready, f); scale(t.fit_out_shell, f); if (t.building) ["building", "site_work_and_utilities", "design_permits_fees"].forEach((k) => scale(t.building[k], f)); }),
  "paid hours": each((t, f) => t.roles.forEach((r) => scale(r.hours, f))), "wage growth since 2025": each((t, f) => { t.wage_growth = t.wage_growth.map((x, i) => (i < 3 ? 1 + (x - 1) * f : x)); }), "goods and supplies share": each((t, f) => scale(t.variable_share, f)), "other monthly bills": each((t, f) => scale(t.other_fixed, f)),
  "months to open": each((t, f) => scale(t.months_to_open, f)), "months for sales to build up": each((t, f) => { scale(t.months_to_mature, f); t.risk.ramp_limits_months = t.risk.ramp_limits_months.map((x) => x * f); }), "share of sales in the first month": each((t, f) => { t.risk.start_share = t.risk.start_share.map((x) => x * f); }),
  "rents where unknown": each((t, f) => { scale(t.market.core, f); scale(t.market.elsewhere, f); }), "extra charges on top of rent": each((t, f) => scale(t.market.extra, f)), "deposit": each((t, f) => { t.risk.deposit_months = t.risk.deposit_months.map((x) => x * f); }), "surprise repairs": each((t, f) => { t.risk.surprise_repairs_share_of_equipment = t.risk.surprise_repairs_share_of_equipment.map((x) => x * f); }),
};
const salesTimes = (f) => Object.fromEntries(Object.entries(D.sites).map(([id, s]) => [id, Object.fromEntries(Object.entries(s).map(([k, v]) => [k, { ...v, sales: v.sales.map((x) => Math.min(x * f, v.most_sales)) }]))]));
// Storefronts only: on bare land every pair is far over budget whatever is changed.
const shops = sites.filter((s) => s.kind === "storefront"), key = (x) => x.id + x.type, only = (b) => b.filter(([s]) => s.kind === "storefront"), b0 = only(base), base1 = new Map(b0.map(([s, r]) => [s.id, r[0].type]));
const least = (b) => new Set(b.flatMap(([s, r]) => r.filter((x) => x.failed != null && !x.blocked && x.allowed !== "no").map((x) => ({ id: s.id, type: x.type, failed: x.failed, left: x.monthly_left.low }))).sort((x, y) => x.failed - y.failed || y.left - x.left).slice(0, 15).map(key)), top0 = least(b0);
const run = (t = T, S = D.sites) => all(t, S, shops);
const compare = (b) => ({ kept: [...least(b)].filter((x) => top0.has(x)).length, pairs: good(b).length, first: b.filter(([s, r]) => base1.get(s.id) !== r[0].type).length, moved: b.reduce((a, [, r], i) => a + r.reduce((c, x) => c + Math.abs((x.failed ?? 0) - (b0[i][1].find((q) => q.type === x.type).failed ?? 0)), 0), 0) / b.length / KEYS.length / 10 });
const rows = [];
for (const [name, fn] of Object.entries(TESTS)) rows.push([name, compare(run(fn(0.75))), compare(run(fn(1.25)))]);
rows.push(["all sales (spending, visits, average sale)", compare(run(T, salesTimes(0.75))), compare(run(T, salesTimes(1.25)))]);
if (has("data/model/score_vary.json")) { const v = {}; for (const x of read("data/model/score_vary.json")) (v[x.name] ||= {})[x.times] = compare(run(T, Object.fromEntries(Object.entries(x.sites).filter(([id]) => D.sites[id])))); for (const [n, r] of Object.entries(v)) if (r[0.75] && r[1.25]) rows.push([`demand: ${n}`, r[0.75], r[1.25]]); }
const effect = (r) => (top0.size - r[1].kept) + (top0.size - r[2].kept) + r[1].first + r[2].first + (Math.abs(r[1].pairs - g0.length) + Math.abs(r[2].pairs - g0.length)) / 2 + (r[1].moved + r[2].moved) / 10;
rows.sort((x, y) => effect(y) - effect(x));
console.log(`\nEach assumed figure 25% lower, then 25% higher. Storefronts only. Best list = the ${top0.size} pairs that fail least, whatever they cost.\n${"".padEnd(46)} pairs kept in the best list | affordable low or medium pairs (now ${g0.length}) | sites with a new first choice (of ${shops.length}) | average move in failures, per 100`);
for (const [n, a, b] of rows) console.log(`${n.padEnd(46)} ${a.kept} / ${b.kept}`.padEnd(62) + `${a.pairs} / ${b.pairs}`.padEnd(16) + `${a.first} / ${b.first}`.padEnd(14) + `${a.moved.toFixed(1)} / ${b.moved.toFixed(1)}`);
