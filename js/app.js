import { $, h, fill, num, exact, amount, pct, hourName, chip, breaks, binOf } from "./ui.js";
import { load } from "./data.js";
import * as model from "./model.js";
import { aboutContent, verdict } from "./about.js";

const PURPOSES = [["commute_out", "Going to work", "work"], ["commute_home", "Going home", "home"], ["visit", "Shopping, eating, visiting", "visit"]];
const PARTS = [["home", "At home"], ["work", "At work"], ["visit", "Visiting"]];
const KINDS = { vacant_unit: "Vacant unit", vacant_lot: "Listed as vacant by the City" };
// The City list does not prove a lot is empty today, so lots always carry the list's date.
const kindText = (s) => (s.kind === "vacant_lot" ? `${KINDS.vacant_lot}, ${s.date || "date unknown"}` : KINDS[s.kind] || String(s.kind));
const METRICS = {
  score: { label: "Gap score", key: "Gap score, 0 to 100", hint: "100 is the biggest gap" },
  unmet: { label: "Not well served", key: "Demand not well served, per hexagon", hint: "what people here want but do not get nearby" },
  new_outlet: { label: "What a new one would draw", key: "What one new business here would draw", hint: "from people near and far" },
};
const SCORE_BREAKS = [10, 20, 30, 45, 60]; // the same for every type, so colors can be compared

const S = {
  view: "people", day: "weekday", hour: 12, playing: false, dots: true,
  sel: null,            // {kind: "cell"|"hood"|"outlet"|"space", id}
  type: null, metric: "score", spaceKind: "all", spaceType: "", spacesShown: 30, hoodsAll: false,
  changes: [], history: [],
};
let D, cells, n, inside, core, hoods, types, view, overlay, presenceBreaks, nextId = 1;

/* ---------- start ---------- */

function showMissing(missing) {
  document.querySelector(".tabs").hidden = document.querySelector(".tools").hidden = true;
  fill($("message"),
    h("h2", {}, "The city’s data isn’t here yet"),
    h("p", {}, "The map needs figures that are gathered and worked out automatically. They have not been published yet, or did not load."),
    h("p", {}, "Nothing is wrong on your side. Try again later."),
    h("button", { on: { click: () => location.reload() } }, "Try again"),
    h("p", { class: "fine" }, "Missing: " + missing.join(", ")));
}

async function start(data) {
  D = data; cells = D.cells; n = cells.ids.length;
  cells.in_area ??= new Array(n).fill(true);
  inside = range(n).filter((i) => cells.in_area[i]);
  hoods = new Map();
  for (const i of inside) { const k = hoodOf(i); if (!hoods.has(k)) hoods.set(k, []); hoods.get(k).push(i); }
  core = inside.filter((i) => /downtown|midtown|central city/i.test(cells.neighborhood?.[i] || ""));
  if (!core.length && D.meta.center) {
    const [lon, lat] = D.meta.center;
    core = inside.filter((i) => model.distanceKm(lat, lon, cells.lat[i], cells.lon[i]) < 2);
  }
  if (!core.length || D.meta.area === "core") core = inside;
  types = Object.keys(D.meta.types || {}).filter((t) => D.gaps?.[t] || D.demand?.[t]);
  types.sort((a, b) => label(a).localeCompare(label(b)));
  S.type = types.includes("cafe") ? "cafe" : types[0];
  D.outlets = D.outlets.map(([cell, lat, lon, type, name], id) => ({ id, cell, lat, lon, type, name }));
  D.spaces = D.spaces.filter((s) => cells.in_area[s.cell_index]);
  if (D.presence) presenceBreaks = breaks([D.presence.weekday, D.presence.weekend].filter(Boolean).flatMap((day) => day.flatMap((row) => inside.map((i) => row[i]))));

  $("test-banner").hidden = !D.meta.fixture;
  $("message").hidden = true;
  $("stage").hidden = false;
  wireChrome();
  render();
  try {
    const m = await import("./map.js");
    view = m.createMap({ cells, core, onPick: pick, onHover: hover, onNote: note, dark: isDark() });
    pointOf = m.point; rampOf = m.ramp;
    overlay = m.createOverlay({ canvas: $("overlay"), view, cells });
    requestAnimationFrame(() => view.fit(core));
  } catch (e) {
    console.error(e);
    note("The map could not start in this browser. The lists and figures still work.");
  }
  render();
}
let pointOf, rampOf;

/* ---------- small lookups ---------- */

