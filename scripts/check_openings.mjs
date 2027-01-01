// Compare scores with real shops that opened in 2022 or 2023. Rules, fixed beforehand: docs/ACCURACY.md.
// Reads data/checks/openings.json and openings_sales.json, writes data/site/accuracy.json. Changes no score.
import { readFileSync, writeFileSync } from "node:fs";
import { assess } from "../js/risk.js";

const read = (f) => JSON.parse(readFileSync(new URL(`../${f}`, import.meta.url)));
const doc = read("data/checks/openings.json"), sales = read("data/checks/openings_sales.json"), { types } = read("data/site/site_scores.json");
const EXAMPLE = { money: 150000, hours: 20, pay: 0 }, LOW = 200, HIGH = 400; // failures in 1,000
const level = (f) => (f < LOW ? "low" : f <= HIGH ? "medium" : "high");

const shops = doc.places.filter((p) => sales[p.id]).map((p) => {
  const cost = types[p.type], lot = ["drive_up_coffee", "car_wash"].includes(p.type), site = { ...p, kind: lot ? "land" : "storefront", sqft: null, core: sales[p.id].core };
  const go = (money) => assess({ type: p.type, site, sales: sales[p.id], cost, building: lot ? cost.building : null, settings: { ...EXAMPLE, money }, seed: 1 });
  const b = go(EXAMPLE.money), a = go(Math.max(EXAMPLE.money, b.needed.mid));
  const expect = level(a.failed) !== "high", expectB = level(b.failed) !== "high";
  const { id, type, name, address, opened, closed, now, chain, lasted, confidence, opened_source, outcome_source, found_by, lon, lat } = p;
  return { id, type, name, address, lon, lat, opened, now, closed, lasted, chain, confidence, found_by, opened_source, outcome_source,
    fails: Math.round(a.failed / 10), level: level(a.failed), fails_example: Math.round(b.failed / 10), level_example: level(b.failed), money: Math.round(a.needed.mid / 1000) * 1000,
    match: lasted == null ? null : expect === lasted, match_example: lasted == null ? null : expectB === lasted };
});
const known = shops.filter((s) => s.lasted != null), share = (l, f) => (l.length ? l.filter(f).length : 0);
/** Chance that a shop that lasted has the lower failure number. Ties count half. */
const order = (l, k) => { let n = 0, w = 0; for (const a of l.filter((s) => s.lasted)) for (const b of l.filter((s) => !s.lasted)) { n++; w += a[k] < b[k] ? 1 : a[k] === b[k] ? 0.5 : 0; } return n ? Math.round((100 * w) / n) : null; };
/** 95% range for a share (Wilson). */
const wide = (k, n) => { if (!n) return null; const z = 1.96, p = k / n, d = 1 + (z * z) / n, m = (p + (z * z) / (2 * n)) / d, h = (z * Math.sqrt((p * (1 - p)) / n + (z * z) / (4 * n * n))) / d; return [Math.round(100 * (m - h)), Math.round(100 * (m + h))]; };
const sum = (l) => ({ shops: l.length, lasted: share(l, (s) => s.lasted), matched: share(l, (s) => s.match), matched_range: wide(share(l, (s) => s.match), l.length), matched_example: share(l, (s) => s.match_example), order: order(l, "fails"), order_example: order(l, "fails_example"), too_gloomy: share(l, (s) => s.match === false && s.lasted), too_hopeful: share(l, (s) => s.match === false && !s.lasted), average_fails: l.length ? Math.round(l.reduce((a, s) => a + s.fails, 0) / l.length) : null });
const by_type = Object.keys(types).map((t) => {
  const l = known.filter((s) => s.type === t), q = sum(l), closed = l.length ? Math.round(100 * (1 - q.lasted / l.length)) : null, gap = l.length ? q.average_fails - closed : null;
  return { type: t, label: types[t].label, ...q, closed_share: closed, gap, verdict: l.length < 3 ? "too few to judge" : Math.abs(gap) > 30 ? (gap > 0 ? "looks off: too gloomy" : "looks off: too hopeful") : "no clear sign of a problem" };
});
const levels = ["low", "medium", "high"].map((v) => { const l = known.filter((s) => s.level === v); return { level: v, shops: l.length, lasted: share(l, (s) => s.lasted) }; });
const out = { made: new Date().toLocaleDateString("sv-SE", { timeZone: "America/Los_Angeles" }), rules: "docs/ACCURACY.md", how: doc.how, all: sum(known), levels, independent: sum(known.filter((s) => !s.chain)), chains: sum(known.filter((s) => s.chain)), random_draw: sum(known.filter((s) => s.id[0] === "R")), from_news: sum(known.filter((s) => s.id[0] === "N")), unknown: shops.length - known.length, by_type, shops };
writeFileSync(new URL("../data/site/accuracy.json", import.meta.url), JSON.stringify(out, null, 1) + "\n");
console.log(JSON.stringify({ ...out, shops: undefined, by_type: undefined }, null, 1)); console.table(by_type.map(({ label, shops: n, lasted, average_fails, closed_share, verdict }) => ({ label, n, lasted, average_fails, closed_share, verdict })));
