import { createMap, scoreOf } from "./map.js";
import { projector } from "./projector.js";
import { middleDrag, tiltButton } from "./camera.js";
import { createSites } from "./sites.js";
import { createBest } from "./best.js";
import { createBillboards } from "./billboards.js";
import { decode, whereIs } from "./people.js";
import { lightAt, SUNRISE, SUNSET } from "./light.js";

const $ = (id) => document.getElementById(id);
const DATA = "data/site/";
const load = async (f) => { const r = await fetch(DATA + f, { cache: "no-cache" }); if (!r.ok) throw new Error(`${f} did not load (${r.status})`); return r.json(); };
const COLORS = ["#35c2a6", "#f4b92f", "#ab9bff", "#ff7a5c"], DAYCOLORS = ["#0b8a74", "#c98500", "#6a55d8", "#dd4322"];
const LABEL = { resident: "Residents", worker: "Workers", student: "Students", visitor: "Visitors" };
const KINDS = Object.keys(LABEL);
const START = 240, END = 1680;
const SPEEDS = [[.5, "½×", "slow"], [1, "1×", "normal"], [3, "3×", "fast"]];
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
const S = { tab: "watch", t: 420, day: "weekday", playing: !calm, speed: 1, shade: "foot", show: [true, true, true, true], street: null };
let meta, streets, people = {}, M, dirty = true;

