// Best spaces: every storefront and lot for one business type, least likely to fail first, as cards.
import { VERDICTS, el, money, range, round } from "./sites.js";
import { why } from "./risk.js";

const $ = (id) => document.getElementById(id);
const count = (n) => Math.round(n).toLocaleString("en-US");
const PEOPLE = { drive_up_coffee: "cars", car_wash: "cars", gym: "visits", childcare: "children", tutoring: "students", salon_barber: "clients" };

export function createBest({ sites, data, limitsText, toSites }) {
  const { scores, accuracy } = data, T = scores.types, KEYS = Object.keys(T);
  const S = { type: "budget_coffee", picked: null }; let on = false, top = [];

  /** Every place: scored ones by failures, then those we can't score, then those zoning bars. */
  function rank(type = S.type) {
    const step = (r) => (r.rule.s === "no" ? 2 : r.failed == null ? 1 : 0);
    return sites.all.map((s) => [s, sites.test(s, type)]).sort(([, a], [, b]) => step(a) - step(b) || (a.failed ?? 0) - (b.failed ?? 0) || (b.monthly_left?.mid ?? 0) - (a.monthly_left?.mid ?? 0));
  }

  function card([s, r], i) {
    const li = el("li", "best"), b = el("button", "best-head"), open = S.picked === s.id, t = T[S.type];
    b.setAttribute("aria-pressed", open); b.title = "Show on the map";
    b.append(el("span", "rank", i + 1), el("span", "name", sites.where(s)), el("span", "what", `${s.kind === "land" ? "Bare land, " : ""}${s.sqft ? `${count(s.sqft)} sq ft` : "size unknown"}${s.neighborhood ? `, ${s.neighborhood}` : ""}`));
    b.onclick = () => choose(s.id, true); li.append(b); li.dataset.id = s.id; if (open) li.classList.add("on");
    const v = el("p", "verdict"); v.append(el("i", `v v-${r.verdict}`), el("span", "", VERDICTS[r.verdict][1])); li.append(v);
    if (s.listing === "lead") li.append(el("p", "warn", "Not confirmed on a listing page. Ask before you count on it."));
    if (s.condition === "needs full build-out") li.append(el("p", "warn", "Needs a full build-out."));
    if (s.lat == null) li.append(el("p", "warn", "Not on the map, because its address couldn’t be found."));
    if (s.doubtful) li.append(el("p", "warn", "This lot may already be taken or built on. Check in person."));
    if (r.verdict === "no" || r.failed == null) {
      li.classList.add("short"); li.append(el("p", "fine", r.verdict === "no" ? r.rule.why || "City zoning doesn’t allow this business here." : "Not enough facts to score it.")); link(li, s); return li;
    }

    const luck = el("div", "luck"); luck.setAttribute("role", "group"); luck.setAttribute("aria-label", "Failures out of 100 runs");
    for (const [k, name] of [["good", "Good luck"], ["normal", "Normal luck"], ["bad", "Bad luck"]]) { const c = el("div"); c.append(el("b", "", r.luck[k]), el("span", "", name)); luck.append(c); }
    li.append(el("p", "luck-h", `Failures out of 100 runs (${Math.round(r.failed / 10)} overall)`), luck);

    const d = el("dl", "facts"), add = (k, v, note) => { const x = el("dd", "", v); if (note) x.append(el("small", "", note)); d.append(el("dt", "", k), x); };
    const m = r.monthly_rent, asked = !!s.rent && !!s.sqft, same = Math.abs(m.high - m.low) < 50;
    add("Rent", `${same ? money(round(m.mid)) : range(m.low, m.high)} a month`, s.kind === "land" ? "Land rent, tax and upkeep. Assumed, the owner’s price is unknown" : s.sale_price && !s.rent ? "For sale, so this is a loan payment. Estimated" : asked && s.extra != null ? "Asking rent with extra charges" : asked ? "Asking rent, plus extra charges we assumed" : "Assumed. The listing doesn’t say");
    add("To open", `About ${money(round(r.startup.mid))}`, `${range(r.startup.low, r.startup.high)}, estimated${s.kind === "land" ? ", with a new building" : ""}. With a 6 month reserve, about ${money(round(r.needed.mid))}`);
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
      const z = why({ type: S.type, site: s, sales: r.sales, cost: t, building: s.kind === "land" ? t.building : null, settings: sites.settings(), seed: 1 });
      w.append(el("p", "", `It fails ${z.now} times in 100 now. Here is how that changes if one assumption is 25% lower or 25% higher, with the rest left alone.`));
      const tb = el("table"), tr = (cells, tag = "td") => { const o = el("tr"); cells.forEach((c, k) => { const x = el(k ? tag : "th", "", c); x.scope = k ? (tag === "th" ? "col" : "") : tag === "th" ? "col" : "row"; if (!x.scope) x.removeAttribute("scope"); o.append(x); }); return o; };
      tb.append(tr(["Assumption", "25% lower", "25% higher"], "th"));
      z.moves.forEach((x) => { const o = tr([x.name, x.lower, x.higher]); o.firstChild.append(el("small", "", x.status)); tb.append(o); });
      w.append(tb);
      if (r.reasons?.length) { const o = el("ul"); r.reasons.forEach((x) => o.append(el("li", "", x))); w.append(el("h4", "", "Biggest reasons it could fail"), o); }
      if (r.assumed?.length) w.append(el("p", "fine", `Assumed here: ${r.assumed.join(", ")}.`));
    };
    li.append(w);
    link(li, s); return li;
  }
  function link(li, s) { if (s.url) { const a = el("a", "fine", `Open the listing (seen ${s.seen})`); a.href = s.url; a.target = "_blank"; a.rel = "noopener"; li.append(a); } }

  const label = (k) => { const b = best[k]; return `${T[k].label}${b == null ? "" : b < 0 ? ": nowhere allowed" : `: best fails ${Math.round(b / 10)}%`}`; }, best = {};
  function menu() { [...$("best-type").options].forEach((o) => { o.textContent = label(o.value); }); $("best-type").value = S.type; }
  /** Score one type at a time in quiet moments, so the page never freezes. */
  function fill() { const k = KEYS.find((q) => best[q] == null); if (!on || !k) return; const r = rank(k)[0][1]; best[k] = r.verdict === "no" || r.failed == null ? -1 : r.failed; menu(); setTimeout(fill, 30); }

  function render() {
    if (!on) return;
    for (const k of KEYS) delete best[k];
    const list = top = rank(), t = T[S.type], box = $("best-results"), n = t.shops_mapped_city ?? 99, first = list[0][1]; best[S.type] = first.verdict === "no" || first.failed == null ? -1 : first.failed; menu();
    $("best-limits").textContent = limitsText(); box.replaceChildren();
    if (n < 30) box.append(el("p", "warn", `Too few to test: only ${n} of these are mapped in the city. Treat every score below as a guess.`));
    const real = accuracy.by_type.find((x) => x.type === S.type);
    box.append(el("p", "warn", !real.shops ? "Not checked against real shops: we found none of this type that opened in 2022 or 2023." : `Against real shops: ${real.lasted} of ${real.shops} lasted three years, and our average was ${real.average_fails} failures in 100.${/off/.test(real.verdict) ? ` This type ${real.verdict.replace(":", ",")}.` : real.shops < 3 ? " That is too few to judge." : ""}`));
    const of = (f) => list.filter(([s, r]) => f(s, r)).length, banned = of((s, r) => r.verdict === "no"), blank = of((s, r) => r.verdict !== "no" && r.failed == null), lots = of((s) => s.kind === "land");
    box.append(el("p", "fine", `All ${list.length} places: ${list.length - lots} storefronts and ${lots} bare lots.${banned ? ` Zoning bars this business at ${banned}, listed last.` : ""}${blank ? ` ${blank} can’t be scored.` : ""}`));
    const ol = el("ol", "cards"); list.forEach((x, i) => ol.append(card(x, i))); box.append(ol);
    sites.focus({ type: S.type, ids: new Set(list.map(([s]) => s.id)), ranks: new Map(list.map(([s], i) => [s.id, i + 1])) });
    setTimeout(fill, 300);
  }
  function choose(id, fly) {
    if (!top.some(([s]) => s.id === id)) return;
    S.picked = id; sites.pick(id, fly);
    for (const li of $("best-results").querySelectorAll(".best")) { const yes = li.dataset.id === id; li.classList.toggle("on", yes); li.firstChild.setAttribute("aria-pressed", yes); if (yes && !fly) li.scrollIntoView({ block: "start" }); }
  }

  $("best-type").onchange = (e) => { S.type = e.target.value; S.picked = null; sites.pick(null); render(); };
  $("best-type").append(...KEYS.map((k) => { const o = el("option", "", T[k].label); o.value = k; return o; }));
  $("best-change").onclick = toSites;
  sites.onMapPick((id) => on && choose(id, false));
  return { open(yes) { on = yes; if (yes) { S.picked = null; render(); } else sites.focus(null); }, state: S, rank, choose };
}
