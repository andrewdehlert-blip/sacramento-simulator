// Spaces and lots: layer switches, one lot against all eleven types, or one type against every lot.
import { addSiteLayers } from "./site-layers.js";
import { assess } from "./risk.js";

const $ = (id) => document.getElementById(id);
export const money = (n) => (n < 0 ? "-" : "") + "$" + Math.abs(Math.round(n)).toLocaleString("en-US");
export const round = (n) => { const k = Math.abs(n) >= 20000 ? 1000 : Math.abs(n) >= 2000 ? 100 : Math.abs(n) >= 100 ? 10 : 1; return Math.round(n / k) * k; };
export const range = (a, b) => `${money(round(a))} to ${money(round(b))}`;
export const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
export const VERDICTS = {
  low: ["#17946b", "Low risk"], paper: ["#8fd0b5", "Looks good, can’t be tested"], medium: ["#e8a90c", "Medium risk"], high: ["#cf3f56", "High risk"],
  over: ["#8b7fa8", "Over budget"], no: ["#5d6d72", "Not allowed here"], unknown: ["#ffffff", "Can’t tell yet"],
};
const ORDER = ["low", "paper", "medium", "high", "over", "unknown", "no"];
const WHEN = { yes: "", permit: "Needs a city permit", limited: "Limited", no: "Not allowed", unknown: "Zoning unknown, ask the city" };

