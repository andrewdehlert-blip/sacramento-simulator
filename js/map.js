import * as maplibregl from "../lib/maplibre-gl.mjs";
import { lightAt, SUNRISE, SUNSET } from "./light.js";

maplibregl.setWorkerUrl?.(new URL("../lib/maplibre-gl-worker.mjs", import.meta.url).href);
// The background map is one file in this project (tiles/sacramento.pmtiles). The browser reads only the parts it needs.
const HERE = document.baseURI.replace(/[^/]*(?:[?#].*)?$/, ""), TILES = `${HERE}tiles/sacramento.pmtiles`, COVERS = [[-121.96, 38.18], [-120.96, 38.95]];
maplibregl.addProtocol("pmtiles", new window.pmtiles.Protocol().tile);
/** Is the file there, and does the server hand out parts of it? */
async function haveTiles() {
  try {
    const r = await fetch(TILES, { headers: { Range: "bytes=0-6" }, signal: AbortSignal.timeout(8000) });
    if (r.status !== 206) { r.body?.cancel(); return false; }
    return (await r.text()).startsWith("PMTiles");
  } catch { return false; }
}
const OSM = '<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap contributors</a>';
const SOLID = .82, SEE_THROUGH = .55; // how solid buildings look from straight above, and at the steepest tilt
const w = (...s) => ["interpolate", ["exponential", 1.5], ["zoom"], ...s];
const walls = (c) => { const [a, b] = [c.building, c.label].map((q) => q.match(/\d+/g).map(Number)); return `rgb(${a.map((v, i) => Math.round(v + (b[i] - v) * .13)).join(",")})`; }; // a step away from the ground, so roofs stand out
const HEIGHT = (key, none) => ["interpolate", ["linear"], ["zoom"], 13, 0, 14.4, ["coalesce", ["get", key], none]]; // buildings rise as you come closer
const isRoad = (...c) => ["match", ["get", "class"], c, true, false];

/** Streets saved with the page. They carry the shading, and stand in for the background map if it can't load. */
function streetShapes(rows) {
  return { type: "FeatureCollection", features: rows.map(([, cls, p, wf, wfs, sf, sfs, wc, wcs, sc, scs], id) => {
    const at = []; let x = 0, y = 0;
    for (let i = 0; i < p.length; i += 2) { x += p[i]; y += p[i + 1]; at.push([x / 1e5, y / 1e5]); }
    return { type: "Feature", id, properties: { cls, wf, wfs, sf, sfs, wc, wcs, sc, scs }, geometry: { type: "LineString", coordinates: at } };
  }) };
}

export async function createMap({ meta, streets, onStreet, onNote }) {
  const L = lightAt(420), [x0, y0, x1, y1] = meta.bounds, core = meta.core || meta.bounds;
  const tiles = await haveTiles();
  if (!tiles) onNote("The background map didn’t load, so only the streets are drawn.");
  const own = { streets: { type: "geojson", data: streetShapes(streets.streets), attribution: tiles ? "" : OSM },
    outline: { type: "geojson", data: { type: "Feature", properties: {}, geometry: { type: "MultiPolygon", coordinates: meta.outline.map((r) => [r]) } } },
    hoods: { type: "geojson", data: { type: "FeatureCollection", features: meta.hoods.map((h) => ({ type: "Feature", properties: { name: h.name, size: h.size || 1 }, geometry: { type: "Point", coordinates: h.at } })) } } };
  const V = (id, type, layer, rest) => ({ id, type, source: "osm", "source-layer": layer, ...rest });
  const font = ["Noto Sans Regular"], bold = ["Noto Sans Bold"];
  const base = !tiles ? [] : [
    V("park", "fill", "park", { paint: { "fill-color": L.park } }),
    V("green", "fill", "landcover", { filter: ["match", ["get", "class"], ["grass", "wood"], true, false], paint: { "fill-color": L.park } }),
    V("water", "fill", "water", { paint: { "fill-color": L.water } }),
    V("road-minor", "line", "transportation", { minzoom: 12, filter: isRoad("minor", "service"), layout: { "line-cap": "round" }, paint: { "line-color": L.minor, "line-width": w(12, .6, 15, 5, 18, 22) } }),
    V("road-major", "line", "transportation", { filter: isRoad("primary", "secondary", "tertiary", "trunk"), layout: { "line-cap": "round" }, paint: { "line-color": L.major, "line-width": w(11, .8, 15, 8, 18, 30) } }),
    V("road-freeway", "line", "transportation", { filter: isRoad("motorway"), layout: { "line-cap": "round" }, paint: { "line-color": L.major, "line-width": w(9, 1, 15, 12, 18, 40) } }),
    V("rail", "line", "transportation", { minzoom: 13, filter: isRoad("rail", "transit"), paint: { "line-color": L.building, "line-width": 1.5, "line-dasharray": [3, 2] } }),
  ];
  const top = !tiles ? [] : [
    V("building", "fill-extrusion", "building", { minzoom: 13, paint: { "fill-extrusion-color": walls(L), "fill-extrusion-height": HEIGHT("render_height", 5), "fill-extrusion-base": HEIGHT("render_min_height", 0), "fill-extrusion-opacity": SOLID, "fill-extrusion-opacity-transition": { duration: 0 } } }),
    { id: "picked-through", type: "line", source: "streets", filter: ["==", ["id"], -1], layout: { "line-cap": "round" }, paint: { "line-color": "#f4b92f", "line-width": w(12, 2, 15, 4, 18, 8), "line-opacity": .75 } }, // shows a picked street behind buildings
    V("street-name", "symbol", "transportation_name", { minzoom: 14, layout: { "symbol-placement": "line", "text-field": ["get", "name"], "text-font": font, "text-size": w(14, 11, 18, 15) }, paint: { "text-color": L.label, "text-halo-color": L.halo, "text-halo-width": 1.6 } }),
    V("water-name", "symbol", "water_name", { layout: { "text-field": ["get", "name"], "text-font": ["Noto Sans Italic"], "text-size": 13 }, paint: { "text-color": L.label, "text-halo-color": L.halo, "text-halo-width": 1.2 } }),
    { id: "hood-name", type: "symbol", source: "hoods", maxzoom: 15.2, layout: { "symbol-sort-key": ["-", ["get", "size"]], "text-field": ["get", "name"], "text-font": bold, "text-size": w(10, 11.5, 12, 12.5, 15, 17), "text-max-width": 8, "text-padding": 10 }, paint: { "text-color": L.label, "text-halo-color": L.halo, "text-halo-width": 2 } },
  ];
  const map = new maplibregl.Map({
    container: "map", bounds: [[x0, y0], [x1, y1]], fitBoundsOptions: { padding: pad() }, minZoom: 9.3, maxZoom: 18.5, maxPitch: 60, dragRotate: true, attributionControl: false,
    maxBounds: COVERS,
    style: { version: 8, ...(tiles && { glyphs: `${HERE}lib/glyphs/{fontstack}/{range}.pbf` }),
      sources: { ...(tiles && { osm: { type: "vector", url: `pmtiles://${TILES}`, attribution: `<a href="https://openmaptiles.org" target="_blank" rel="noopener">© OpenMapTiles</a> ${OSM}` } }), ...own },
      layers: [{ id: "land", type: "background", paint: { "background-color": L.land } }, ...base,
        { id: "outline", type: "line", source: "outline", paint: { "line-color": L.label, "line-opacity": .5, "line-width": 1.5, "line-dasharray": [2, 2] } },
        { id: "own", type: "line", source: "streets", layout: { "line-cap": "round" }, paint: { "line-color": L.minor, "line-width": w(10, .4, 12, .8, 15, 3, 18, 12), "line-opacity": tiles ? 0 : 1 } },
        { id: "flow", type: "line", source: "streets", layout: { "line-cap": "butt", "line-join": "round" }, paint: { "line-color": "#456", "line-width": 1 } },
        { id: "picked", type: "line", source: "streets", filter: ["==", ["id"], -1], layout: { "line-cap": "round" }, paint: { "line-color": "#f4b92f", "line-width": w(12, 4, 15, 9, 18, 20) } },
        ...top] },
  });
  map.addControl(new maplibregl.AttributionControl({ compact: innerWidth < 900 }), "bottom-right");
  map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "bottom-left");
  await new Promise((ok) => map.once("style.load", ok)); // don't wait for every tile

  map.on("click", (e) => {
    if (e.originalEvent.siteHit || e.originalEvent.boardHit) return; // a lot was clicked, not a street
    const r = 10, f = map.queryRenderedFeatures([[e.point.x - r, e.point.y - r], [e.point.x + r, e.point.y + r]], { layers: ["own"] });
    if (!f.length) return onStreet(null);
    const d = (q) => Math.min(...q.geometry.coordinates.flatMap((c, i, a) => i ? [seg(map.project(a[i - 1]), map.project(c), e.point)] : []));
    const main = f.filter((q) => q.geometry.type === "LineString").sort((a, b) => d(a) - d(b) || a.properties.cls - b.properties.cls)[0] || f[0];
    onStreet(main.id);
  });
  map.on("mousemove", (e) => { map.getCanvas().style.cursor = map.queryRenderedFeatures(e.point, { layers: ["own"] }).length ? "pointer" : ""; });

  // Tilted buildings hide what is behind them, so they thin out as the map tilts.
  let solid = SOLID;
  map.on("pitch", () => { const v = Math.round((SOLID - (SOLID - SEE_THROUGH) * Math.min(1, map.getPitch() / 50)) * 50) / 50; if (v !== solid) set("building", "fill-extrusion-opacity", solid = v); });

  let last = "";
  const set = (id, k, v) => { if (map.getLayer(id)) map.setPaintProperty(id, k, v); };
  return {
    map,
    pick(id) { for (const k of ["picked", "picked-through"]) if (map.getLayer(k)) map.setFilter(k, ["==", ["id"], id ?? -1]); },
    fit(view) { const b = view === "core" ? core : [x0, y0, x1, y1]; map.fitBounds([[b[0], b[1]], [b[2], b[3]]], { padding: pad(), bearing: 0, pitch: 0 }); },
    light(t) {
      const c = lightAt(t), k = c.land + c.major;
      if (k === last) return c;
      last = k;
      set("land", "background-color", c.land); set("park", "fill-color", c.park); set("green", "fill-color", c.park); set("water", "fill-color", c.water);
      set("road-minor", "line-color", c.minor); set("own", "line-color", c.minor); set("road-major", "line-color", c.major); set("road-freeway", "line-color", c.major); set("rail", "line-color", c.building);
      set("building", "fill-extrusion-color", walls(c)); set("outline", "line-color", c.label);
      for (const id of ["street-name", "water-name", "hood-name"]) { set(id, "text-color", c.label); set(id, "text-halo-color", c.halo); }
      map.setSky({ "sky-color": c.skyHigh, "horizon-color": c.skyLow, "fog-color": c.land, "fog-ground-blend": .6, "horizon-fog-blend": .6, "sky-horizon-blend": .7, "atmosphere-blend": 0 });
      map.setLight(sunAt(t, c.night));
      return c;
    },
    /** Shade streets for one hour. `night` picks colors that show on a dark map. */
    shade(kind, day, hour, night) {
      if (kind === "none") { set("flow", "line-opacity", 0); return; }
      const key = (day === "saturday" ? "s" : "w") + (kind === "foot" ? "f" : "c"), shapes = kind === "foot" ? streets.foot_shapes : streets.car_shapes;
      const v = ["*", ["get", key], ["at", ["get", key + "s"], ["literal", shapes.map((r) => r[hour])]]];
      const at = kind === "foot" ? [45, 78, 94, 99.6].map((q) => walkersAt(streets.foot_index, q)) : [40, 220, 700, 1800];
      const ramp = night ? ["rgba(60,100,150,0)", "#37609b", "#6fa3ee", "#e6f1ff"] : ["rgba(90,130,190,0)", "#8fb1dc", "#3e73c4", "#152f7a"];
      set("flow", "line-opacity", night ? .65 : .6);
      set("flow", "line-color", ["interpolate", ["linear"], v, ...at.flatMap((q, i) => [q, ramp[i]])]);
      const wide = (z) => ["interpolate", ["linear"], v, at[0], 0, at[1], z * .3, at[2], z * .65, at[3], z];
      set("flow", "line-width", ["interpolate", ["exponential", 1.5], ["zoom"], 10, wide(2.2), 12, wide(3.4), 15, wide(9), 18, wide(26)]);
    },
  };
}
/** Light on the walls: from the east in the morning, the south at noon, the west in the evening. At night a faint, even light. */
function sunAt(t, night) {
  const f = Math.min(1, Math.max(0, (t - SUNRISE) / (SUNSET - SUNRISE)));
  return { anchor: "map", color: "#ffffff", position: [1.5, 90 + 180 * f, 70 - 35 * Math.sin(Math.PI * f)], intensity: .32 - .1 * night };
}
/** Walkers an hour that a 0 to 100 score stands for, and the other way round. */
export function walkersAt(scale, q) { const i = Math.max(1, scale.findIndex((r) => r[1] >= q)), a = scale[i - 1], b = scale[i]; return a[0] + (b[0] - a[0]) * (q - a[1]) / (b[1] - a[1]); }
export function scoreOf(scale, v) {
  if (v <= scale[0][0]) return 0;
  const i = scale.findIndex((r) => r[0] >= v); if (i < 1) return 100;
  const a = scale[i - 1], b = scale[i]; return Math.round(a[1] + (b[1] - a[1]) * (v - a[0]) / (b[0] - a[0]));
}
function pad() { return innerWidth <= 720 ? { top: 140, bottom: Math.min(innerHeight * .62, innerHeight - document.getElementById("panel").getBoundingClientRect().top + 8), left: 10, right: 10 } : { top: 24, bottom: 164, left: 40, right: 330 }; }
function seg(a, b, p) {
  const dx = b.x - a.x, dy = b.y - a.y, t = Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / (dx * dx + dy * dy || 1)));
  return Math.hypot(a.x + dx * t - p.x, a.y + dy * t - p.y);
}
