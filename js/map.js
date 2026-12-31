import * as maplibregl from "../lib/maplibre-gl.mjs";
import { lightAt } from "./light.js";

maplibregl.setWorkerUrl?.(new URL("../lib/maplibre-gl-worker.mjs", import.meta.url).href);
const TILES = "https://tiles.openfreemap.org";
const OSM = '<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap contributors</a>';
const w = (...s) => ["interpolate", ["exponential", 1.5], ["zoom"], ...s];
const isRoad = (...c) => ["match", ["get", "class"], c, true, false];

/** Streets saved with the page. They carry the shading, and stand in for the background map if it can't load. */
function streetShapes(rows) {
  return { type: "FeatureCollection", features: rows.map(([name, cls, p, f1, f2, c1, c2], id) => {
    const at = []; let x = 0, y = 0;
    for (let i = 0; i < p.length; i += 2) { x += p[i]; y += p[i + 1]; at.push([x / 1e5, y / 1e5]); }
    const props = { cls, name };
    for (let h = 0; h < 24; h++) { props["wf" + h] = f1[h]; props["sf" + h] = f2[h]; props["wc" + h] = c1 ? c1[h] : 0; props["sc" + h] = c2 ? c2[h] : 0; }
    return { type: "Feature", id, properties: props, geometry: { type: "LineString", coordinates: at } };
  }) };
}