export function createSites({ map, data, note }) {
  const { storefronts, scores } = data, land = { ...data.land, lots: data.land.lots.filter((q) => q.core) }; // Downtown and Midtown first
  const all = [...storefronts.spaces, ...land.lots], byId = new Map(all.map((s) => [s.id, s]));
  const T = scores.types, KEYS = Object.keys(T);
  const S = { type: "", picked: null, open: null, same: [], storefronts: true, land: true, other: false, rest: false, money: 150000, hours: 20, pay: 0, buildOut: false };
  let cache = new Map(), on = false, focus = null, told = null; // focus: the Best spaces tab shows only its ten, colored for its type

  // ---------------------------------------------------------------- testing
  function test(site, type) {
    const key = site.id + type;
    let r = cache.get(key);
    if (r) return r;
    const sales = scores.sites[site.id]?.[type], rule = site.allowed?.[type] || { s: "unknown", why: "Zoning not checked" };
    r = { type, rule, sales };
    if (sales) Object.assign(r, assess({ type, site, sales, cost: T[type], building: site.kind === "land" ? T[type].building : null, settings: { money: S.money, hours: S.hours, pay: S.pay }, seed: 1 }));
    r.few = (T[type].shops_mapped_city ?? 99) < 30; // too few real shops to test the model on, so never called low risk
    r.verdict = r.few && rule.s !== "no" && sales && r.fit !== "over budget" && r.level === "low" ? "paper" : rule.s === "no" ? "no" : !sales ? "unknown" : r.fit === "over budget" ? "over" : r.level;
    cache.set(key, r);
    return r;
  }
  const better = (a, b) => ORDER.indexOf(a.verdict) - ORDER.indexOf(b.verdict)
    || (a.verdict === "over" ? a.short - b.short : (a.failed ?? 9e9) - (b.failed ?? 9e9) || (b.monthly_left?.low ?? 0) - (a.monthly_left?.low ?? 0));
  const shown = (s) => (S.rest || s.core) && (S.buildOut || s.condition !== "needs full build-out");
  const spaces = () => storefronts.spaces.filter((q) => q.lat != null);
  const visible = (s) => (s.kind === "land" ? S.land && (S.other || s.group !== "other") : S.storefronts && shown(s));

  // ---------------------------------------------------------------- map
  const layers = addSiteLayers(map, { storefronts: { ...storefronts, spaces: storefronts.spaces.filter((s) => s.lat != null) }, land, onPick: (id, ids) => { S.same = ids?.length > 1 ? ids : []; if (focus) return told?.(id); pick(id); } });
  map.addSource("near", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
  map.addLayer({ id: "near", type: "circle", source: "near", paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 12, 3, 16, 7], "circle-color": ["match", ["get", "role"], "same", "#cf3f56", "#2a78c8"], "circle-stroke-color": "#fff", "circle-stroke-width": 1.5 } });
  map.addLayer({ id: "near-name", type: "symbol", source: "near", minzoom: 14.6, layout: { "text-field": ["get", "name"], "text-font": ["Noto Sans Regular"], "text-size": 12, "text-offset": [0, 1], "text-anchor": "top", "text-optional": true }, paint: { "text-color": ["match", ["get", "role"], "same", "#a3142c", "#0e4f92"], "text-halo-color": "#fff", "text-halo-width": 1.5 } });
  function showNear() {
    const r = S.picked && S.open ? scores.sites[S.picked]?.[S.open] : null, f = [];
    const put = (list, role) => (list || []).forEach((i) => { const q = scores.shops[i]; if (q) f.push({ type: "Feature", properties: { role, name: q[0] || "" }, geometry: { type: "Point", coordinates: [q[2], q[3]] } }); });
    if (r && on) { put(r.helpers, "helper"); put([...(r.compete5 || []), ...(r.compete10 || [])], "same"); }
    map.getSource("near").setData({ type: "FeatureCollection", features: f });
  }
  function paint() {
    layers.only?.(focus ? focus.ids : new Set(spaces().filter(shown).map((q) => q.id)), focus?.ranks); layers.show("storefronts", !!focus || (on && S.storefronts)); layers.show("land", !focus && on && S.land); layers.showOtherZoning(S.other);
    const type = focus ? focus.type : S.type;
    const paint = (list) => (type ? Object.fromEntries(list.map((q) => [q.id, VERDICTS[test(q, type).verdict][0]])) : null);
    layers.color("storefronts", paint(spaces())); layers.color("land", paint(land.lots));
    layers.pick(on || focus ? S.picked : null); showNear();
  }

  // ---------------------------------------------------------------- panel
  const where = (s) => s.address?.replace(/, Sacramento.*$/, "") + (s.suite ? `, ${s.suite}` : "") || "Lot without an address";
  function facts(s) {
    const d = el("dl", "facts"), add = (k, v) => { d.append(el("dt", "", k), el("dd", "", v)); };
    add("Size", s.sqft ? `${Math.round(s.sqft).toLocaleString("en-US")} sq ft` : "Unknown, ask the broker");
    if (s.kind === "land") {
      add("Zone", s.zone || s.base || "Unknown"); if (s.may_change) add("May change", `The city proposes ${s.may_change}. Not decided yet.`);
      add("Listed in", (s.listed_in || []).map((n, i) => `${n} (${s.dates?.[i] || "no date"})`).join("; ")); add("For sale?", "Not known. These lists don’t say.");
      if (s.min_building_sqft) add("City rule", `A new building here must usually be at least ${s.min_building_sqft.toLocaleString("en-US")} sq ft`);
      if (s.note) add("Check first", s.note);
    } else {
      add("Rent", s.rent ? `$${s.rent.toFixed(2)} per sq ft a month${s.extra ? ` plus $${s.extra.toFixed(2)} extra charges` : s.lease_type === "NNN" ? " plus extra charges" : ""}` : s.sale_price ? `For sale, ${money(s.sale_price)}` : "Unknown, ask the broker");
      add("Condition", s.condition === "unknown" ? "Unknown, ask the broker" : s.condition); if (s.former_use && s.former_use !== "unknown") add("Was a", s.former_use);
      add("Zone", s.zone || "Unknown"); add("Listing", `${s.listing === "lead" ? "Not confirmed on a listing page" : "Confirmed"}, seen ${s.seen}`);
    }
    return d;
  }
  function row(r, title, open, onClick) {
    const li = el("li"), b = el("button", "result"); b.setAttribute("aria-expanded", open);
    const i = el("i"); i.className = `v v-${r.verdict}`;
    const tail = r.verdict === "no" ? "" : r.verdict === "over" ? `${money(round(r.short))} short` : r.verdict === "unknown" ? "" : `fails ${Math.round(r.failed / 10)} in 100`;
    b.append(i, el("span", "name", title), el("span", "what", `${VERDICTS[r.verdict][1]}${tail ? `, ${tail}` : ""}`));
    b.onclick = onClick; li.append(b); return li;
  }
  function detail(s, r) {
    const d = el("div", "detail");
    if (r.rule.s !== "yes") d.append(el("p", "warn", `${WHEN[r.rule.s] || ""}${r.rule.why ? `: ${r.rule.why}` : ""}`));
    if (!r.sales) { d.append(el("p", "", "Not enough facts to test this one.")); return d; }
    const l = el("dl", "facts"), add = (k, v) => l.append(el("dt", "", k), el("dd", "", v));
    add("Failed in", `${Math.round(r.failed / 10)} of 100 tries${r.verdict === "over" ? ". It needs more than the money you have" : ""}`);
    add("Left for you", `${range(r.monthly_left.low, r.monthly_left.high)} a month, before tax`);
    add("Sales", `${range(r.sales.sales[0], r.sales.sales[2])} a month`); add("Customers", `${round(r.sales.customers[0]).toLocaleString("en-US")} to ${round(r.sales.customers[2]).toLocaleString("en-US")} ${T[r.type].customer_word || "visits"} a month`);
    add("To break even", `${money(round(r.break_even_sales))} in sales a month`); add("Rent", `${Math.round(r.rent_share.low * 100)}% to ${Math.round(r.rent_share.high * 100)}% of sales`);
    add("Money needed", `${range(r.needed.low, r.needed.high)}, with 6 months of fixed costs`);
    if (r.sales.gap != null) add("Local gap", r.sales.gap >= 20 ? `A new shop here would sell about ${Math.round(r.sales.gap)}% more than a typical one` : "None: a new shop would sell about what others do, or less");
    d.append(l);
    if (r.reasons?.length) { d.append(el("h4", "", "Biggest reasons it could fail")); const o = el("ol"); r.reasons.forEach((x) => o.append(el("li", "", x))); d.append(o); }
    const near = [...(r.sales.compete5 || []), ...(r.sales.compete10 || [])], n10 = near.length, five = (r.sales.compete5 || []).length, by = T[r.type].by_car ? "drive" : "walk";
    const rivals = [...new Set((r.sales.takes_from || []).filter(([i]) => !n10 || near.includes(i)).map(([i]) => scores.shops[i]?.[0]).filter(Boolean))].slice(0, 4);
    d.append(el("p", "", n10 ? `${n10} similar ${n10 === 1 ? "business" : "businesses"} within a 10 minute ${by}, ${five} of them within 5.${rivals.length ? ` Most customers would come from ${rivals.join(", ")}.` : ""} On the map: red for rivals, blue for helpful neighbors.`
      : `No similar business is mapped within a 10 minute ${by}.${rivals.length ? ` Customers would come from farther ones: ${rivals.join(", ")}.` : ""} Blue dots on the map are helpful neighbors.`));
    if (r.few) d.append(el("p", "warn", `Only ${T[r.type].shops_mapped_city} of these are mapped in the city. That is too few to test the model, so treat this result as a guess.`));
    [...(typeof r.match === "string" && r.match !== "ok" ? [r.match] : []), ...(r.cautions || []).filter((x) => !/already be taken/.test(x))].filter((x) => typeof x === "string").forEach((x) => d.append(el("p", "warn", x)));
    if (T[r.type].may_miss_shops) d.append(el("p", "warn", "May be missing shops: some rivals of this type couldn’t be mapped."));
    if (r.assumed?.length) d.append(el("p", "fine", `Assumed here: ${r.assumed.join(", ")}.`));
    if (r.rule.url) { const a = el("a", "", "City rule for this use"); a.href = r.rule.url; a.target = "_blank"; a.rel = "noopener"; d.append(a); }
    return d;
  }
  function render() {
    if (!on) return;
    const box = $("site-results"); box.replaceChildren();
    const count = { storefronts: spaces().filter(shown).length, land: land.lots.filter((s) => s.group !== "other").length, other: land.lots.filter((s) => s.group === "other").length };
    $("n-storefronts").textContent = count.storefronts; $("n-land").textContent = count.land; $("n-other").textContent = count.other;
    $("site-key").hidden = !S.type || !!S.picked;
    const s = S.picked && byId.get(S.picked);
    if (s) {
      const h = el("div", "site-head"), x = el("button", "close", S.type ? "Back to the list" : "Close"); x.onclick = () => pick(null);
      h.append(el("h2", "", where(s)), x); box.append(h, el("p", "fine", s.kind === "land" ? "Bare land. Tested with a new building added." : `Empty storefront${s.neighborhood ? `, ${s.neighborhood}` : ""}`), facts(s));
      if (s.doubtful) box.append(el("p", "warn", "This lot may not really be available. See the notes, then check in person."));
      if (s.news) { const p = el("p", "", `${s.news.text} (${s.news.date}) `), a = el("a", "", "Source"); a.href = s.news.url; a.target = "_blank"; a.rel = "noopener"; p.append(a); box.append(p); }
      if (s.url) { const a = el("a", "", "Open the listing"); a.href = s.url; a.target = "_blank"; a.rel = "noopener"; box.append(a); }
      if (S.same.includes(s.id)) {
        const l = el("label", "pick", "Spaces at this address"), q = el("select"); l.append(q);
        S.same.forEach((id) => { const o = byId.get(id), t = el("option", "", `${o.suite || o.id}${o.sqft ? `, ${o.sqft.toLocaleString("en-US")} sq ft` : ""}${o.rent ? `, $${o.rent.toFixed(2)}` : ""}`); t.value = id; t.selected = id === s.id; q.append(t); });
        q.onchange = () => pick(q.value); box.append(l);
      }
      box.append(el("h3", "", "All eleven businesses here, safest first"));
      const ul = el("ul", "results"); KEYS.map((k) => test(s, k)).sort(better).forEach((r) => {
        const open = S.open === r.type, li = row(r, T[r.type].label, open, () => { S.open = open ? null : r.type; render(); showNear(); });
        if (open) li.append(detail(s, r)); ul.append(li);
      });
      box.append(ul);
    } else if (S.type) {
      const list = all.filter(visible).filter((q) => q.lat != null).map((q) => [q, test(q, S.type)]).sort((a, b) => better(a[1], b[1]));
      const n = Object.fromEntries(ORDER.map((v) => [v, list.filter((q) => q[1].verdict === v).length]));
      box.append(el("h2", "", `Best places: ${T[S.type].label.toLowerCase()}`), ...[]);
      $("site-key").replaceChildren(...ORDER.filter((v) => n[v]).map((v) => { const li = el("li"); li.append(el("i", `v v-${v}`), el("span", "", `${n[v]} ${VERDICTS[v][1].toLowerCase()}`)); return li; }));
      if ((T[S.type].shops_mapped_city ?? 99) < 30) box.append(el("p", "warn", `Only ${T[S.type].shops_mapped_city} of these are mapped in the city, too few to test the model on. Treat these results as guesses.`));
      if (!n.low && !n.medium && !n.paper) box.append(el("p", "warn", "No place shown here is low or medium risk with this money. The list starts with the nearest misses."));
      const ul = el("ul", "results"); list.filter((q) => q[1].verdict !== "no").slice(0, 25).forEach(([q, r]) => ul.append(row(r, `${where(q)}${q.kind === "land" ? " (land)" : q.listing === "lead" ? " (listing not confirmed)" : ""}`, false, () => { S.same = []; S.open = S.type; pick(q.id, true); })));
      box.append(ul);
    } else box.append(el("p", "hint", "Click a storefront or a lot to rank all eleven businesses there. Or choose a business above to color every place by how well it fits."));
  }
  /** How far to move a place from the middle of the screen, so the panel doesn't cover it. */
  function clear() {
    const p = $("panel").getBoundingClientRect(), t = $("title").getBoundingClientRect();
    return innerWidth <= 720 ? [0, Math.round((t.bottom + Math.max(p.top, t.bottom + 60)) / 2 + 12 - innerHeight / 2)] : [-Math.round((innerWidth - p.left) / 2), 0];
  }
  function pick(id, fly) {
    S.picked = id; if (!id) S.open = null; else if (S.type && !S.open) S.open = S.type;
    layers.pick(id); showNear(); render();
    if (id && fly) { const s = byId.get(id); map.flyTo({ center: [s.lon, s.lat], zoom: Math.max(map.getZoom(), 16), offset: clear() }); }
    if (id && !focus) $("panel-body").scrollTo({ top: $("site-results").offsetTop - 60 });
    return !!id;
  }
  let timer;
  function retest() { clearTimeout(timer); timer = setTimeout(() => { cache = new Map(); paint(); render(); }, 120); }

  // ---------------------------------------------------------------- controls
  $("site-type").append(...KEYS.map((k) => { const o = el("option", "", T[k].label); o.value = k; return o; }));
  $("site-type").onchange = (e) => { S.type = e.target.value; S.open = S.picked ? S.type || null : null; paint(); render(); };
  for (const [id, key] of [["sw-storefronts", "storefronts"], ["sw-land", "land"], ["sw-other", "other"], ["sw-buildout", "buildOut"], ["sw-rest", "rest"]]) $(id).onchange = (e) => { S[key] = e.target.checked; paint(); render(); };
  const limitsText = () => `${money(S.money)}, ${S.hours} hours a week, ${S.pay ? `${money(S.pay)} pay` : "no pay"}`, limits = () => { $("limits").textContent = limitsText(); };
  limits();
  const say = { money: (v) => money(v), hours: (v) => `${v} a week`, pay: (v) => `${money(v)} a month` };
  for (const k of ["money", "hours", "pay"]) { const i = $(`set-${k}`), o = $(`out-${k}`); o.textContent = say[k](S[k]); i.oninput = () => { S[k] = +i.value; o.textContent = say[k](S[k]); limits(); retest(); }; }
  $("lot-dates").textContent = `Bare land from ${land.sources.filter((q) => /Vacant Lot|inventory/.test(q.name)).map((q) => `${q.name} (${q.date})`).join(", ")}. Neither city list says whether a lot is for sale.`;
  return { where, limitsText, focus(f) { focus = f; if (f) S.open = null; paint(); }, onMapPick(f) { told = f; }, set(k, v) { S[k] = v; $({ rest: "sw-rest", buildOut: "sw-buildout" }[k]).checked = v; }, open(yes) { on = yes; paint(); render(); }, night: (n) => layers.night?.(n), state: S, test, pick, get picked() { return S.picked; } };
}
