// node --test tests/risk.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { assess, rank } from "../js/risk.js";

const same = (x) => [x, x, x, "measured"];
// A made-up shop with no luck in it, so the answer can be worked out by hand.
const plain = () => ({
  size_sqft: same(1000), startup: { equipment: same(20000), other: same(10000) }, fit_out_ready: same(5000), fit_out_shell: same(50000), months_to_open: same(4), months_to_mature: same(6), variable_share: same(0.3), other_fixed: same(1000),
  roles: [{ title: "clerk", hours: same(60), wage: 20, license: false }], payroll_load: same(0.1), wage_growth: same(1), ticket: same(10), typical_monthly_sales: same(20000), suits: "cafe", market: { core: same(2), elsewhere: same(1), extra: same(0.5) },
  risk: { start_share: [0.5, 0.5, 0.5], ramp_limits_months: [6, 18], deposit_months: [1, 1, 1], owed_after_closing_months: [6, 6, 6], surprise_repairs_share_of_equipment: [0, 0, 0], yearly_luck: 0, owner_tax_and_upkeep_share_of_price: 0.02, low_under: 0.2, high_over: 0.4, tight_over: 0.8, reserve_months: 6 },
});
const site = { id: "x", kind: "storefront", core: true, sqft: 1000, rent: 2, extra: 0.5, lease_type: "NNN", condition: "second generation", former_use: "cafe" };
const flat = (s) => ({ sales: [s, s, s], most_sales: 1e9, compete5: [], compete10: [] });
const go = (o = {}) => assess({ type: "t", site: { ...site, ...o.site }, sales: o.sales || flat(20000), cost: o.cost || plain(), building: o.building || null, settings: { money: 150000, hours: 20, pay: 0, ...o.settings }, seed: o.seed ?? 1 });

test("a case with no luck in it matches the sum done by hand", () => {
  const r = go();
  // Rent 1,000 x 2.50 = 2,500. Opening: 30,000 + 5,000 + 1 month deposit + 4 months of waiting = 47,500.
  // 60 hours less my 20 = 40 x $20 x 1.1 (0.92 to 1.08 for luck in hours) x 52/12 = $3,813 a month.
  const wages = (40 * 20 * 1.1 * 52) / 12, net = 20000 * 0.7 - 2500 - 1000 - wages;
  assert.equal(r.failed, 0);
  assert.ok(Math.abs(r.monthly_left.mid - net) < 40, `${r.monthly_left.mid} against ${net}`);
  assert.ok(Math.abs(r.needed.mid - (47500 + 6 * (2500 + 1000 + wages))) < 250, String(r.needed.mid));
  assert.ok(Math.abs(r.break_even_sales - (2500 + 1000 + wages) / 0.7) < 60, String(r.break_even_sales));
  assert.ok(Math.abs(r.rent_share.low - 0.125) < 1e-9);
  assert.equal(r.fit, "fits");
});
test("the money runs out exactly when the hand sum says so", () => {
  // Month 5 is the first open month at half sales: 10,000 x 0.7 - 3,500 - 3,813 = -313 at usual hours; it climbs from there.
  assert.equal(go({ settings: { money: 47000 } }).failed, 1000); // short of the 47,500 on opening day
  assert.equal(go({ settings: { money: 49500 } }).failed, 0); // enough for the first weak months
});
test("losing money in the third year is a failure even with a lot of money", () => {
  const r = go({ sales: flat(9000), settings: { money: 1e7 } });
  assert.equal(r.ran_out, 0); assert.equal(r.failed, 1000);
});

const D = JSON.parse(fs.readFileSync(new URL("../data/site/site_scores.json", import.meta.url)));
const read = (p) => { try { return JSON.parse(fs.readFileSync(new URL("../" + p, import.meta.url))); } catch { return null; } };
const fx = read("tests/score_fixture_sites.json");
let S = D.fixture ? [...fx.spaces, ...fx.lots] : [...(read("data/site/storefronts.json")?.spaces || []), ...(read("data/site/land.json")?.lots || [])];
S = S.filter((s) => D.sites[s.id]);
const T = D.types, KEYS = Object.keys(T), few = S.filter((_, i) => i % Math.ceil(S.length / 25) === 0);
const real = (s, k, set = {}, more = {}) => assess({ type: k, site: s, sales: D.sites[s.id][k], cost: T[k], building: T[k].building, settings: { money: 150000, hours: 20, pay: 0, ...set }, seed: 1, ...more });
const every = (fn) => { for (const s of few) for (const k of KEYS) { if (s.kind === "land" && !T[k].building) continue; fn(s, k); } };
const climbs = (v, up, why) => { for (let i = 1; i < v.length; i++) assert.ok(up ? v[i] >= v[i - 1] : v[i] <= v[i - 1], `${why}: ${v}`); };