export async function createMap({ meta, streets, onStreet, onNote }) {
  const L = lightAt(420), [x0, y0, x1, y1] = meta.bounds;
  let tiles = true;
  try { const r = await fetch(`${TILES}/planet`, { signal: AbortSignal.timeout(6000) }); tiles = r.ok; } catch { tiles = false; }
  if (!tiles) onNote("The background map didn’t load, so only the streets are drawn.");
  const own = { streets: { type: "geojson", data: streetShapes(streets), attribution: tiles ? "" : OSM },
    outline: { type: "geojson", data: { type: "Feature", properties: {}, geometry: { type: "MultiPolygon", coordinates: meta.outline.map((r) => [r]) } } },
    hoods: { type: "geojson", data: { type: "FeatureCollection", features: meta.hoods.map((h) => ({ type: "Feature", properties: { name: h.name }, geometry: { type: "Point", coordinates: h.at } })) } } };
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
    V("building", "fill-extrusion", "building", { minzoom: 13.5, paint: { "fill-extrusion-color": L.building, "fill-extrusion-height": ["interpolate", ["linear"], ["zoom"], 13.5, 0, 14.6, ["coalesce", ["get", "render_height"], 5]], "fill-extrusion-opacity": .78 } }),
    V("street-name", "symbol", "transportation_name", { minzoom: 14, layout: { "symbol-placement": "line", "text-field": ["get", "name"], "text-font": font, "text-size": w(14, 11, 18, 15) }, paint: { "text-color": L.label, "text-halo-color": L.halo, "text-halo-width": 1.6 } }),
    V("water-name", "symbol", "water_name", { layout: { "text-field": ["get", "name"], "text-font": ["Noto Sans Italic"], "text-size": 13 }, paint: { "text-color": L.label, "text-halo-color": L.halo, "text-halo-width": 1.2 } }),
    { id: "hood-name", type: "symbol", source: "hoods", maxzoom: 15.2, layout: { "text-field": ["get", "name"], "text-font": bold, "text-size": w(12, 12, 15, 17), "text-max-width": 8, "text-padding": 6 }, paint: { "text-color": L.label, "text-halo-color": L.halo, "text-halo-width": 2 } },
  ];
  const map = new maplibregl.Map({
    container: "map", bounds: [[x0, y0], [x1, y1]], fitBoundsOptions: { padding: pad() }, minZoom: 11.5, maxZoom: 18.5, maxPitch: 60, dragRotate: true, attributionControl: false,
    maxBounds: [[x0 - .12, y0 - .09], [x1 + .12, y1 + .09]],
    style: { version: 8, ...(tiles && { glyphs: `${TILES}/fonts/{fontstack}/{range}.pbf` }),
      sources: { ...(tiles && { osm: { type: "vector", url: `${TILES}/planet`, attribution: `<a href="https://openfreemap.org" target="_blank" rel="noopener">OpenFreeMap</a> ${OSM}` } }), ...own },
      layers: [{ id: "land", type: "background", paint: { "background-color": L.land } }, ...base,
        { id: "outline", type: "line", source: "outline", paint: { "line-color": L.label, "line-opacity": .5, "line-width": 1.5, "line-dasharray": [2, 2] } },
        { id: "own", type: "line", source: "streets", layout: { "line-cap": "round" }, paint: { "line-color": L.minor, "line-width": w(12, .8, 15, 3, 18, 12), "line-opacity": tiles ? 0 : 1 } },
        { id: "flow", type: "line", source: "streets", layout: { "line-cap": "butt", "line-join": "round" }, paint: { "line-color": "#456", "line-width": 1 } },
        { id: "picked", type: "line", source: "streets", filter: ["==", ["id"], -1], layout: { "line-cap": "round" }, paint: { "line-color": "#f4b92f", "line-width": w(12, 4, 15, 9, 18, 20) } },
        ...top] },
  });
  map.addControl(new maplibregl.AttributionControl({ compact: innerWidth < 900 }), "bottom-right");
  map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "bottom-left");
  await new Promise((ok) => map.once("style.load", ok)); // don't wait for every tile

  map.on("click", (e) => {
    const r = 10, f = map.queryRenderedFeatures([[e.point.x - r, e.point.y - r], [e.point.x + r, e.point.y + r]], { layers: ["own"] });
    if (!f.length) return onStreet(null);
    const d = (q) => Math.min(...q.geometry.coordinates.flatMap((c, i, a) => i ? [seg(map.project(a[i - 1]), map.project(c), e.point)] : []));
    const main = f.filter((q) => q.geometry.type === "LineString").sort((a, b) => d(a) - d(b) || a.properties.cls - b.properties.cls)[0] || f[0];
    onStreet(main.id);
  });
  map.on("mousemove", (e) => { map.getCanvas().style.cursor = map.queryRenderedFeatures(e.point, { layers: ["own"] }).length ? "pointer" : ""; });

  let last = "";
  const set = (id, k, v) => { if (map.getLayer(id)) map.setPaintProperty(id, k, v); };
  return {
    map,
    pick(id) { map.setFilter("picked", ["==", ["id"], id ?? -1]); },
    fit() { map.fitBounds([[x0, y0], [x1, y1]], { padding: pad() }); },
    light(t) {
      const c = lightAt(t), k = c.land + c.major;
      if (k === last) return c;
      last = k;
      set("land", "background-color", c.land); set("park", "fill-color", c.park); set("green", "fill-color", c.park); set("water", "fill-color", c.water);
      set("road-minor", "line-color", c.minor); set("own", "line-color", c.minor); set("road-major", "line-color", c.major); set("road-freeway", "line-color", c.major); set("rail", "line-color", c.building);
      set("building", "fill-extrusion-color", c.building); set("outline", "line-color", c.label);
      for (const id of ["street-name", "water-name", "hood-name"]) { set(id, "text-color", c.label); set(id, "text-halo-color", c.halo); }
      return c;
    },
    /** Shade streets for one hour. `night` picks colors that show on a dark map. */
    shade(kind, day, hour, night) {
      if (kind === "none") { set("flow", "line-opacity", 0); return; }
      const v = ["get", (day === "saturday" ? "s" : "w") + (kind === "foot" ? "f" : "c") + hour];
      const x = kind === "foot" ? v : ["min", 100, ["*", 2.2, ["sqrt", v]]];
      const ramp = night ? ["rgba(60,100,150,0)", "#37609b", "#6fa3ee", "#e6f1ff"] : ["rgba(90,130,190,0)", "#8fb1dc", "#3e73c4", "#152f7a"];
      set("flow", "line-opacity", night ? .6 : .55);
      set("flow", "line-color", ["interpolate", ["linear"], x, 20, ramp[0], 60, ramp[1], 88, ramp[2], 100, ramp[3]]);
      const wide = (z) => ["interpolate", ["linear"], x, 20, 0, 60, z * .3, 90, z * .65, 100, z];
      set("flow", "line-width", ["interpolate", ["exponential", 1.5], ["zoom"], 12, wide(3), 15, wide(9), 18, wide(26)]);
    },
  };
}
function pad() { return innerWidth <= 720 ? { top: 80, bottom: 200, left: 12, right: 12 } : { top: 40, bottom: 170, left: 40, right: 340 }; }
function seg(a, b, p) {
  const dx = b.x - a.x, dy = b.y - a.y, t = Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / (dx * dx + dy * dy || 1)));
  return Math.hypot(a.x + dx * t - p.x, a.y + dy * t - p.y);
}
