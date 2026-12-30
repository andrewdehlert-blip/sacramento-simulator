import * as maplibregl from "../lib/maplibre-gl.mjs";

const BASE = { light: "https://tiles.openfreemap.org/styles/positron", dark: "https://tiles.openfreemap.org/styles/dark" };
const OSM = '<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap contributors</a>';
const EMPTY = { type: "FeatureCollection", features: [] };
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
export const ramp = (name) => [1, 2, 3, 4, 5, 6].map((i) => css(`--${name}-${i}`));

/** MapLibre map with our hexagons on a free background map that is allowed to fail. */
export function createMap({ cells, core, onPick, onHover, onNote, dark }) {
  const h3 = window.h3;
  const n = cells.ids.length;
  const hexes = { type: "FeatureCollection", features: [] };
  const byHood = new Map();
  for (let i = 0; i < n; i++) {
    if (!cells.in_area[i]) continue;
    let ring;
    try { ring = h3.cellToBoundary(cells.ids[i], true); } catch { continue; }
    hexes.features.push({ type: "Feature", id: i, properties: {}, geometry: { type: "Polygon", coordinates: [ring] } });
    const name = cells.neighborhood?.[i];
    if (name) byHood.set(name, [...(byHood.get(name) || []), i]);
  }
  const outlines = { type: "FeatureCollection", features: [] };
  const labels = [];
  for (const [name, list] of byHood) {
    outlines.features.push({ type: "Feature", properties: {}, geometry: { type: "MultiPolygon", coordinates: h3.cellsToMultiPolygon(list.map((i) => cells.ids[i]), true) } });
    const mean = (a) => list.reduce((s, i) => s + a[i], 0) / list.length;
    labels.push({ name, at: [mean(cells.lon), mean(cells.lat)] });
  }

  let isDark = dark, bins = [], fillRamp = "people", selected = null, hovered = null, baseOk = false;
  const points = { outlets: EMPTY, spaces: EMPTY, adds: EMPTY };
  const cache = {};

  // The street map brings its own OpenStreetMap credit; without it we show ours.
  const sources = (credit) => ({
    hex: { type: "geojson", data: hexes, ...(credit && { attribution: OSM }) },
    hoods: { type: "geojson", data: outlines },
    outlets: { type: "geojson", data: points.outlets },
    spaces: { type: "geojson", data: points.spaces },
    adds: { type: "geojson", data: points.adds },
  });
  const state = (k) => ["boolean", ["feature-state", k], false];
  const ownLayers = () => {
    const c = ramp(fillRamp), ink = css("--ink"), surface = css("--surface"), line = css("--hexline");
    return [
      { id: "hex-fill", type: "fill", source: "hex", paint: {
        "fill-color": ["match", ["to-number", ["feature-state", "b"], -1], 0, c[0], 1, c[1], 2, c[2], 3, c[3], 4, c[4], 5, c[5], "rgba(0,0,0,0)"],
        "fill-opacity": 0.74, "fill-antialias": false } },
      { id: "hex-line", type: "line", source: "hex", paint: { "line-color": line, "line-width": ["interpolate", ["linear"], ["zoom"], 10, 0.3, 14, 1] } },
      { id: "hood-line", type: "line", source: "hoods", layout: { "line-join": "round" }, paint: { "line-color": ink, "line-opacity": 0.55, "line-width": ["interpolate", ["linear"], ["zoom"], 10, 0.8, 14, 2] } },
      { id: "hex-hot", type: "line", source: "hex", paint: { "line-color": ink, "line-width": ["case", state("sel"), 4, state("hover"), 2, 0], "line-opacity": ["case", ["any", state("sel"), state("hover")], 1, 0] } },
    ];
  };
  const pointLayers = () => {
    const ink = css("--ink"), surface = css("--surface");
    const grow = (a, b) => ["interpolate", ["linear"], ["zoom"], 10, a, 13, (a + b) / 2, 16, b];
    return [
      { id: "outlets", type: "circle", source: "outlets", paint: {
        "circle-radius": grow(1.6, 7), "circle-color": ["case", ["get", "hidden"], surface, ink],
        "circle-stroke-width": grow(0.5, 2), "circle-stroke-color": ["case", ["get", "hidden"], ink, surface] } },
      { id: "spaces", type: "symbol", source: "spaces", layout: {
        "icon-image": ["concat", ["get", "kind"], ["case", ["get", "sel"], "-sel", ""]], "icon-size": grow(0.6, 1.15), "icon-allow-overlap": true, "icon-ignore-placement": true } },
      { id: "adds", type: "symbol", source: "adds", layout: { "icon-image": "added", "icon-size": grow(0.8, 1.2), "icon-allow-overlap": true, "icon-ignore-placement": true } },
    ];
  };

  const blank = () => ({ version: 8, sources: sources(true), layers: [
    { id: "background", type: "background", paint: { "background-color": css("--land") } }, ...ownLayers(), ...pointLayers()] });

  function merge(base) {
    const tint = { background: ["background-color", "--land"], water: ["fill-color", "--water"], park: ["fill-color", "--park"], landuse_park: ["fill-color", "--park"], landcover_wood: ["fill-color", "--park"] };
    const layers = base.layers.filter((l) => !/shield/.test(l.id)).map((l) => {
      const t = tint[l.id];
      if (t) { const { "fill-pattern": _, ...paint } = l.paint || {}; return { ...l, paint: { ...paint, [t[0]]: css(t[1]) } }; }
      // The dark style writes dark names, which vanish on our hexagons.
      if (isDark && l.type === "symbol" && l.layout?.["text-field"]) return { ...l, paint: { ...l.paint, "text-color": css("--ink"), "text-halo-color": css("--land"), "text-halo-width": 1.4, "text-halo-blur": 0 } };
      return l;
    });
    let at = 0;
    layers.forEach((l, i) => { if (/^(highway|railway|road)/.test(l.id) && l.type === "line") at = i + 1; });
    layers.splice(at, 0, ...ownLayers());
    return { ...base, sources: { ...base.sources, ...sources() }, layers: [...layers, ...pointLayers()] };
  }

  async function useBase() {
    const theme = isDark ? "dark" : "light";
    try {
      if (!cache[theme]) {
        const r = await fetch(BASE[theme], { signal: AbortSignal.timeout(9000) });
        if (!r.ok) throw new Error("style " + r.status);
        cache[theme] = await r.json();
      }
      if (theme !== (isDark ? "dark" : "light")) return;
      baseOk = true;
      onNote("");
      map.setStyle(merge(cache[theme]), { diff: false });
    } catch {
      noBase();
    }
  }
  function noBase() {
    baseOk = false;
    onNote("The street map could not load. The hexagons and neighborhoods still work.");
  }

  const bounds = (list) => {
    const b = new maplibregl.LngLatBounds();
    for (const i of list) { b.extend([cells.lon[i] - 0.0024, cells.lat[i] - 0.0019]); b.extend([cells.lon[i] + 0.0024, cells.lat[i] + 0.0019]); }
    return b;
  };
  const pad = () => {
    const el = map.getContainer(), sheet = document.getElementById("sheet");
    const over = getComputedStyle(sheet).display === "contents" ? 0 : Math.min(sheet.offsetHeight, el.clientHeight * 0.55);
    const top = over ? 118 : 70;
    return { top, left: 24, right: 24, bottom: over + 30 };
  };

  const map = new maplibregl.Map({
    container: "map", style: blank(), bounds: bounds(core), fitBoundsOptions: { padding: 40 },
    attributionControl: false, dragRotate: false, pitchWithRotate: false, touchPitch: false, minZoom: 8.5, maxZoom: 18,
    locale: { "Map.Title": "Map of Sacramento. Use the arrow keys to move, plus and minus to zoom, and Enter to pick the hexagon in the middle." },
  });
  map.touchZoomRotate.disableRotation();
  map.addControl(new maplibregl.AttributionControl({ compact: false }), "bottom-right");
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");

  map.on("styleimagemissing", (e) => { const im = icon(e.id); if (im && !map.hasImage(e.id)) map.addImage(e.id, im, { pixelRatio: 2 }); });
  map.on("style.load", () => { for (const id of ["vacant_unit", "vacant_lot", "added", "vacant_unit-sel", "vacant_lot-sel"]) if (!map.hasImage(id)) map.addImage(id, icon(id), { pixelRatio: 2 }); paintBins(); mark("sel", selected, true); });
  let tileErrors = 0;
  map.on("error", (e) => { 
    if (e.sourceId !== "openmaptiles") return;
    if (!map.getSource("openmaptiles")?.attribution) { noBase(); map.setStyle(blank(), { diff: false }); } // no tiles at all
    else if (++tileErrors === 3) noBase();
  });

  function icon(id) {
    const [kind, sel] = id.split("-");
    const color = { vacant_unit: css("--unit"), vacant_lot: css("--lot"), added: css("--gold") }[kind];
    if (!color) return null;
    const s = 56, c = document.createElement("canvas");
    c.width = c.height = s;
    const g = c.getContext("2d");
    const path = (r) => {
      g.beginPath();
      if (kind === "vacant_unit") g.arc(28, 28, r, 0, 7);
      else if (kind === "vacant_lot") g.rect(28 - r * 0.88, 28 - r * 0.88, r * 1.76, r * 1.76);
      else { g.moveTo(28, 28 - r * 1.25); g.lineTo(28 + r * 1.25, 28); g.lineTo(28, 28 + r * 1.25); g.lineTo(28 - r * 1.25, 28); g.closePath(); }
      g.fill();
    };
    g.fillStyle = kind === "added" || sel ? css("--ink") : css("--surface"); path(sel ? 23 : 18);
    if (sel) { g.fillStyle = css("--surface"); path(18); }
    g.fillStyle = color; path(14);
    if (kind === "added") { g.fillStyle = "#14231f"; g.fillRect(20, 26, 16, 4); g.fillRect(26, 20, 4, 16); }
    return g.getImageData(0, 0, s, s);
  }

  const ready = () => map.getSource("hex") && map.isStyleLoaded !== undefined;
  function paintBins() {
    if (!map.getLayer("hex-fill")) return;
    for (const f of hexes.features) map.setFeatureState({ source: "hex", id: f.id }, { b: bins[f.id] ?? -1 });
  }
  function mark(k, i, on) { if (i != null && ready()) map.setFeatureState({ source: "hex", id: i }, { [k]: on }); }

  function pickAt(point, reach = 6) {
    const box = [[point.x - reach, point.y - reach], [point.x + reach, point.y + reach]];
    const layers = ["adds", "spaces", "outlets"].filter((l) => map.getLayer(l));
    const top = map.queryRenderedFeatures(box, { layers });
    if (top.length) {
      const rank = (f) => layers.indexOf(f.layer.id);
      top.sort((a, b) => rank(a) - rank(b) || away(a) - away(b));
      return { kind: top[0].layer.id, id: top[0].properties.id };
    }
    const hex = map.getLayer("hex-fill") && map.queryRenderedFeatures(point, { layers: ["hex-fill"] })[0];
    return hex ? { kind: "cell", id: hex.id } : null;
    function away(f) { const p = map.project(f.geometry.coordinates); return Math.hypot(p.x - point.x, p.y - point.y); }
  }
  const setHover = (i) => { if (i === hovered) return; mark("hover", hovered, false); hovered = i; mark("hover", i, true); };

  map.on("click", (e) => { const hit = pickAt(e.point, matchMedia("(pointer: coarse)").matches ? 14 : 6); if (hit) onPick(hit); });
  map.on("mousemove", (e) => {
    const hit = pickAt(e.point, 4);
    setHover(hit?.kind === "cell" ? hit.id : null);
    map.getCanvas().style.cursor = hit ? "pointer" : "";
    onHover(hit, e.point);
  });
  map.on("mouseout", () => { setHover(null); onHover(null); });
  map.getCanvas().addEventListener("keydown", (e) => {
    if (e.key !== "Enter" && e.key !== " ") return;
    e.preventDefault();
    const hit = pickAt(map.project(map.getCenter()), 10);
    if (hit) onPick(hit);
  });
  new ResizeObserver(() => map.resize()).observe(map.getContainer());
  useBase();

  const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  return {
    map, labels,
    hasBase: () => baseOk,
    setBins(b, name) {
      bins = b;
      if (name !== fillRamp) {
        fillRamp = name;
        if (map.getLayer("hex-fill")) map.setPaintProperty("hex-fill", "fill-color", ownLayers()[0].paint["fill-color"]);
      }
      paintBins();
    },
    setPoints(which, features) {
      points[which] = { type: "FeatureCollection", features };
      map.getSource(which)?.setData(points[which]);
    },
    select(i) { mark("sel", selected, false); selected = i; mark("sel", i, true); },
    fit(list) { map.fitBounds(bounds(list), { padding: pad(), maxZoom: 15.5, duration: calm() ? 0 : 700 }); },
    show(lngLat, zoom = 13.8) {
      const p = pad();
      map.easeTo({ center: lngLat, zoom: Math.max(map.getZoom(), zoom), offset: [0, (p.top - p.bottom) / 2], duration: calm() ? 0 : 600 });
    },
    setTheme(d) { isDark = d; if (!baseOk || !cache[d ? "dark" : "light"]) map.setStyle(blank(), { diff: false }); useBase(); },
  };
}