const clockText = (t) => { const h = Math.floor(t / 60) % 24, m = Math.floor(t % 60); return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "am" : "pm"}`; };
const hourText = (h) => `${h % 12 || 12} ${h % 24 < 12 ? "am" : "pm"}`;
function present(kind, t) {
  const a = meta.present[S.day][kind], x = ((t / 60 - .5) + 24) % 24, i = Math.floor(x), f = x - i;
  return a[i] * (1 - f) + a[(i + 1) % 24] * f;
}
function note(text) { $("note").textContent = text; $("note").hidden = !text; if (text) setTimeout(() => { $("note").hidden = true; }, 9000); }

// ---------------------------------------------------------------- drawing the people
const canvas = $("people"), ctx = canvas.getContext("2d");
const out = { x: 0, y: 0, moving: false, mode: 0 }, was = { x: 0, y: 0, moving: false, mode: 0 };
function resize() {
  const d = Math.min(devicePixelRatio || 1, 2);
  canvas.width = innerWidth * d; canvas.height = innerHeight * d; ctx.setTransform(d, 0, 0, d, 0, 0);
  drawSky(); dirty = true;
}
function drawPeople(light) {
  const W = innerWidth, H = innerHeight, P = projector(M.map), z = M.map.getZoom(), dark = light.night > .5, col = dark ? COLORS : DAYCOLORS;
  const r = Math.max(2.4, Math.min(6.5, 3.3 * 2 ** ((z - 14) * .5)));
  ctx.clearRect(0, 0, W, H);
  const still = [[], [], [], []], go = [[], [], [], []];
  for (const p of people[S.day]) {
    if (!S.show[p.kind] || !whereIs(p, S.t, out)) continue;
    P(out.x, out.y, out);
    if (!out.visible || out.sx < -20 || out.sy < -20 || out.sx > W + 20 || out.sy > H + 20) continue;
    if (!out.moving) { still[p.kind].push(out.sx, out.sy); continue; }
    const { sx, sy, mode } = out;
    let tx = sx, ty = sy;
    if (whereIs(p, S.t - (mode === 0 ? 1.6 : .22), was) && was.moving) { P(was.x, was.y, was); if (was.visible) { tx = was.sx; ty = was.sy; } }
    go[p.kind].push(sx, sy, tx, ty, mode);
  }
  for (let k = 0; k < 4; k++) {
    ctx.fillStyle = col[k]; ctx.globalAlpha = dark ? .62 : .5; ctx.beginPath();
    const s = still[k], q = r * .58;
    for (let i = 0; i < s.length; i += 2) { ctx.moveTo(s[i] + q, s[i + 1]); ctx.arc(s[i], s[i + 1], q, 0, 6.283); }
    ctx.fill();
  }
  ctx.lineCap = "round";
  for (let k = 0; k < 4; k++) {
    const g = go[k];
    ctx.strokeStyle = col[k]; ctx.globalAlpha = .5; ctx.lineWidth = r * .9; ctx.beginPath();
    for (let i = 0; i < g.length; i += 5) if (Math.hypot(g[i] - g[i + 2], g[i + 1] - g[i + 3]) < 160) { ctx.moveTo(g[i + 2], g[i + 3]); ctx.lineTo(g[i], g[i + 1]); }
    ctx.stroke();
    ctx.globalAlpha = 1; ctx.fillStyle = col[k]; ctx.strokeStyle = dark ? "#0c1b26" : "#fff"; ctx.lineWidth = 1; ctx.beginPath();
    for (let i = 0; i < g.length; i += 5) {
      if (g[i + 4] === 0 || g[i + 4] === 3) { ctx.moveTo(g[i] + r, g[i + 1]); ctx.arc(g[i], g[i + 1], r, 0, 6.283); } else ctx.rect(g[i] - r * .95, g[i + 1] - r * .95, r * 1.9, r * 1.9);
    }
    ctx.fill(); ctx.stroke();
  }
  ctx.globalAlpha = 1;
}

// ---------------------------------------------------------------- the sky clock
let skyBase = null;
function drawSky() {
  if (!meta) return;
  const c = $("sky-canvas"), d = Math.min(devicePixelRatio || 1, 2), W = c.clientWidth, H = c.clientHeight;
  if (!W) return;
  c.width = W * d; c.height = H * d;
  const g = c.getContext("2d"); g.setTransform(d, 0, 0, d, 0, 0);
  for (let x = 0; x < W; x++) {
    const L = lightAt(START + x / W * (END - START)), s = g.createLinearGradient(0, 0, 0, H);
    s.addColorStop(0, L.skyHigh); s.addColorStop(1, L.skyLow); g.fillStyle = s; g.fillRect(x, 0, 1.5, H);
  }
  // how many people are in the area, stacked by who they are, on one scale for both days
  const all = Object.values(meta.present), max = Math.max(...all.flatMap((p) => p.resident.map((_, h) => KINDS.reduce((s, k) => s + p[k][h], 0))));
  const n = 144, sum = new Array(n + 1).fill(0);
  KINDS.forEach((k, j) => {
    g.beginPath();
    for (let i = 0; i <= n; i++) g.lineTo(i / n * W, H - sum[i] / max * H * .8);
    for (let i = n; i >= 0; i--) { sum[i] += present(k, START + i / n * (END - START)); g.lineTo(i / n * W, H - sum[i] / max * H * .8); }
    g.closePath(); g.fillStyle = COLORS[j]; g.globalAlpha = .9; g.fill(); g.globalAlpha = 1;
  });
  g.font = "13px Atkinson, sans-serif"; g.textBaseline = "top";
  for (const h of W > 560 ? [6, 9, 12, 15, 18, 21, 24] : [6, 12, 18, 24]) {
    const x = (h * 60 - START) / (END - START) * W, day = lightAt(h * 60).night < .3;
    g.fillStyle = day ? "#12343b" : "#e9f3f1"; g.textAlign = "center"; g.fillText(hourText(h), x, 3);
  }
  skyBase = document.createElement("canvas"); skyBase.width = c.width; skyBase.height = c.height; skyBase.getContext("2d").drawImage(c, 0, 0);
  drawHand();
}
function drawHand() {
  if (!skyBase) return;
  const c = $("sky-canvas"), g = c.getContext("2d"), W = c.clientWidth, H = c.clientHeight, x = (S.t - START) / (END - START) * W;
  g.drawImage(skyBase, 0, 0, W, H);
  g.fillStyle = "rgba(18,52,59,.9)"; g.fillRect(x - 2.5, 0, 5, H); g.fillStyle = "#fff"; g.fillRect(x - 1, 0, 2, H);
  const sun = S.t > SUNRISE && S.t < SUNSET;
  g.beginPath(); g.arc(Math.min(W - 9, Math.max(9, x)), H - 12, 7.5, 0, 6.283); g.fillStyle = sun ? "#ffd84d" : "#f3f6ff"; g.fill(); g.lineWidth = 2; g.strokeStyle = "#12343b"; g.stroke();
}

// ---------------------------------------------------------------- panel
function renderWho() {
  $("who").innerHTML = KINDS.map((k, i) => `<li><button aria-pressed="${S.show[i]}" data-i="${i}"><i class="k${i}"></i><span>${LABEL[k]}</span><b></b></button></li>`).join("");
  $("who").onclick = (e) => { const b = e.target.closest("button"); if (!b) return; const i = +b.dataset.i; S.show[i] = !S.show[i]; b.setAttribute("aria-pressed", S.show[i]); dirty = true; };
  $("stands").textContent = `Estimated. Each dot stands for about ${people[S.day].standsFor} people. Circles walk or bike, squares drive or ride transit. Tap a group to hide it.`;
}
function updateWho() { [...$("who").querySelectorAll("b")].forEach((b, i) => { const v = `about ${(Math.round(present(KINDS[i], S.t) / 100) * 100).toLocaleString("en-US")}`; if (b.textContent !== v) b.textContent = v; }); }
const NOTES = {
  foot: "Estimated and barely tested. 0 to 100: a street at 80 is busier on foot than 80% of all street-hours in the city between 6 am and 10 pm.",
  car: "Estimated. Totals are roughly in line with the city’s own counts on average, and corrected with real counts street by street. Streets far from any count are less sure.",
  none: "",
};
function chooser(id, key, after) {
  $(id).addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    S[key] = b.dataset.v; [...$(id).children].forEach((q) => q.setAttribute("aria-checked", q === b)); after(); dirty = true;
  });
}
function renderStreet() {
  const box = $("street");
  if (S.street == null) { box.innerHTML = '<p class="hint">Tap a street to see its day.</p>'; return; }
  const row = streets.streets[S.street], name = streets.names[row[0]], cls = row[1], o = S.day === "saturday" ? 2 : 0, car = S.shade === "car" && cls <= 8;
  const v = car ? streets.car_shapes[row[8 + o]].map((q) => q * row[7 + o]) : streets.foot_shapes[row[4 + o]].map((q) => scoreOf(streets.foot_index, q * row[3 + o]));
  const inc = row[11] < 0 ? null : [row[11], row[12], Math.max(0, 100 - row[11] - row[12])];
  const h = Math.floor(S.t / 60) % 24, max = car ? Math.max(...v, 1) : 100, order = Array.from({ length: 24 }, (_, i) => (i + 4) % 24);
  const peak = order.reduce((a, b) => (v[b] > v[a] ? b : a));
  const busy = (x) => (x >= 95 ? "very busy" : x >= 80 ? "busy" : x >= 55 ? "steady" : x >= 30 ? "quiet" : "very quiet");
  const e = document.createElement("div");
  e.innerHTML = `<h2><span></span><button class="close">Clear</button></h2>
    <svg id="bars" viewBox="0 0 272 74" role="img" aria-label="${car ? "Cars" : "Foot traffic"} by hour${Math.max(...v) < 1 ? ", almost none" : `, busiest at ${hourText(peak)}`}">${order.map((q, i) => `<rect class="bar${q === h ? " now" : ""}" x="${(i * 11.33 + 1).toFixed(1)}" width="9.3" y="${(56 - v[q] / max * 54).toFixed(1)}" height="${Math.max(1, v[q] / max * 54).toFixed(1)}"/>`).join("")}
    ${[[2, "6 am"], [8, "noon"], [14, "6 pm"], [20, "midnight"]].map(([i, s]) => `<text x="${i * 11.33 + 5.6}" y="70" text-anchor="middle">${s}</text>`).join("")}</svg>
    <p class="fine">${Math.max(...v) < 1 ? `The simulation puts almost no ${car ? "cars" : "one on foot"} here on this day.` : car ? `Cars at ${hourText(h)}: ${v[h] >= max * .75 ? "near its busiest" : v[h] >= max * .4 ? "moderate" : "light"} for this street. Busiest at ${hourText(peak)}.`
      : `Foot traffic at ${hourText(h)}: <strong>${v[h]} of 100</strong>, ${busy(v[h])}. Busiest at ${hourText(peak)}.`}${!car && inc && Math.max(...v) >= 1 ? ` Walkers by household income: ${inc[0]}% under $50,000, ${inc[1]}% $50,000 to $124,999, ${inc[2]}% above.` : ""} ${car ? "Estimated." : "Estimated, barely tested."}</p>`;
  e.querySelector("h2 span").textContent = name || (cls >= 9 ? "Path" : "Unnamed street");
  e.querySelector(".close").onclick = () => { S.street = null; M.pick(null); renderStreet(); };
  box.replaceChildren(e);
}

// ---------------------------------------------------------------- the clock
function setPlaying(on) {
  S.playing = on;
  $("play").setAttribute("aria-label", on ? "Pause" : "Play");
  $("play-icon").setAttribute("d", on ? "M6 4h4v16H6zM14 4h4v16h-4z" : "M7 4l13 8-13 8z");
}
let lastFrame = 0, lastHour = "", lastNight = null;
function frame(now) {
  const dt = Math.min(100, now - lastFrame); lastFrame = now;
  if (S.playing) { S.t += dt / 1000 * 9 * S.speed; if (S.t >= END) S.t = START; dirty = true; }
  if (dirty) {
    dirty = false;
    const light = M.light(S.t), hour = Math.floor(S.t / 60) % 24, night = light.night > .5, key = [S.day, hour, S.shade].join();
    if (key !== lastHour || night !== lastNight) { M.shade(S.shade, S.day, hour, night); if (key !== lastHour) renderStreet(); lastHour = key; lastNight = night; sites?.night(night); }
    drawPeople(light); drawHand(); updateWho(); boards?.tick(S.day, hour);
    const s = clockText(S.t); if ($("time").textContent !== s) { $("time").textContent = s; $("scrub").value = S.t; $("scrub").setAttribute("aria-valuetext", s); }
  }
  requestAnimationFrame(frame);
}

async function loadPeople(day) {
  if (people[day]) return;
  const f = await load(`people_${day}.json`), list = decode(f); list.standsFor = f.stands_for; people[day] = list;
}
async function start() {
  const [a, b] = await Promise.all([load("meta.json"), load("streets.json"), loadPeople("weekday")]);
  meta = a; streets = b;
  const place = meta.area === "city" ? "city" : "area";
  $("who-h").textContent = `People in the ${place} now`;
  M = await createMap({ meta, streets, onNote: note, onStreet: (id) => { if (S.tab === "sites") return sites?.pick(null); if (S.tab === "best") return; S.street = id; M.pick(id); renderStreet(); if (id != null) { openPanel(true); $("street").scrollIntoView({ block: "nearest" }); } } });
  $("built").textContent = `Data gathered ${meta.built}. Bus and light rail times are for ${meta.transit_dates.weekday} and ${meta.transit_dates.saturday}.`;
  renderWho(); $("shade-note").textContent = NOTES.foot;
  load("billboards.json").then((d) => { boards = createBillboards({ map: M.map, data: d, streets, onPick: () => openPanel(true) }); boards.tab(S.tab === "watch"); dirty = true; }).catch((e) => { console.error(e); $("boards-note").textContent = "The billboards didn’t load. Reload the page to try again."; });
  chooser("shade", "shade", () => { $("shade-note").textContent = NOTES[S.shade]; $("key").hidden = S.shade === "none"; });
  $("day").addEventListener("click", async (e) => {
    const b = e.target.closest("button"); if (!b) return;
    try { await loadPeople(b.dataset.v); } catch { return note("That day didn’t load. Check your connection and try again."); }
    S.day = b.dataset.v; [...$("day").children].forEach((q) => q.setAttribute("aria-checked", q === b)); drawSky(); renderWho(); dirty = true;
  });
  $("view").onclick = (e) => { const b = e.target.closest("button"); if (!b) return; [...$("view").children].forEach((q) => q.setAttribute("aria-checked", q === b)); M.fit(b.dataset.v); };
  const c = meta.checks, k = c.cars_against_city_counts;
  if (k) {
    const pc = (v) => `${Math.round(v * 100)}%`;
    $("car-check").textContent = `The simulation is corrected with the city’s counts and federal highway records. Checked at ${k.places_tested} places in neighborhoods kept out of the tuning, it comes to about ${pc(k.share_of_counted_cars)} of the city’s counts at the middle place, and ${pc(k.within_factor_2)} of places are within half to double the real number.${k.core_share_of_counted_cars ? ` In Downtown and Midtown it is about ${pc(k.core_share_of_counted_cars)} at ${k.core_places_tested} places,` : ""}`;
  }
  const w = c.foot_against_counts;
  if (w) $("foot-check").textContent = `Only ${w.places.length} intersections have counts we can use, from 2013 to 2017. At the middle one we show ${Math.round(w.share_of_counted * 100)}% of the people counted, and ${Math.round(w.within_factor_2 * 100)}% of hours are within half to double. So real sidewalks are probably busier than shown, and the order of streets matters more than the numbers.`;
  load("accuracy.json").then((a) => document.querySelectorAll(".match-rate").forEach((q) => { q.textContent = `${a.all.matched} of ${a.all.shops}`; })).catch(() => {});
  $("left-out").textContent = `about ${(Math.round(c.jobs_in_area_held_by_people_beyond_the_region / 100) * 100).toLocaleString("en-US")}`;
  $("matched").textContent = `${c.simulated_people.toLocaleString("en-US")} simulated people against ${c.census_people.toLocaleString("en-US")} in the Census, for the same ${c.block_groups_simulated} block groups.`;
  $("play").onclick = () => setPlaying(!S.playing);
  $("scrub").oninput = (e) => { S.t = +e.target.value; setPlaying(false); dirty = true; };
  $("speed").onclick = () => { const i = (SPEEDS.findIndex((x) => x[0] === S.speed) + 1) % SPEEDS.length; S.speed = SPEEDS[i][0]; $("speed").textContent = SPEEDS[i][1]; $("speed").setAttribute("aria-label", `Speed: ${SPEEDS[i][2]}. Change speed`); };
  $("about-open").onclick = () => $("about").showModal();
  $("panel-toggle").onclick = () => openPanel($("panel-toggle").getAttribute("aria-expanded") !== "true");
  M.map.on("move", () => { dirty = true; }); addEventListener("resize", resize);
  middleDrag(M.map); tiltButton(M.map);
  $("tabs").onclick = (e) => { const b = e.target.closest("button"); if (b) openTab(b.dataset.v); };
  openPanel(innerWidth > 720); setPlaying(S.playing); resize();
  document.documentElement.dataset.ready = "1";
  document.fonts?.ready.then(drawSky);
  requestAnimationFrame((t) => { lastFrame = t; frame(t); });
}
let sites = null, best = null, loading = null, boards = null;
async function openTab(tab) {
  S.tab = tab; openPanel(true);
  [...$("tabs").children].forEach((q) => q.setAttribute("aria-selected", q.dataset.v === tab));
  $("watch").hidden = tab !== "watch"; $("sites").hidden = tab !== "sites"; $("best").hidden = tab !== "best"; $("panel-toggle").textContent = { watch: "People", best: "Best spaces", sites: "Spaces and lots" }[tab];
  canvas.classList.toggle("dim", tab !== "watch"); boards?.tab(tab === "watch"); $("panel-body").scrollTo({ top: 0 });
  if (tab !== "watch" && !best) {
    try {
      loading ??= Promise.all(["storefronts.json", "land.json", "site_scores.json", "accuracy.json"].map(load));
      const [storefronts, land, scores, accuracy] = await loading;
      sites ??= createSites({ map: M.map, data: { storefronts, land, scores }, note });
      best ??= createBest({ sites, data: { scores, accuracy }, limitsText: sites.limitsText, toSites: () => { openTab("sites"); document.querySelector(".limits").open = true; } });
      M.fit("core"); [...$("view").children].forEach((q) => q.setAttribute("aria-checked", q.dataset.v === "core"));
    } catch (e) { console.error(e); loading = null; return note("The lots didn’t load. Check your connection and try again."); }
  }
  if (S.tab !== "best") best?.open(false); sites?.open(S.tab === "sites"); if (S.tab === "best") { sites?.pick(null); best?.open(true); } lastNight = null; dirty = true;
}
function openPanel(on) { $("panel-toggle").setAttribute("aria-expanded", on); }
start().catch((e) => { console.error(e); $("note").textContent = `The simulator could not start: ${e.message}. Reload the page to try again.`; $("note").hidden = false; });
