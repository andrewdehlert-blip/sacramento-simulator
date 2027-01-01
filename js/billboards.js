// Billboards: every one mapped in the city, with the simulated cars passing it this hour and over the day.
import { scoreOf } from "./map.js";

const $ = (id) => document.getElementById(id), SEEN_M = 120; // assumed: a sign is read from the busiest street within 120 m
const el = (t, c, x) => { const e = document.createElement(t); if (c) e.className = c; if (x != null) e.textContent = x; return e; };
const KX = 111320 * Math.cos(38.57 * Math.PI / 180), KY = 110950;
const nice = (n) => { const k = n >= 10000 ? 1000 : n >= 1000 ? 100 : n >= 100 ? 10 : 1; return (Math.round(n / k) * k).toLocaleString("en-US"); };

export function createBillboards({ map, data, streets, onPick }) {
  const list = data.billboards.map((b) => ({ ...b, ...street(b) })).sort((a, b) => b.weekday - a.weekday);
  let on = true, tab = true, picked = null, last = "";

  /** The busiest street near enough to read the sign from. */
  function street(b) {
    let best = null;
    streets.streets.forEach((r) => {
      if (r[1] > 8 || best && r[7] <= best[7]) return;
      const p = r[2]; let x = 0, y = 0, px, py;
      for (let i = 0; i < p.length; i += 2) {
        x += p[i]; y += p[i + 1]; const ax = (x / 1e5 - b.lon) * KX, ay = (y / 1e5 - b.lat) * KY;
        if (i === 0 && Math.hypot(ax, ay) > 6000) return;
        if (i) { const dx = ax - px, dy = ay - py, t = Math.max(0, Math.min(1, -(px * dx + py * dy) / (dx * dx + dy * dy || 1))); if (Math.hypot(px + dx * t, py + dy * t) <= SEEN_M) { best = r; return; } }
        px = ax; py = ay;
      }
    });
    return best ? { road: streets.names[best[0]] || (best[1] === 0 ? "Freeway" : best[1] === 8 ? "Freeway ramp" : "Unnamed street"), row: best, weekday: best[7], saturday: best[9] } : { road: null, row: null, weekday: 0, saturday: 0 };
  }
  const now = (b, day, h) => { const o = day === "saturday" ? 2 : 0; return b.row ? streets.car_shapes[b.row[8 + o]][h] * b.row[7 + o] : 0; };
  const walk = (b, day, h) => { const o = day === "saturday" ? 2 : 0; return b.row && b.row[1] !== 0 && b.row[1] !== 8 ? scoreOf(streets.foot_index, streets.foot_shapes[b.row[4 + o]][h] * b.row[3 + o]) : null; };

  // ------------------------------------------------------------ map
  const W = 30, H = 30, draw = (name, edge) => {
    const c = document.createElement("canvas"); c.width = W * 2; c.height = H * 2; const g = c.getContext("2d"); g.scale(2, 2);
    const shape = () => { g.fillRect(9, 17, 3, 11); g.fillRect(18, 17, 3, 11); g.fillRect(3, 4, 24, 14); };
    g.fillStyle = edge; for (const [x, y] of [[-2, 0], [2, 0], [0, -2], [0, 2], [-1.4, -1.4], [1.4, 1.4], [1.4, -1.4], [-1.4, 1.4]]) { g.save(); g.translate(x, y); shape(); g.restore(); }
    g.fillStyle = "#10262c"; shape(); g.fillStyle = "#f4b92f"; g.fillRect(5, 6, 20, 10); g.fillStyle = "#10262c"; g.fillRect(8, 8.5, 9, 1.8); g.fillRect(8, 12, 13, 1.8);
    map.addImage(name, g.getImageData(0, 0, W * 2, H * 2), { pixelRatio: 2 });
  };
  draw("billboard", "#ffffff"); draw("billboard-on", "#cf3f56");
  const shapes = () => ({ type: "FeatureCollection", features: list.map((b) => ({ type: "Feature", properties: { img: b.id === picked ? "billboard-on" : "billboard", top: b.id === picked ? 1 : 0 }, geometry: { type: "Point", coordinates: [b.lon, b.lat] } })) });
  map.addSource("billboards", { type: "geojson", data: shapes() });
  map.addLayer({ id: "billboards", type: "symbol", source: "billboards", layout: { "icon-image": ["get", "img"], "icon-anchor": "bottom", "icon-allow-overlap": true, "icon-ignore-placement": true, "icon-size": ["interpolate", ["linear"], ["zoom"], 10, .7, 14, 1], "symbol-sort-key": ["get", "top"] } });
  const see = () => map.setLayoutProperty("billboards", "visibility", on && tab ? "visible" : "none");
  const box = map.getCanvasContainer(); let touch = false;
  box.addEventListener("pointerdown", (e) => { touch = e.pointerType === "touch"; }, true);
  box.addEventListener("click", (e) => { // before the map's own click, so a street underneath isn't picked
    if (!on || !tab) return;
    const r = box.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top, reach = touch ? 22 : 15;
    const hit = list.map((b) => { const q = map.project([b.lon, b.lat]); return [b.id, Math.abs(q.x - x), Math.abs(q.y - 14 - y)]; }).filter((q) => q[1] <= reach && q[2] <= reach).sort((a, b) => a[1] + a[2] - b[1] - b[2])[0];
    if (hit) { e.boardHit = true; pick(hit[0]); onPick?.(); $("boards").querySelector(`[data-id="${hit[0]}"]`)?.scrollIntoView({ block: "center" }); }
  }, true);

  // ------------------------------------------------------------ panel
  $("n-boards").textContent = list.length;
  $("sw-boards").onchange = (e) => { on = e.target.checked; $("boards").hidden = !on; see(); };
  for (const b of list) {
    const li = el("li"), q = el("button"); li.dataset.id = b.id; q.append(el("span", "name", b.road ? `By ${b.road}` : "No street nearby"), el("b"), el("small")); q.title = "Show on the map";
    q.onclick = () => { pick(b.id); map.flyTo({ center: [b.lon, b.lat], zoom: Math.max(map.getZoom(), 15), offset: innerWidth > 720 ? [-150, -60] : [0, -innerHeight * .24] }); };
    li.append(q); $("boards").append(li);
  }
  $("boards-note").textContent = `Estimated. Cars both ways on the busiest street within ${SEEN_M} meters (assumed), so fewer face the sign. Only billboards on OpenStreetMap (${data.date}) are here, and many are surely missing.`;
  function pick(id) { picked = picked === id ? null : id; map.getSource("billboards").setData(shapes()); last = ""; for (const li of $("boards").children) li.firstChild.setAttribute("aria-pressed", li.dataset.id === picked); }
  return {
    tab(yes) { tab = yes; see(); },
    /** Follow the clock. */
    tick(day, hour) {
      if (last === day + hour) return; last = day + hour;
      for (const li of $("boards").children) {
        const b = list.find((q) => q.id === li.dataset.id), f = walk(b, day, hour);
        li.querySelector("b").textContent = `${nice(now(b, day, hour))} cars this hour`;
        li.querySelector("small").textContent = `About ${nice(b[day])} on a ${day === "saturday" ? "Saturday" : "weekday"}${f == null ? "" : `. Foot traffic ${f} of 100, barely tested`}`;
      }
    },
    list,
  };
}
