// Best spaces: the ten empty storefronts least likely to fail for one business type, as cards.
import { VERDICTS, el, money, range, round } from "./sites.js";
import { why } from "./risk.js";

const $ = (id) => document.getElementById(id);
const count = (n) => Math.round(n).toLocaleString("en-US");
const PEOPLE = { drive_up_coffee: "cars", car_wash: "cars", gym: "visits", childcare: "children", tutoring: "students", salon_barber: "clients" };
const SHOW = 10;

export function createBest({ sites, data, limitsText, toSites }) {
  const { scores, storefronts, accuracy } = data, T = scores.types, KEYS = Object.keys(T);
  const S = { type: "", picked: null }; let on = false, top = [];

  function rank(type = S.type) {
    const left = { lead: 0, build: 0, banned: 0, facts: 0 }, list = [], wide = sites.state.rest;
    for (const s of storefronts.spaces) {
      if (!wide && !s.core) continue;
      if (s.listing !== "confirmed") { left.lead++; continue; }
      if (s.condition === "needs full build-out" && !sites.state.buildOut) { left.build++; continue; }
      const r = sites.test(s, type);
      if (r.rule.s === "no") { left.banned++; continue; }
      if (r.failed == null || s.lat == null) { left.facts++; continue; }
      list.push([s, r]);
    }
    list.sort(([, a], [, b]) => a.failed - b.failed || a.short - b.short || b.monthly_left.mid - a.monthly_left.mid);
    return { list, left };
  }

  function card([s, r], i) {
    const li = el("li", "best"), b = el("button", "best-head"), open = S.picked === s.id, t = T[S.type];
    b.setAttribute("aria-pressed", open); b.title = "Show on the map";
    b.append(el("span", "rank", i + 1), el("span", "name", sites.where(s)), el("span", "what", `${s.sqft ? `${count(s.sqft)} sq ft` : "Size unknown"}${s.neighborhood ? `, ${s.neighborhood}` : ""}`));
    b.onclick = () => choose(s.id, true); li.append(b); li.dataset.id = s.id; if (open) li.classList.add("on");
    const v = el("p", "verdict"); v.append(el("i", `v v-${r.verdict}`), el("span", "", r.verdict === "over" ? `Over budget by about ${money(round(r.short))}` : VERDICTS[r.verdict][1])); li.append(v);

    const luck = el("div", "luck"); luck.setAttribute("role", "group"); luck.setAttribute("aria-label", "Failures out of 100 runs");
    for (const [k, name] of [["good", "Good luck"], ["normal", "Normal luck"], ["bad", "Bad luck"]]) { const c = el("div"); c.append(el("b", "", r.luck[k]), el("span", "", name)); luck.append(c); }
    li.append(el("p", "luck-h", `Failures out of 100 runs (${Math.round(r.failed / 10)} overall)`), luck);

    const d = el("dl", "facts"), add = (k, v, note) => { const x = el("dd", "", v); if (note) x.append(el("small", "", note)); d.append(el("dt", "", k), x); };
    const m = r.monthly_rent, asked = !!s.rent && !!s.sqft, same = Math.abs(m.high - m.low) < 50;
    add("Rent", `${same ? money(round(m.mid)) : range(m.low, m.high)} a month`, s.sale_price && !s.rent ? "For sale, so this is a loan payment. Estimated" : asked && s.extra != null ? "Asking rent with extra charges" : asked ? "Asking rent, plus extra charges we assumed" : "Assumed. The listing doesn’t say");
    add("To open", `About ${money(round(r.startup.mid))}`, `${range(r.startup.low, r.startup.high)}, estimated. A 6 month reserve comes on top`);
    const q = r.sales.daily || { weekday: [0, 0, 0], saturday: [0, 0, 0] }, word = PEOPLE[S.type] || "customers", day = (x) => (x[2] ? `${count(x[1])} ${word}` : "Closed"), sp = (x) => (x[2] ? `${count(x[0])} to ${count(x[2])}, estimated` : "");
    add("Weekday", day(q.weekday), sp(q.weekday)); add("Saturday", day(q.saturday), sp(q.saturday));
    const e = r.break_even_range, never = Math.round(r.never_breaks_even * 100);
    add("Breaks even", r.break_even_month ? `Month ${r.break_even_month} after opening` : "Usually never", `${e[0] ? `As early as month ${e[0]}. ` : ""}${never ? `${never} of 100 runs never do` : e[1] ? `As late as month ${e[1]}` : ""}`);
    li.append(d);
    if (r.rule.s !== "yes") li.append(el("p", "warn", `${{ permit: "Needs a city permit", limited: "Limited by zoning", unknown: "Zoning unknown, ask the city" }[r.rule.s]}${r.rule.why ? `: ${r.rule.why}` : ""}`));
    if (typeof r.match === "string" && r.match !== "ok") li.append(el("p", "warn", r.match));

    const w = el("details", "why"); w.append(el("summary", "", "Why this score"));
    w.ontoggle = () => {
      if (!w.open || w.dataset.done) return; w.dataset.done = 1;
      const g = sites.state, z = why({ type: S.type, site: s, sales: r.sales, cost: t, settings: { money: g.money, hours: g.hours, pay: g.pay }, seed: 1 });
      w.append(el("p", "", `It fails ${z.now} times in 100 now. Here is how that changes if one assumption is 25% lower or 25% higher, with the rest left alone.`));
      const tb = el("table"), tr = (cells, tag = "td") => { const o = el("tr"); cells.forEach((c, k) => { const x = el(k ? tag : "th", "", c); x.scope = k ? (tag === "th" ? "col" : "") : tag === "th" ? "col" : "row"; if (!x.scope) x.removeAttribute("scope"); o.append(x); }); return o; };
      tb.append(tr(["Assumption", "25% lower", "25% higher"], "th"));
      z.moves.forEach((x) => { const o = tr([x.name, x.lower, x.higher]); o.firstChild.append(el("small", "", x.status)); tb.append(o); });
      w.append(tb);
      if (r.reasons?.length) { const o = el("ul"); r.reasons.forEach((x) => o.append(el("li", "", x))); w.append(el("h4", "", "Biggest reasons it could fail"), o); }
      if (r.assumed?.length) w.append(el("p", "fine", `Assumed here: ${r.assumed.join(", ")}.`));
    };
    li.append(w);
    if (s.url) { const a = el("a", "fine", `Open the listing (seen ${s.seen})`); a.href = s.url; a.target = "_blank"; a.rel = "noopener"; li.append(a); }
    return li;
  }

  /** The picker says how the best space does for each type, and starts on the best type with enough real shops to test. */
  function menu() {
    const best = Object.fromEntries(KEYS.map((k) => [k, rank(k).list[0]?.[1].failed])), tested = KEYS.filter((k) => best[k] != null && (T[k].shops_mapped_city ?? 99) >= 30);
    S.type ||= tested.sort((a, b) => best[a] - best[b])[0] || KEYS[0];
    $("best-type").replaceChildren(...KEYS.map((k) => { const o = el("option", "", `${T[k].label}: ${best[k] == null ? "no space fits" : `best fails ${Math.round(best[k] / 10)}%`}`); o.value = k; return o; }));
    $("best-type").value = S.type;
  }

  function render() {
    if (!on) return;
    menu();
    const { list, left } = rank(), t = T[S.type], box = $("best-results"), n = t.shops_mapped_city ?? 99; top = list.slice(0, SHOW);
    $("best-limits").textContent = limitsText();
    $("best-rest").checked = sites.state.rest; $("best-build").checked = sites.state.buildOut;
    box.replaceChildren();
    if (n < 30) box.append(el("p", "warn", `Too few to test: only ${n} of these are mapped in the city. Treat every score below as a guess.`));
    const real = accuracy.by_type.find((x) => x.type === S.type);
    box.append(el("p", "warn", !real.shops ? "Not checked against real shops: we found none of this type that opened in 2022 or 2023." : `Against real shops: ${real.lasted} of ${real.shops} lasted three years, and our average was ${real.average_fails} failures in 100.${/off/.test(real.verdict) ? ` This type ${real.verdict.replace(":", ",")}.` : real.shops < 3 ? " That is too few to judge." : ""}`));
    const ok = list.filter(([, r]) => r.verdict !== "over" && r.verdict !== "high").length;
    if (list.length && !ok) box.append(el("p", "warn", "None of these is low or medium risk with this money. These are the nearest misses."));
    const ol = el("ol", "cards"); top.forEach((x, i) => ol.append(card(x, i))); box.append(ol);
    if (!list.length) box.append(el("p", "hint", "No listed space can hold this business. Add the rest of the city or full build-outs above."));
    const out = [[left.lead, "not confirmed on a listing page"], [left.build, "needing a full build-out"], [left.banned, "where zoning bars this business"], [left.facts, "missing facts we need"]].filter(([k]) => k).map(([k, w]) => `${k} ${w}`);
    box.append(el("p", "fine", `${top.length} of ${list.length} spaces that fit.${out.length ? ` Left out: ${out.join(", ")}.` : ""} Bare land is under Spaces and lots.`));
    sites.focus({ type: S.type, ids: new Set(top.map(([s]) => s.id)), ranks: new Map(top.map(([s], i) => [s.id, i + 1])) });
  }
  function choose(id, fly) {
    if (!top.some(([s]) => s.id === id)) return;
    S.picked = id; sites.pick(id, fly);
    for (const li of $("best-results").querySelectorAll(".best")) { const yes = li.dataset.id === id; li.classList.toggle("on", yes); li.firstChild.setAttribute("aria-pressed", yes); if (yes && !fly) li.scrollIntoView({ block: "start" }); }
  }

  $("best-type").onchange = (e) => { S.type = e.target.value; S.picked = null; sites.pick(null); render(); };
  $("best-rest").onchange = (e) => { sites.set("rest", e.target.checked); render(); };
  $("best-build").onchange = (e) => { sites.set("buildOut", e.target.checked); render(); };
  $("best-change").onclick = toSites;
  sites.onMapPick((id) => on && choose(id, false));
  return { open(yes) { on = yes; if (yes) { S.picked = null; render(); } else sites.focus(null); }, state: S, rank, choose };
}
