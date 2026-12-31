// Test page for js/site-layers.js. The land lots and buildings here are MADE UP; the storefronts are the real file.
import { createMap } from "../js/map.js";
import { addSiteLayers } from "../js/site-layers.js";

const load = async (f) => (await fetch(`../data/site/${f}`)).json();
const [meta, streets, storefronts] = await Promise.all(["meta.json", "streets.json", "storefronts.json"].map(load));
streets.streets = streets.streets.filter(([, , p]) => p[0] > -12151000 && p[0] < -12146000 && p[1] > 3856000 && p[1] < 3859500); // the middle of the city is enough here
const box = (x, y, w, h) => [[x, y], [x + w, y], [x + w, y + h], [x, y + h], [x, y]];
const lots = Array.from({ length: +(new URLSearchParams(location.search).get("lots") || 60) }, (_, i) => {
  const lon = -121.502 + (i * 7919 % 1000) / 1000 * .034, lat = 38.5655 + (i * 104729 % 1000) / 1000 * .018, w = .0002 + (i % 5) * .00012, h = .0003;
  return { id: `L00${i}`, kind: "land", core: true, lon: lon + w / 2, lat: lat + h / 2, group: ["shops", "mixed", "other"][i % 3], shape: i === 0 ? [box(lon, lat, w * 2, h), box(lon + w / 2, lat + h / 4, w / 2, h / 2)] : [box(lon, lat, w, h)] };
});
const T = window.T = { picks: [], streets: [], storefronts, lots };
const M = await createMap({ meta, streets, onNote() {}, onStreet: (id) => { if (!window.event?.siteHit) T.streets.push(id); } });
T.M = M; T.map = M.map;
T.map.addSource("fake", { type: "geojson", data: { type: "FeatureCollection", features: storefronts.spaces.filter((s) => s.core && s.lon).map((s) => ({ type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [box(s.lon - .0002, s.lat - .0007, .0005, .0004)] } })) } });
T.map.addLayer({ id: "building", type: "fill-extrusion", source: "fake", paint: { "fill-extrusion-color": "#c8bfa8", "fill-extrusion-height": 90, "fill-extrusion-opacity": .85 } });
T.sites = addSiteLayers(T.map, { storefronts, land: { lots }, onPick: (id, ids) => { T.picks.push([id, ids]); T.sites.pick(id); } });
document.documentElement.dataset.ready = "1";