function range(k) { return Array.from({ length: k }, (_, i) => i); }
function hoodOf(i) { return cells.neighborhood?.[i] || "Unnamed area"; }
function label(t) { return D.meta.types?.[t]?.label || t; }
const lower = (t) => label(t).toLowerCase();
const an = (t) => (/^[aeiou]/i.test(label(t)) ? "an " : "a ") + lower(t);
const thin = (t) => D.meta.types[t]?.thin_data === true;
const THIN_SHORT = "May be missing data, not a missing business";
const unit = (t) => D.meta.types[t]?.demand_unit;
const isDark = () => (document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light")) === "dark";
const nameOf = (o) => o.name || `${label(o.type)} (no name given)`;
const say = (text) => { $("live").textContent = text; };
function note(text) { $("map-note").textContent = text; $("map-note").hidden = !text; }
const spaceName = (s) => s.address || `${s.kind === "vacant_lot" ? "Lot" : "Unit"} in ${hoodOf(s.cell_index)} (address unknown)`;

/* ---------- scenario: shops added or hidden ---------- */

const baseW = {}, scen = {};
function betaOf(t) { return D.meta.types[t]?.beta_km; }
function canModel(t) { return !!(D.demand?.[t] && betaOf(t) > 0); }
function demandOf(t) { return D.demand[t]; }

function basePull(t) {
  return baseW[t] ??= model.totalPull(cells, D.outlets.filter((o) => o.type === t && o.cell >= 0 && o.cell < n).map((o) => o.cell), betaOf(t));
}
/** Pull with every change in place, except the change `skip`. */
function pullWith(t, skip) {
  const W = Float64Array.from(basePull(t));
  for (const c of S.changes) {
    if (c.type !== t || c.id === skip) continue;
    const w = model.weightsFrom(cells, c.cell, betaOf(t)), s = c.kind === "add" ? 1 : -1;
    for (let i = 0; i < n; i++) W[i] = Math.max(0, W[i] + s * w[i]);
  }
  return W;
}
const changed = (t) => S.changes.some((c) => c.type === t);
function scenario(t) {
  if (!changed(t)) return null;
  const stamp = S.changes.filter((c) => c.type === t).map((c) => c.id).join();
  if (scen[t]?.stamp === stamp) return scen[t];
  const W = pullWith(t);
  return scen[t] = { stamp, W, unmet: model.unmetPerCell(demandOf(t), W), new_outlet: null };
}
async function needNewOutlet(t) {
  const s = scenario(t);
  if (!s || s.new_outlet || s.busy) return;
  s.busy = true;
  const r = await model.newOutletMany(cells, demandOf(t), s.W, inside, betaOf(t), () => scen[t] !== s);
  s.busy = false;
  if (!r || scen[t] !== s) return;
  s.new_outlet = r;
  if (S.view === "gaps" && S.type === t) render();
}
/** Values for the map: published figures, or recomputed ones once something changed. */
function values(t, metric) {
  if (metric !== "score") { const s = scenario(t); if (s) return s[metric]; }
  return D.gaps?.[t]?.[metric] || null;
}
function drawNow(t, i) {
  const s = scenario(t);
  return s ? model.newOutletAt(cells, demandOf(t), s.W, i, betaOf(t)) : D.gaps?.[t]?.new_outlet?.[i];
}
const metricNow = () => (S.metric === "score" && changed(S.type) ? "new_outlet" : S.metric);

function commit(changes, said) { S.history.push(S.changes); S.changes = changes; say(said); render(); }
function addShop(t, cell, space) {
  if (!canModel(t)) return;
  S.type = t;
  commit([...S.changes, { id: nextId++, kind: "add", type: t, cell, lat: space?.lat ?? cells.lat[cell], lon: space?.lon ?? cells.lon[cell], where: space ? spaceName(space) : hoodOf(cell), space: space?.id }],
    `Added ${an(t)} in ${hoodOf(cell)}. The map is updated.`);
  $("panel").scrollTo({ top: 0 });
}
function hideShop(o) {
  commit([...S.changes, { id: nextId++, kind: "hide", type: o.type, cell: o.cell, outlet: o.id, where: nameOf(o) }], `Hidden ${nameOf(o)}. The map is updated.`);
}
function undo() { if (S.history.length) { S.changes = S.history.pop(); say("Undone."); render(); } }

/** What one change does, with all the other changes in place. */
function effect(c) {
  const t = c.type, dem = demandOf(t), beta = betaOf(t), others = pullWith(t, c.id);
  const e = model.outletEffect(cells, dem, others, c.cell, beta);
  const share = new Float64Array(n);
  for (let i = 0; i < n; i++) share[i] = dem[i] * (1 / (model.W0 + others[i]) - 1 / (model.W0 + others[i] + e.w[i]));
  const hidden = new Set(S.changes.filter((x) => x.kind === "hide").map((x) => x.outlet));
  const near = D.outlets.filter((o) => o.type === t && !hidden.has(o.id) && o.cell >= 0 && o.cell < n)
    .map((o) => ({ o, d: model.distanceKm(cells.lat[o.cell], cells.lon[o.cell], cells.lat[c.cell], cells.lon[c.cell]) }))
    .sort((a, b) => a.d - b.d).slice(0, 60);
  const memo = new Map();
  const loss = (k) => {
    if (!memo.has(k)) { const w = model.weightsFrom(cells, k, beta); memo.set(k, w.reduce((s, x, i) => s + x * share[i], 0)); }
    return memo.get(k);
  };
  const rivals = near.map(({ o }) => ({ o, by: loss(o.cell) })).sort((a, b) => b.by - a.by).slice(0, 3);
  return { ...e, rivals };
}

/* ---------- picking ---------- */

function pick(hit) {
  if (hit.kind === "adds") { const c = S.changes.find((x) => x.id === hit.id); if (c) S.sel = { kind: "cell", id: c.cell }; }
  else if (hit.kind === "outlets") S.sel = { kind: "outlet", id: hit.id };
  else if (hit.kind === "spaces") S.sel = { kind: "space", id: D.spaces[hit.id].id };
  else S.sel = { kind: "cell", id: hit.id };
  if (document.body.dataset.snap === "peek") snap("half");
  render();
  $("panel").scrollTo({ top: 0 });
  say($("panel").querySelector("h2")?.textContent || "");
}
function choose(sel, lngLat) {
  S.sel = sel; render(); $("panel").scrollTo({ top: 0 });
  if (lngLat) view?.show(lngLat);
}
const selCell = () => {
  const s = S.sel;
  if (!s) return null;
  if (s.kind === "cell") return s.id;
  if (s.kind === "outlet") return D.outlets[s.id].cell;
  if (s.kind === "space") return D.spaces.find((x) => x.id === s.id)?.cell_index ?? null;
  return null;
};
function hover(hit, at) {
  const tip = $("tip");
  if (!hit || matchMedia("(hover: none)").matches) { tip.hidden = true; return; }
  let head, line;
  if (hit.kind === "cell") {
    head = hoodOf(hit.id);
    if (S.view === "people" && D.presence) line = `${num(peopleRow()[hit.id])} people at ${hourName(S.hour)}`;
    else if (S.view === "gaps") line = METRICS[metricNow()].label + ": " + showMetric(metricNow(), values(S.type, metricNow())?.[hit.id]);
    else line = "Select to see what fits here";
  } else if (hit.kind === "outlets") { const o = D.outlets[hit.id]; head = nameOf(o); line = label(o.type); }
  else if (hit.kind === "spaces") { const s = D.spaces[hit.id]; head = spaceName(s); line = kindText(s); }
  else { const c = S.changes.find((x) => x.id === hit.id); if (!c) return; head = `Your ${lower(c.type)}`; line = c.where; }
  fill(tip, h("strong", {}, head), h("span", {}, line));
  tip.hidden = false;
  const w = tip.offsetWidth, W = tip.parentElement.clientWidth;
  tip.style.left = Math.max(6, Math.min(W - w - 6, at.x + 14)) + "px";
  tip.style.top = Math.max(6, at.y - tip.offsetHeight - 12) + "px";
}
function showMetric(metric, v) {
  if (v == null) return "not scored";
  return metric === "score" ? String(Math.round(v)) : amount(v, unit(S.type));
}

/* ---------- render ---------- */

function render() {
  document.body.dataset.view = S.view;
  for (const b of document.querySelectorAll("[role=tab]")) {
    const on = b.dataset.view === S.view;
    b.setAttribute("aria-selected", on); b.tabIndex = on ? 0 : -1;
  }
  $("panel").setAttribute("aria-labelledby", "tab-" + S.view);
  $("ribbon").hidden = S.view !== "people" || !D.presence;
  if (S.view === "people") renderRibbon();
  fill($("panel"), { people: peoplePanel, gaps: gapsPanel, spaces: spacesPanel }[S.view](),
    h("p", { class: "fine foot" }, "These are estimates, not financial advice. ", h("button", { class: "link", "data-key": "about", on: { click: openAbout } }, "About the numbers")));
  renderMap();
}

function renderMap() {
  legend();
  if (!view) return;
  const t = S.type;
  if (S.view === "people" && D.presence) { const row = peopleRow(); view.setBins(range(n).map((i) => binOf(row[i], presenceBreaks)), "people"); }
  else if (S.view === "gaps") {
    const m = metricNow(), v = values(t, m);
    if (!v) needNewOutlet(t);
    else { const br = gapBreaks(t, m); view.setBins(range(n).map((i) => binOf(v[i], br)), "gap"); }
  } else view.setBins([], S.view === "gaps" ? "gap" : "people");

  const hidden = new Set(S.changes.filter((c) => c.kind === "hide").map((c) => c.outlet));
  view.setPoints("outlets", S.view === "gaps" ? D.outlets.filter((o) => o.type === t).map((o) => pointOf(o.lon, o.lat, { id: o.id, hidden: hidden.has(o.id) })) : []);
  view.setPoints("spaces", S.view === "spaces" ? spaceList().map((s) => pointOf(s.lon, s.lat, { id: D.spaces.indexOf(s), kind: s.kind, sel: S.sel?.kind === "space" && S.sel.id === s.id })) : []);
  view.setPoints("adds", S.view === "people" ? [] : S.changes.filter((c) => c.kind === "add" && (S.view === "spaces" || c.type === t)).map((c) => pointOf(c.lon, c.lat, { id: c.id })));
  view.select(selCell());
  overlay.setTrips(tripsNow());
}
// Fixed to the published figures, so a colour means the same before and after a change.
const brCache = {};
function gapBreaks(t, m) { return m === "score" ? SCORE_BREAKS : (brCache[t + m] ??= breaks(inside.map((i) => D.gaps?.[t]?.[m]?.[i]))); }

function legend() {
  const box = $("legend");
  const swatches = (name, br, show) => h("div", { class: "swatches" }, range(br.length + 1).map((b) =>
    h("span", {}, h("i", { class: `sw ${name}-${b + 1}`, "aria-hidden": "true" }),
      b === 0 ? h("span", {}, "0", h("span", { class: "sr" }, " to " + show(br[0]))) : b === br.length ? show(br[b - 1]) + "+" : h("span", {}, show(br[b - 1]), h("span", { class: "sr" }, " to " + show(br[b])))
    )));
  if (S.view === "people") {
    if (!D.presence) return fill(box, h("p", {}, "No people figures yet"));
    fill(box, h("p", { class: "key" }, "People in each hexagon ", chip(dayStatus())),
      swatches("people", presenceBreaks, num),
      S.dots && D.flows && S.day === "weekday" && h("div", { class: "marks" }, PURPOSES.map(([, text, k]) => h("span", {}, h("i", { class: "dot " + k, "aria-hidden": "true" }), text))));
  } else if (S.view === "gaps" && S.type) {
    const m = metricNow();
    fill(box, h("p", { class: "key" }, METRICS[m].key + " ", chip("estimated")),
      m === "score" ? swatches("gap", SCORE_BREAKS, String) : swatches("gap", gapBreaks(S.type, m), (v) => amount(v, unit(S.type), true)),
      h("div", { class: "marks" }, h("span", {}, h("i", { class: "dot shop", "aria-hidden": "true" }), "Existing"),
        S.changes.some((c) => c.kind === "hide" && c.type === S.type) && h("span", {}, h("i", { class: "dot off", "aria-hidden": "true" }), "Hidden by you"),
        S.changes.some((c) => c.kind === "add" && c.type === S.type) && h("span", {}, h("i", { class: "mine", "aria-hidden": "true" }), "Added by you"),
        m === "score" && h("span", {}, "No color: not scored")));
  } else {
    fill(box, h("p", { class: "key" }, "Empty spaces"),
      h("div", { class: "marks" }, h("span", {}, h("i", { class: "dot unit", "aria-hidden": "true" }), "Vacant unit"), h("span", {}, h("i", { class: "dot lot", "aria-hidden": "true" }), KINDS.vacant_lot),
        S.changes.some((c) => c.kind === "add") && h("span", {}, h("i", { class: "mine", "aria-hidden": "true" }), "Added by you")));
  }
}

/* ---------- 1. where people go ---------- */

const peopleRow = (hour = S.hour) => D.presence[S.day]?.[hour] || D.presence.weekday[hour];
const partsNow = () => D.presence.parts?.[S.day];
const dayStatus = () => (S.day === "weekend" ? D.presence.weekend_status : D.presence.status);
const sum = (row, list) => list.reduce((s, i) => s + (row?.[i] || 0), 0);

function place() {
  const c = selCell();
  if (c != null) return { name: `One hexagon in ${hoodOf(c)}`, list: [c] };
  if (S.sel?.kind === "hood" && hoods.has(S.sel.id)) return { name: S.sel.id, list: hoods.get(S.sel.id) };
  return { name: "Everywhere on the map", list: inside };
}
function tripsNow() {
  if (S.view !== "people" || S.day !== "weekday" || !S.dots || !D.flows?.trips) return [];
  const out = [];
  D.flows.trips.forEach(([from, to, people, purpose, profile], q) => {
    const now = people * (D.flows.profiles?.[profile]?.[S.hour] ?? 0);
    if (now > 0 && cells.lat[from] != null && cells.lat[to] != null && from !== to) out.push({ from, to, purpose, now, phase: (q * 0.618) % 1 });
  });
  out.sort((a, b) => b.now - a.now);
  const top = out.slice(0, 160), big = tripScale();
  for (const s of top) { const k = Math.sqrt(Math.min(1, s.now / big)); s.r = 1.6 + 2.6 * k; s.dots = 1 + Math.round(2 * k); }
  return top.filter((s) => s.now > big * 0.004);
}
let tripMax;
function tripScale() {
  return tripMax ??= D.flows.trips.reduce((m, t) => Math.max(m, t[2] * Math.max(0, ...(D.flows.profiles?.[t[4]] || []))), 0);
}

let ribbonFor = "";
function renderRibbon() {
  if (!D.presence) return;
  const box = $("ribbon"), p = place(), parts = partsNow(), key = S.day + "|" + p.name + "|" + p.list[0] + "|" + isDark();
  if (ribbonFor !== key) {
    ribbonFor = key;
    const totals = range(24).map((x) => sum(peopleRow(x), p.list)), top = Math.max(...totals, 1), peak = totals.indexOf(Math.max(...totals));
    const cols = range(24).map((x) => h("div", { class: "col", "data-hour": x, on: { click: () => setHour(x) } },
      h("div", { class: "bar", style: { height: (totals[x] / top) * 100 + "%" } },
        parts ? [...PARTS].reverse().map(([k]) => h("i", { class: k, style: { flex: String(sum(parts[k][x], p.list)) } })) : h("i", { class: "all", style: { flex: "1" } }))));
    fill(box,
      h("div", { class: "clock" },
        h("button", { class: "play", "data-key": "play", on: { click: togglePlay } }, h("span", { "aria-hidden": "true" })),
        h("output", { id: "hour", for: "hour-range" }),
        h("div", { class: "seg", role: "group", "aria-label": "Day" }, [["weekday", "Weekday"], ["weekend", "Weekend"]].map(([k, t]) =>
          h("button", { "aria-pressed": S.day === k, "data-key": "day-" + k, disabled: !D.presence[k], on: { click: () => { S.day = k; render(); } } }, t))),
        h("p", { class: "peak" }, `${p.name}. Busiest at ${hourName(peak)}: ${num(totals[peak])} people`)),
      h("div", { class: "daychart" },
        h("div", { class: "cols", "aria-hidden": "true" }, cols),
        h("input", { type: "range", id: "hour-range", min: 0, max: 23, step: 1, value: S.hour, "aria-label": "Hour of the day", "data-key": "hour", on: { input: (e) => { stop(); setHour(+e.target.value); } } }),
        h("div", { class: "ticks", "aria-hidden": "true" }, [0, 6, 12, 18].map((x) => h("span", {}, hourName(x))), h("span", {}, "11 pm")),
        h("p", { class: "coltip", hidden: true })));
    const tip = box.querySelector(".coltip"), wrap = box.querySelector(".cols");
    wrap.addEventListener("pointermove", (e) => {
      const x = e.target.closest(".col")?.dataset.hour;
      if (x == null || e.pointerType === "touch") return;
      tip.hidden = false;
      tip.textContent = `${hourName(+x)}: ${num(totals[x])}` + (parts ? ` (${PARTS.map(([k, t]) => num(sum(parts[k][x], p.list)) + " " + t.toLowerCase()).join(", ")})` : " people");
      tip.style.left = Math.min(wrap.clientWidth - tip.offsetWidth, Math.max(0, (+x + 0.5) / 24 * wrap.clientWidth - tip.offsetWidth / 2)) + "px";
    });
    wrap.addEventListener("pointerleave", () => { tip.hidden = true; });
  }
  $("hour").textContent = hourName(S.hour);
  const input = $("hour-range");
  input.value = S.hour;
  input.setAttribute("aria-valuetext", `${hourName(S.hour)}, about ${num(sum(peopleRow(), p.list))} people`);
  const play = box.querySelector(".play");
  play.setAttribute("aria-label", S.playing ? "Pause the day" : "Play the day");
  play.classList.toggle("on", S.playing);
  for (const c of box.querySelectorAll(".col")) c.classList.toggle("now", +c.dataset.hour === S.hour);
}
function setHour(x) { S.hour = (x + 24) % 24; if (S.view === "people") render(); }
let timer;
function stop() { clearInterval(timer); if (S.playing) { S.playing = false; renderRibbon(); } }
function togglePlay() {
  if (S.playing) return stop();
  S.playing = true;
  timer = setInterval(() => setHour(S.hour + 1), 1500);
  renderRibbon();
}

function peoplePanel() {
  if (!D.presence) return [h("h2", {}, "Where people go"), h("p", {}, "The people figures have not been published yet.")];
  const p = place(), total = sum(peopleRow(), p.list), parts = partsNow(), c = selCell();
  const split = parts && PARTS.map(([k, t]) => ({ k, t, v: sum(parts[k][S.hour], p.list) }));
  const whole = split ? split.reduce((s, x) => s + x.v, 0) || 1 : 1;
  const ranked = [...hoods].map(([name, list]) => ({ name, v: sum(peopleRow(), list) })).sort((a, b) => b.v - a.v);
  const shown = S.hoodsAll ? ranked : ranked.slice(0, 8);
  return [
    back(),
    h("h2", {}, p.name),
    h("p", { class: "hero" }, num(total)),
    h("p", { class: "sub" }, `people here at ${hourName(S.hour)} on a ${S.day} `, chip(dayStatus())),
    split ? [
      h("div", { class: "split", role: "img", "aria-label": split.map((x) => `${x.t} ${pct(x.v / whole)}`).join(", ") },
        split.filter((x) => x.v > 0).map((x) => h("span", { class: x.k, style: { flex: `${x.v} 0 0` }, title: `${x.t}: ${num(x.v)}` }))),
      h("ul", { class: "splitkey" }, split.map((x) => h("li", {}, h("i", { class: "dot " + x.k, "aria-hidden": "true" }), h("span", {}, x.t), h("b", {}, pct(x.v / whole)), h("span", { class: "mute" }, num(x.v)))))]
      : h("p", { class: "mute" }, "The split between home, work and visits is only worked out for weekdays."),
    c != null && h("dl", { class: "facts" },
      fact("Live here", num(cells.pop?.[c])), fact("Work here", num(cells.jobs?.[c])),
      fact("Middle household income", cells.median_income?.[c] == null ? "unknown" : "$" + exact(cells.median_income[c]))),
    c != null && addBox(c),
    D.flows && h("label", { class: "check" }, h("input", { type: "checkbox", checked: S.dots, "data-key": "dots", on: { change: (e) => { S.dots = e.target.checked; render(); } } }),
      h("span", {}, "Show the biggest trips as dots", h("small", {}, S.day === "weekend" ? "Trips are only worked out for weekdays." : "A sample of the largest trips, not every trip."))),
    h("h3", {}, `Busiest neighborhoods at ${hourName(S.hour)}`),
    rankList(shown.map((r) => ({ key: r.name, name: r.name, v: r.v, text: num(r.v), on: S.sel?.kind === "hood" && S.sel.id === r.name, go: () => { choose({ kind: "hood", id: r.name }); view?.fit(hoods.get(r.name)); } }))),
    moreHoods(ranked.length),
    h("details", { class: "table" }, h("summary", { "data-key": "table" }, "Show the whole day as a table"), dayTable(p, parts)),
  ];
}
function dayTable(p, parts) {
  return h("table", {}, h("caption", { class: "sr" }, `People by hour, ${p.name}, ${S.day}`),
    h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Hour"), h("th", { scope: "col" }, "People"), parts && PARTS.map(([, t]) => h("th", { scope: "col" }, t)))),
    h("tbody", {}, range(24).map((x) => h("tr", {}, h("th", { scope: "row" }, hourName(x)), h("td", {}, num(sum(peopleRow(x), p.list))), parts && PARTS.map(([k]) => h("td", {}, num(sum(parts[k][x], p.list))))))));
}

/* ---------- shared pieces ---------- */

const fact = (k, v) => h("div", {}, h("dt", {}, k), h("dd", { class: v === "unknown" ? "unknown" : null }, v));
const back = () => S.sel && h("button", { class: "link back", "data-key": "back", on: { click: () => choose(null) } }, "Back to all");
const moreHoods = (k) => k > 8 && h("button", { class: "link", "data-key": "more", on: { click: () => { S.hoodsAll = !S.hoodsAll; render(); } } }, S.hoodsAll ? "Show fewer" : `Show all ${k}`);

function rankList(rows) {
  const top = Math.max(...rows.map((r) => r.v || 0), 1e-9);
  return h("ol", { class: "rank" }, rows.map((r) => h("li", {}, h("button", { "data-key": "r-" + r.key, "aria-pressed": !!r.on, on: { click: r.go } },
    h("span", { class: "nm" }, r.name), h("span", { class: "val" }, r.text),
    h("span", { class: "track", "aria-hidden": "true" }, h("i", { style: { width: Math.max(0, (r.v || 0) / top) * 100 + "%" } }))))));
}

function typeSelect(value, onChange, key, all) {
  return h("select", { "data-key": key, on: { change: (e) => onChange(e.target.value) } },
    all && h("option", { value: "", selected: !value }, all), types.map((t) => h("option", { value: t, selected: t === value }, label(t))));
}
/** "Add a business here" for a hexagon or an empty space. */
function addBox(cell, space) {
  const sel = typeSelect(S.type, (t) => { S.type = t; render(); }, "add-type");
  sel.setAttribute("aria-label", "Type of business to add");
  return h("div", { class: "addbox" }, h("h3", {}, "Try a business here"),
    h("div", { class: "row" }, sel, h("button", { class: "gold", "data-key": "add", disabled: !canModel(S.type), on: { click: () => { const t = S.type; S.view = S.view === "people" ? "gaps" : S.view; addShop(t, cell, space); } } }, "Add it")),
    !canModel(S.type) && h("p", { class: "mute" }, "There are no demand figures for this type, so it cannot be tried."));
}

function whatIf() {
  if (!S.changes.length) return S.history.length ? h("div", { class: "whatif" }, h("div", { class: "row" }, h("h3", {}, "No changes now"), h("button", { "data-key": "undo", on: { click: undo } }, "Undo"))) : null;
  const latest = S.changes[S.changes.length - 1];
  const touched = [...new Set(S.changes.map((c) => c.type))];
  return h("section", { class: "whatif", "aria-label": "Your changes" },
    h("div", { class: "row" }, h("h3", {}, S.changes.length === 1 ? "Your change" : `Your ${S.changes.length} changes`),
      h("button", { "data-key": "undo", on: { click: undo } }, "Undo"),
      h("button", { "data-key": "reset", on: { click: () => commit([], "All changes removed.") } }, "Reset")),
    [...S.changes].reverse().map((c) => changeCard(c, c === latest)),
    touched.map((t) => {
      const now = sum(scenario(t).unmet, inside), was = sum(model.unmetPerCell(demandOf(t), basePull(t)), inside);
      return h("p", { class: "tot" }, `${label(t)}, not well served inside the map area: `, h("b", {}, amount(was, unit(t), true)), " before, ", h("b", {}, amount(now, unit(t))), " now ", chip("estimated"));
    }),
    inside.length < n && h("p", { class: "mute" }, "The amounts for each business also count people just outside the map area."));
}
function changeCard(c, open) {
  const e = effect(c), u = unit(c.type), add = c.kind === "add", w = e.draw || 1;
  const head = add ? `New ${lower(c.type)}, ${c.where}` : `Hidden: ${c.where}`;
  return h("details", { class: "change", open }, h("summary", {}, h("i", { class: add ? "mine" : "dot off", "aria-hidden": "true" }), h("span", {}, head), h("b", {}, amount(e.draw, u, true))),
    h("p", {}, add ? "It would draw about " : "It drew about ", h("b", {}, amount(e.draw, u)), ". ", chip("estimated")),
    h("div", { class: "split two", role: "img", "aria-label": `${pct(e.fromOthers / w)} ${add ? "taken from other businesses" : "goes to other businesses"}, ${pct(e.newlyServed / w)} ${add ? "newly served" : "no longer served"}` },
      h("span", { class: "taken", style: { flex: `${e.fromOthers} 0 0` } }), h("span", { class: "fresh", style: { flex: `${e.newlyServed} 0 0` } })),
    h("ul", { class: "splitkey" },
      h("li", {}, h("i", { class: "dot taken", "aria-hidden": "true" }), h("span", {}, add ? "Taken from others" : "Goes to others"), h("b", {}, pct(e.fromOthers / w)), h("span", { class: "mute" }, amount(e.fromOthers, u, true))),
      h("li", {}, h("i", { class: "dot fresh", "aria-hidden": "true" }), h("span", {}, add ? "Newly served" : "No longer served"), h("b", {}, pct(e.newlyServed / w)), h("span", { class: "mute" }, amount(e.newlyServed, u, true)))),
    e.rivals.length > 0 && [h("h4", {}, add ? "Would lose the most" : "Would gain the most"), h("ul", { class: "plain" }, e.rivals.map((r) => h("li", {}, h("span", {}, nameOf(r.o)), h("span", {}, amount(r.by, u, true)))))],
    thin(c.type) && h("p", { class: "mute" }, "Thin data: some existing businesses of this type may be missing, so this could be too high."),
    S.changes.length > 1 && h("p", { class: "mute" }, "Worked out with your other changes in place."),
    h("button", { class: "link", "data-key": "rm-" + c.id, on: { click: () => commit(S.changes.filter((x) => x !== c), "Removed.") } }, add ? "Remove it" : "Show it again"));
}

/* ---------- 2. what's missing ---------- */

function gapsPanel() {
  if (!S.type) return [h("h2", {}, "What’s missing"), h("p", {}, "The gap figures have not been published yet.")];
  const t = S.type, info = D.meta.types[t], m = metricNow(), v = values(t, m), locked = changed(t);
  const rows = [...hoods].map(([name, list]) => {
    if (m === "unmet") return { name, v: v ? sum(v, list) : null };
    let best = null;
    for (const i of list) if (v?.[i] != null && (best == null || v[i] > v[best])) best = i;
    return { name, v: best == null ? null : v[best], cell: best };
  }).sort((a, b) => (b.v ?? -1) - (a.v ?? -1));
  const shown = S.hoodsAll ? rows : rows.slice(0, 8);
  const lead = { score: "The best spot in each neighborhood, by gap score", unmet: "Total not well served in each neighborhood", new_outlet: "What a new one would draw at the best spot" }[m];
  const controls = [
    h("label", { class: "field" }, h("span", {}, "Type of business"), typeSelect(t, (x) => { S.type = x; if (S.sel?.kind === "outlet") S.sel = null; render(); }, "type")),
    h("fieldset", { class: "radios" }, h("legend", {}, "Color the map by"), Object.entries(METRICS).map(([k, x]) =>
      h("label", {}, h("input", { type: "radio", name: "metric", value: k, checked: m === k, disabled: k === "score" && locked, "data-key": "m-" + k, on: { change: () => { S.metric = k; render(); } } }), h("span", {}, x.label)))),
    locked && h("p", { class: "mute" }, "The gap score is only worked out for the city as it is today. After a change, the map shows recalculated demand instead."),
  ];
  const warning = thin(t) && h("p", { class: "warn" }, h("b", {}, "Thin data. "), `Many ${lower(t)} businesses may be missing from our sources. A gap here may be missing data, not a missing business.`);
  const card = S.sel?.kind === "outlet" ? outletCard(D.outlets[S.sel.id]) : selCell() != null ? cellCard(selCell()) : null;
  return [
    warning,
    // A selection comes first, so on a phone the answer shows without scrolling.
    card ? [whatIf(), card, controls] : [controls, whatIf(), h("p", { class: "hint" }, "Pick a hexagon to see what it lacks and try a business there. Pick a dot to see or hide that business.")],
    h("h3", {}, `${label(t)} gaps by neighborhood`),
    h("p", { class: "mute" }, lead + ". ", chip("estimated")),
    v ? rankList(shown.map((r) => ({ key: r.name, name: r.name, v: r.v, text: r.v == null ? "not scored" : m === "score" ? String(Math.round(r.v)) : amount(r.v, unit(t), true),
      on: r.cell != null && r.cell === selCell(), go: () => { const i = r.cell ?? hoods.get(r.name)[0]; choose({ kind: "cell", id: i }, [cells.lon[i], cells.lat[i]]); } }))) : h("p", { class: "mute" }, "Working it out…"),
    v && moreHoods(rows.length),
    h("p", { class: "mute" }, `Demand for this type: `, chip(info.status)),
    info.note && h("details", {}, h("summary", { "data-key": "demandnote" }, "How demand was worked out"), h("p", { class: "mute" }, info.note)),
    h("p", { class: "mute" }, verdict(D.validation, t)),
  ];
}
function cellCard(i) {
  const rows = topMissing(i);
  return h("section", { class: "card" }, back(), h("h2", {}, `One hexagon in ${hoodOf(i)}`),
    rows.length ? [h("p", { class: "mute" }, "Most missing here. The number is the gap score; the amount is what a new one would draw. ", chip("estimated")),
      h("ol", { class: "missing" }, rows.map(({ t, s }) => h("li", {},
        h("b", { class: "score" }, String(Math.round(s))),
        h("span", { class: "nm" }, label(t), h("small", {}, amount(drawNow(t, i), unit(t)) + (changed(t) ? ", after your changes" : "")), thin(t) && h("small", {}, THIN_SHORT)),
        h("button", { "data-key": "add-" + t, "aria-label": `Add ${an(t)} here`, disabled: !canModel(t), on: { click: () => addShop(t, i) } }, "Add")))),
    ] : h("p", { class: "mute" }, "This hexagon is not scored for any type. You can still try a business here."),
    addBox(i));
}
function outletCard(o) {
  const gone = S.changes.find((c) => c.kind === "hide" && c.outlet === o.id), ok = canModel(o.type) && o.cell >= 0 && o.cell < n;
  return h("section", { class: "card" }, back(), h("h2", {}, nameOf(o)),
    h("p", { class: "sub" }, `${label(o.type)}, on our list of existing businesses `, chip("measured")),
    ok && !gone && h("p", {}, "Its share of demand comes to about ", h("b", {}, amount(model.drawAt(cells, demandOf(o.type), scenario(o.type)?.W || basePull(o.type), o.cell, betaOf(o.type)), unit(o.type))), ". This is not its real sales. ", chip("estimated")),
    gone ? h("button", { "data-key": "hide", on: { click: () => commit(S.changes.filter((c) => c !== gone), "Shown again.") } }, "Show it again")
      : h("button", { "data-key": "hide", disabled: !ok, on: { click: () => hideShop(o) } }, "Hide it and see what happens"),
    h("button", { class: "link", "data-key": "tocell", on: { click: () => choose({ kind: "cell", id: o.cell }) } }, "See its hexagon"));
}

/* ---------- 3. empty spaces ---------- */

const fits = (s) => s.best || [];
const NOT_CHECKED = "Zoning not checked. Confirm with the City.";
/** Types a hexagon lacks most, by gap score. */
const topMissing = (i) => types.map((t) => ({ t, s: D.gaps?.[t]?.score?.[i] })).filter((r) => r.s != null).sort((a, b) => b.s - a.s).slice(0, 5);

function spaceList() {
  const f = S.spaceType, list = D.spaces.filter((s) => (S.spaceKind === "all" || s.kind === S.spaceKind) && (!f || fits(s).some((b) => b.type === f)));
  const rank = (s) => (f ? fits(s).find((b) => b.type === f)?.score : fits(s)[0]?.score) ?? -1;
  return list.sort((a, b) => rank(b) - rank(a));
}
function spacesPanel() {
  const one = S.sel?.kind === "space" && D.spaces.find((s) => s.id === S.sel.id);
  if (one) return [whatIf(), spaceCard(one)];
  const list = spaceList(), f = S.spaceType;
  return [
    h("h2", {}, "Empty spaces"),
    h("div", { class: "seg wide", role: "group", "aria-label": "Kind of space" }, [["all", "All"], ["vacant_unit", "Units"], ["vacant_lot", "Lots"]].map(([k, t]) =>
      h("button", { "aria-pressed": S.spaceKind === k, "data-key": "k-" + k, on: { click: () => { S.spaceKind = k; render(); } } }, t))),
    h("label", { class: "field" }, h("span", {}, "Good fit for"), typeSelect(f, (x) => { S.spaceType = x; render(); }, "spacetype", "Any business")),
    whatIf(),
    selCell() != null && h("section", { class: "card" }, back(), h("h2", {}, `One hexagon in ${hoodOf(selCell())}`), addBox(selCell())),
    h("p", { class: "mute" }, list.length ? `${list.length} ${list.length === 1 ? "space" : "spaces"}, best fit first. Check with the owner or the City that a space is really available.` : "No spaces match. Try another kind or business."),
    h("ul", { class: "spaces" }, list.slice(0, S.spacesShown).map((s) => {
      const b = f ? fits(s).find((x) => x.type === f) : fits(s)[0];
      return h("li", {}, h("button", { "data-key": "s-" + s.id, on: { click: () => choose({ kind: "space", id: s.id }, [s.lon, s.lat]) } },
        h("i", { class: "dot " + (s.kind === "vacant_lot" ? "lot" : "unit"), "aria-hidden": "true" }),
        h("span", { class: "nm" }, spaceName(s), h("small", {}, `${hoodOf(s.cell_index)}. ${kindText(s)}`)),
        h("span", { class: "val" }, b ? label(b.type) : "no suggestion", b && s.zoning_checked !== true && h("small", {}, "Zoning not checked"))));
    })),
    list.length > S.spacesShown && h("button", { class: "link", "data-key": "morespaces", on: { click: () => { S.spacesShown += 60; render(); } } }, "Show more"),
  ];
}
function spaceCard(s) {
  const best = fits(s);
  return h("section", { class: "card" }, back(), h("h2", {}, spaceName(s)),
    h("p", { class: "sub" }, `${kindText(s)}. ${hoodOf(s.cell_index)}.`),
    s.kind === "vacant_lot" && h("p", { class: "mute" }, "Being on the list does not prove the lot is empty today."),
    h("dl", { class: "facts" },
      h("div", {}, h("dt", {}, "Size"), h("dd", { class: s.size_sqft == null ? "unknown" : null }, s.size_sqft == null ? "unknown" : exact(s.size_sqft) + " sq ft ", s.size_sqft != null && chip(s.size_status))),
      fact("Rent", s.rent == null ? "unknown" : String(s.rent)), fact("Condition", s.condition == null ? "unknown" : String(s.condition)), fact("Zoning", s.zone == null ? "unknown" : String(s.zone))),
    h("h3", {}, "What could fit"),
    s.zoning_checked !== true && h("p", { class: "warn" }, h("b", {}, NOT_CHECKED)),
    best.length ? h("ol", { class: "missing" }, best.map((b) => h("li", {},
      h("b", { class: "score" }, b.score == null ? "–" : String(Math.round(b.score))),
      h("span", { class: "nm" }, label(b.type), h("small", {}, changed(b.type) ? amount(drawNow(b.type, s.cell_index), unit(b.type)) + ", after your changes" : amount(b.new_outlet, unit(b.type))), b.why && h("small", {}, b.why), thin(b.type) && h("small", {}, THIN_SHORT)),
      h("button", { "data-key": "add-" + b.type, "aria-label": `Add ${an(b.type)} here`, disabled: !canModel(b.type), on: { click: () => addShop(b.type, s.cell_index, s) } }, "Add"))))
      : h("p", { class: "mute" }, "We have no suggestion for this space."),
    best.length > 0 && h("p", { class: "mute" }, "The number is the gap score; the amount is what a new one would draw. ", chip("estimated")),
    addBox(s.cell_index, s),
    h("p", { class: "fine" }, `Found in: ${s.source || "unknown"}. Date: ${s.date || "unknown"}.`, s.evidence ? ` ${s.evidence}` : ""));
}

/* ---------- page controls ---------- */

function setView(v) { if (v !== "people") stop(); if (S.view !== v) { S.view = v; if (S.sel?.kind === "hood" || S.sel?.kind === "outlet" || (S.sel?.kind === "space" && v !== "spaces")) S.sel = null; $("tip").hidden = true; } render(); $("panel").scrollTo({ top: 0 }); }

function snap(to) {
  document.body.dataset.snap = to;
  $("sheet").style.removeProperty("height");
  $("handle").setAttribute("aria-label", { peek: "Results panel is small. Make it bigger", half: "Results panel is half open. Open it fully", full: "Results panel is open. Make it small" }[to]);
}

function openAbout() {
  fill($("about"), aboutContent(D, { check: selfCheck(), close: () => $("about").close() }));
  $("about").showModal();
  $("about").scrollTop = 0;
}
/** Does the page's own sum give the published figures? */
function selfCheck() {
  let worst = 0, tried = 0;
  for (const t of types) {
    const pub = D.gaps?.[t]?.unmet;
    if (!pub || !canModel(t)) continue;
    const mine = sum(model.unmetPerCell(demandOf(t), basePull(t)), inside), theirs = sum(pub, inside);
    if (theirs > 0) { worst = Math.max(worst, Math.abs(mine / theirs - 1)); tried++; }
  }
  return tried ? { worst, tried } : null;
}

function wireChrome() {
  const tabs = [...document.querySelectorAll("[role=tab]")];
  tabs.forEach((b, k) => {
    b.addEventListener("click", () => setView(b.dataset.view));
    b.addEventListener("keydown", (e) => {
      const to = { ArrowRight: k + 1, ArrowLeft: k - 1, Home: 0, End: 2 }[e.key];
      if (to == null) return;
      e.preventDefault();
      const next = tabs[(to + 3) % 3]; setView(next.dataset.view); next.focus();
    });
  });
  $("about-btn").addEventListener("click", openAbout);
  $("about").addEventListener("click", (e) => { if (e.target === $("about")) $("about").close(); });
  const repaint = () => { ribbonFor = ""; view?.setTheme(isDark()); render(); };
  $("theme-btn").addEventListener("click", () => {
    const next = isDark() ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("sac-theme", next); } catch { /* storage blocked */ }
    repaint();
  });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { if (!document.documentElement.dataset.theme) repaint(); });
  const area = (all) => { $("fit-core").setAttribute("aria-pressed", !all); $("fit-all").setAttribute("aria-pressed", all); view?.fit(all ? inside : core); };
  $("fit-core").addEventListener("click", () => area(false));
  $("fit-all").addEventListener("click", () => area(true));
  if (core.length === inside.length) document.querySelector(".areas").hidden = true;

  // Bottom sheet: drag the handle, or press it to step through three heights.
  const handle = $("handle"), sheet = $("sheet"), order = ["peek", "half", "full"];
  let from = null, moved = false;
  handle.addEventListener("pointerdown", (e) => { from = { y: e.clientY, h: sheet.offsetHeight }; moved = false; handle.setPointerCapture(e.pointerId); });
  handle.addEventListener("pointermove", (e) => {
    if (!from) return;
    if (Math.abs(e.clientY - from.y) > 5) { moved = true; sheet.classList.add("drag"); }
    if (moved) sheet.style.height = Math.max(90, Math.min(innerHeight * 0.88, from.h + from.y - e.clientY)) + "px";
  });
  const end = () => {
    if (!from) return;
    from = null; sheet.classList.remove("drag");
    if (moved) { const k = sheet.offsetHeight / innerHeight; snap(k < 0.36 ? "peek" : k < 0.68 ? "half" : "full"); }
  };
  handle.addEventListener("pointerup", end);
  handle.addEventListener("pointercancel", end);
  handle.addEventListener("click", () => { if (moved) { moved = false; return; } snap(order[(order.indexOf(document.body.dataset.snap) + 1) % 3]); });
  snap("half");
}

// Last, so that everything above is defined.
const loaded = await load();
if (!loaded.ok) showMissing(loaded.missing);
else start(loaded.data);