test("more money never raises failures", () => every((s, k) => climbs([25e3, 5e4, 1e5, 15e4, 3e5, 1e6].map((m) => real(s, k, { money: m }).failed), false, s.id + k)));
test("more pay never lowers failures", () => every((s, k) => climbs([0, 1000, 3000, 8000].map((p) => real(s, k, { money: 5e5, pay: p }).failed), true, s.id + k)));
test("higher rent never lowers failures", () => every((s, k) => s.kind === "storefront" && climbs([0.5, 1, 2, 4, 8].map((r) => assess({ type: k, site: { ...s, rent: r }, sales: D.sites[s.id][k], cost: T[k], settings: { money: 5e5, hours: 20, pay: 0 } }).failed), true, s.id + k)));
test("more of my hours never raise failures", () => every((s, k) => climbs([0, 10, 20, 40, 60].map((h) => real(s, k, { money: 5e5, hours: h }).failed), false, s.id + k)));
test("my hours never replace licensed staff", () => { const s = few.find((x) => x.kind === "storefront"); assert.ok(real(s, "childcare", { hours: 60 }).hours_replaced <= 60); assert.ok(T.childcare.roles.filter((r) => r.license).length >= 2); assert.ok(T.spa.roles.filter((r) => r.license).length >= 2); });
test("the same seed gives the same answer, and small slider moves give small changes", () => every((s, k) => {
  assert.deepEqual(real(s, k), real(s, k));
  const v = []; for (let m = 100000; m <= 400000; m += 5000) v.push(real(s, k, { money: m }).failed);
  for (let i = 1; i < v.length; i++) assert.ok(v[i - 1] - v[i] < 130, `${s.id} ${k} jumps ${v[i - 1]} to ${v[i]}`);
}));
test("another seed moves the share of failures by a few points at most", () => every((s, k) => { const a = real(s, k, { money: 4e5 }).failed, b = real(s, k, { money: 4e5 }, { seed: 2 }).failed; assert.ok(Math.abs(a - b) < 60, `${s.id} ${k} ${a} ${b}`); }));
test("no wage is under the 2027 minimum", () => { for (const k of KEYS) for (const r of T[k].roles) assert.ok(r.wage >= 17.4, k + r.title); });
test("three reasons, a label and the assumed list always come back", () => every((s, k) => { const r = real(s, k); assert.equal(r.reasons.length, 3); assert.ok(["low", "medium", "high"].includes(r.level)); assert.ok(["fits", "tight", "over budget"].includes(r.fit)); assert.ok(r.assumed.length > 0); assert.ok(!/NaN|undefined|Infinity/.test(JSON.stringify(r)), s.id + k); }));
test("labels follow the rules", () => every((s, k) => { const r = real(s, k), p = r.failed / 1000; assert.equal(r.level, r.blocked || p > 0.4 ? "high" : p >= 0.2 ? "medium" : "low"); assert.equal(r.short > 0, r.fit === "over budget"); }));
test("nothing unknown is passed off as known", () => {
  const r = go({ site: { rent: null, extra: null, condition: "unknown", former_use: null } });
  assert.ok(r.assumed.some((x) => /rent/.test(x)) && r.assumed.some((x) => /condition/.test(x))); assert.ok(r.ask.some((x) => /Rent unknown/.test(x)) && r.ask.some((x) => /Condition unknown/.test(x)));
});
test("a lot: too small is high risk, and the owner's price stays unknown", () => {
  const b = { building: same(50000), site_work_and_utilities: same(20000), design_permits_fees: same(10000), min_lot_sqft: same(4000), months_signing_to_open: same(8), ground_rent_per_sqft_year: same(3) };
  const lot = { kind: "land", id: "L", core: true, sqft: 2000 }, r = go({ site: lot, building: b });
  assert.equal(r.level, "high"); assert.equal(r.match, "too small"); assert.ok(r.ask.includes("Owner's price unknown, ask"));
  assert.equal(go({ site: { ...lot, sqft: 5000 }, building: b }).match, "ok");
  assert.equal(go({ site: lot }).fit, "unknown"); // no building cost: say so, never guess
});
test("a zone's minimum building makes the building dearer, says so, and never lowers failures", () => {
  const b = { building_sqft: same(500), building: same(50000), site_work_and_utilities: same(20000), design_permits_fees: same(10000), min_lot_sqft: same(2000), months_signing_to_open: same(8), ground_rent_per_sqft_year: same(3) };
  const lot = { kind: "land", id: "L", core: true, sqft: 5000 }, a = go({ site: lot, building: b }), r = go({ site: { ...lot, min_building_sqft: 2000 }, building: b });
  assert.ok(Math.abs(r.needed.mid - a.needed.mid - 150000 * 1.01) < 9000, `${r.needed.mid - a.needed.mid}`); // four times the floor, four times the building
  assert.match(r.reasons[0], /at least 2,000 sq ft/); assert.ok(r.assumed.some((x) => /minimum building/.test(x))); assert.ok(r.failed >= a.failed);
  assert.deepEqual(go({ site: { ...lot, min_building_sqft: 400 }, building: b }).needed, a.needed);
  const d = go({ site: { ...lot, doubtful: true, note: "An apartment building is planned." }, building: b }); assert.equal(d.failed, a.failed); assert.match(d.cautions[0], /apartment building/); // a caution, not a score change
});
test("ranking: affordable first by failures, then over budget by what is missing", () => {
  for (const s of few) { const r = rank(s, T, { money: 150000, hours: 20, pay: 0 }, D.sites[s.id]); assert.equal(r.length, 11);
    const g = r.filter((x) => x.allowed !== "no" && !x.blocked && x.failed != null), ok = g.filter((x) => x.fit !== "over budget"), over = g.filter((x) => x.fit === "over budget");
    assert.deepEqual(g, [...ok, ...over]); climbs(ok.map((x) => x.failed), true, s.id); climbs(over.map((x) => x.short), true, s.id); }
});