export const point = (lon, lat, properties) => ({ type: "Feature", properties, geometry: { type: "Point", coordinates: [lon, lat] } });

/** Moving dots along the biggest trips, plus area names when the street map is missing. */
export function createOverlay({ canvas, view, cells }) {
  const g = canvas.getContext("2d");
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  let trips = [], running = false, colors = {};
  function size() {
    const r = canvas.parentElement.getBoundingClientRect(), d = Math.min(devicePixelRatio || 1, 2);
    if (canvas.width !== Math.round(r.width * d) || canvas.height !== Math.round(r.height * d)) { canvas.width = Math.round(r.width * d); canvas.height = Math.round(r.height * d); }
    g.setTransform(d, 0, 0, d, 0, 0);
    g.clearRect(0, 0, r.width, r.height);
  }
  function draw(t) {
    size();
    if (!view.hasBase()) {
      g.font = "600 13px 'Atkinson Hyperlegible Next', sans-serif"; g.textAlign = "center"; g.lineJoin = "round";
      g.strokeStyle = css("--surface"); g.fillStyle = css("--ink"); g.lineWidth = 4;
      for (const l of view.labels) { const p = view.map.project(l.at); g.strokeText(l.name, p.x, p.y); g.fillText(l.name, p.x, p.y); }
    }
    const still = motion.matches;
    for (const s of still ? trips.slice(0, 40) : trips) {
      const a = view.map.project([cells.lon[s.from], cells.lat[s.from]]), b = view.map.project([cells.lon[s.to], cells.lat[s.to]]);
      const len = Math.hypot(b.x - a.x, b.y - a.y) || 1;
      const cx = (a.x + b.x) / 2 - (b.y - a.y) * 0.16, cy = (a.y + b.y) / 2 + (b.x - a.x) * 0.16;
      const at = (k) => [(1 - k) ** 2 * a.x + 2 * k * (1 - k) * cx + k * k * b.x, (1 - k) ** 2 * a.y + 2 * k * (1 - k) * cy + k * k * b.y];
      if (still) {
        g.globalAlpha = 0.5; g.strokeStyle = colors[s.purpose]; g.lineWidth = Math.max(1, s.r / 2);
        g.beginPath(); g.moveTo(a.x, a.y); g.quadraticCurveTo(cx, cy, b.x, b.y); g.stroke(); g.globalAlpha = 1;
        dot(...at(1), s.r, s.purpose);
        continue;
      }
      const speed = 0.00006 * Math.min(2.5, Math.max(0.5, 260 / len));
      for (let q = 0; q < s.dots; q++) dot(...at((t * speed + s.phase + q / s.dots) % 1), s.r, s.purpose);
    }
  }
  function dot(x, y, r, purpose) {
    g.beginPath(); g.arc(x, y, r + 1.2, 0, 7); g.fillStyle = colors.ring; g.fill();
    g.beginPath(); g.arc(x, y, r, 0, 7); g.fillStyle = colors[purpose]; g.fill();
  }
  function loop(t) {
    draw(t);
    if (trips.length && !motion.matches && !document.hidden) requestAnimationFrame(loop); else running = false;
  }
  const kick = () => { if (!running) { running = true; requestAnimationFrame(loop); } };
  view.map.on("render", kick);
  document.addEventListener("visibilitychange", kick);
  motion.addEventListener("change", kick);
  return {
    kick,
    setTrips(list) {
      colors = { commute_out: css("--work"), commute_home: css("--home"), visit: css("--visit"), ring: css("--surface") };
      trips = list; kick();
    },
  };
}
