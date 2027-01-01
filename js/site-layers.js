// The two lot layers: empty storefronts (shop-front pins) and bare land (outlined lots with a diamond marker).
//
//   const sites = addSiteLayers(map, { storefronts, land, onPick });   // the two parsed JSON files, either may be missing
//   sites.show("storefronts" | "land", true | false)   both layers start on
//   sites.showOtherZoning(true | false)                lots not zoned for shops or mixed use; start off
//   sites.color("storefronts" | "land", {id: "#rrggbb"} | null)   paint by business type; a site with no color given turns gray; null goes back
//   sites.pick(id | null)     highlight one site
//   sites.night(true | false) call when the map turns dark or light
//   sites.bounds(id)          [[west, south], [east, north]], or null if it isn't on the map
//   sites.at(id)              ids of every space at the same address, itself first; the page can list them
//   sites.unplaced            ids of storefronts whose address couldn't be found, so they have no pin
//
// onPick(id, ids) runs on a click or tap; ids are all the spaces at that address. Tapping the same place again moves to the next one there.
// SITES COME BEFORE STREETS: the browser's click event gets `siteHit = id` before the map hands it on, so a street handler must start with
//   if (e.originalEvent.siteHit) return;
// Any 3D buildings must sit below the layer "site-land-mark", or they will cover the markers.

const INK = "#10262c", PAPER = "#ffffff", GRAY = "#a9b3b5", PICK = "#f4b92f";
const DAY = { land: "#b0126f", other: "#5f6b70" }, NIGHT = { land: "#ff74c4", other: "#a3b1b7" };
const PIN_W = 28, PIN_H = 33, GEM = 17, TOUCH = 22; // CSS pixels; TOUCH is half of a 44-pixel finger target
const SIZE = [[10, .62], [13, .78], [16, 1]], LEAD = .8;
const sizeAt = (z) => { const i = SIZE.findIndex((s) => s[0] >= z); if (i < 0) return 1; if (!i) return SIZE[0][1]; const a = SIZE[i - 1], b = SIZE[i]; return a[1] + (b[1] - a[1]) * (z - a[0]) / (b[0] - a[0]); };
const collection = (features) => ({ type: "FeatureCollection", features });

export function addSiteLayers(map, { storefronts, land, onPick }) {
  const all = storefronts?.spaces || [], shops = all.filter((s) => s.lon != null && s.lat != null), lots = land?.lots || [];
  const kindOf = new Map([...shops.map((s) => [s.id, "storefronts"]), ...lots.map((l) => [l.id, "land"])]), byId = new Map([...shops, ...lots].map((s) => [s.id, s]));
  const on = { storefronts: true, land: true }, paint = { storefronts: null, land: null };
  let other = false, dark = false, picked = null, offsets = new Map(), tapped = null;
  const spot = (s) => `${s.lon},${s.lat}`, spots = new Map();
  for (const s of shops) spots.set(spot(s), [...(spots.get(spot(s)) || []), s]);

  // ------------------------------------------------------------ pictures, drawn once for each color
  const image = (name, w, h, draw) => {
    if (!map.hasImage(name)) {
      const c = document.createElement("canvas"), k = 2; c.width = w * k; c.height = h * k;
      const g = c.getContext("2d"); g.scale(k, k); draw(g);
      map.addImage(name, g.getImageData(0, 0, c.width, c.height), { pixelRatio: k });
    }
    return name;
  };
  const pinShape = (g) => { g.beginPath(); g.roundRect(3, 3, 22, 22, 3); g.moveTo(10, 25); g.lineTo(14, 30.5); g.lineTo(18, 25); };
  const pin = (color, lead, n) => image(`site-pin-${n || (lead ? "lead" : "sure")}-${color}`, PIN_W, PIN_H, (g) => {
    g.lineJoin = "round";
    pinShape(g); g.strokeStyle = PAPER; g.lineWidth = 5; g.stroke(); // pale edge, so the dark outline shows at night
    pinShape(g); g.strokeStyle = INK; g.lineWidth = 2.4; if (lead) g.setLineDash([3, 2.4]); g.stroke(); g.setLineDash([]);
    g.fillStyle = color; g.fillRect(4, 4, 20, 20); g.beginPath(); g.moveTo(11, 24); g.lineTo(14, 28.5); g.lineTo(17, 24); g.fill();
    if (n) { g.fillStyle = PAPER; g.fillRect(5, 5, 18, 18); g.fillStyle = INK; g.font = `bold ${n > 99 ? 10 : n > 9 ? 14 : 16}px sans-serif`; g.textAlign = "center"; g.textBaseline = "middle"; g.fillText(n, 14, 15); g.strokeStyle = color; g.lineWidth = 3; g.strokeRect(5.5, 5.5, 17, 17); return; }
    if (lead) { g.fillStyle = INK; g.font = "bold 15px sans-serif"; g.textAlign = "center"; g.textBaseline = "middle"; g.fillText("?", 14, 15); return; }
    g.fillStyle = INK; g.fillRect(4, 4, 20, 4); // awning with a scalloped edge, then a door and a window
    for (let i = 0; i < 4; i++) { g.beginPath(); g.arc(6.5 + i * 5, 8, 2.5, 0, Math.PI); g.fill(); }
    g.fillRect(16.5, 14, 4.5, 10); g.strokeStyle = INK; g.lineWidth = 1.6; g.strokeRect(7.3, 14.8, 5.9, 5);
  });
  const gemShape = (g, r) => { const c = GEM / 2; g.beginPath(); g.moveTo(c, c - r); g.lineTo(c + r, c); g.lineTo(c, c + r); g.lineTo(c - r, c); g.closePath(); };
  const gem = (color) => image(`site-gem-${color}`, GEM, GEM, (g) => { gemShape(g, 8.4); g.fillStyle = PAPER; g.fill(); gemShape(g, 7); g.fillStyle = INK; g.fill(); gemShape(g, 4.9); g.fillStyle = color; g.fill(); });
  image("site-ring-pin", PIN_W + 12, PIN_H + 12, (g) => { g.translate(6, 6); g.lineJoin = "round"; pinShape(g); g.strokeStyle = INK; g.lineWidth = 12; g.stroke(); pinShape(g); g.strokeStyle = PICK; g.lineWidth = 9; g.stroke(); });
  image("site-ring-gem", 31, 31, (g) => { g.beginPath(); g.arc(15.5, 15.5, 12, 0, 6.3); g.strokeStyle = INK; g.lineWidth = 6.5; g.stroke(); g.strokeStyle = PICK; g.lineWidth = 4; g.stroke(); });

  // ------------------------------------------------------------ what the map is given
  const colorOf = (s, kind) => (paint[kind] ? paint[kind][s.id] || GRAY : null);
  const tone = () => (dark ? NIGHT : DAY);
  /** Pins that would sit on top of each other are set side by side: suites at one address always, close neighbors once zoomed in. */
  function spread() {
    const z = map.getZoom(), near = z >= 13.5 ? 13 : 0, k = 512 * 2 ** z / 360, tall = k / Math.cos(38.57 * Math.PI / 180), groups = [];
    for (const [, list] of spots) {
      const x = list[0].lon * k, y = list[0].lat * tall, g = near && groups.find((q) => Math.hypot(q.x - x, q.y - y) < near && q.list.length + list.length <= 5);
      if (g) g.list.push(...list); else groups.push({ x, y, list: [...list] });
    }
    const next = new Map();
    for (const { list } of groups) {
      const step = z >= 14.5 ? PIN_W - 1 : 9;
      list.sort((a, b) => a.lon - b.lon || (a.id < b.id ? -1 : 1)).forEach((s, i) => next.set(s.id, Math.round((i - (list.length - 1) / 2) * step)));
    }
    const same = next.size === offsets.size && [...next].every(([id, v]) => offsets.get(id) === v);
    offsets = next; return !same;
  }
  let order = null; // places ranked 1, 2, 3 show their number in the pin
  let allow = null; // ids of the storefronts to show; null shows all
  const shopsNow = () => (allow ? shops.filter((s) => allow.has(s.id)) : shops);
  const shopData = () => collection(shopsNow().map((s) => {
    const lead = s.listing !== "confirmed";
    return { type: "Feature", id: s.id, geometry: { type: "Point", coordinates: [s.lon, s.lat] }, properties: { id: s.id, lead, top: order ? 999 - (order.get(s.id) || 999) : lead ? 0 : 1, at: [offsets.get(s.id) || 0, 0], ring: [offsets.get(s.id) || 0, 6], img: pin(colorOf(s, "storefronts") || (lead ? "#e6eaea" : PAPER), lead, order?.get(s.id)) } };
  }));
  const gemData = () => collection(lots.filter((l) => l.lon != null).map((l) => ({ type: "Feature", id: l.id, geometry: { type: "Point", coordinates: [l.lon, l.lat] }, properties: { id: l.id, other: l.group === "other", img: gem(colorOf(l, "land") || (l.group === "other" ? tone().other : tone().land)) } })));
  const lotData = () => collection(lots.filter((l) => l.shape?.length).map((l) => ({ type: "Feature", id: l.id, properties: { id: l.id, other: l.group === "other" }, geometry: { type: "MultiPolygon", coordinates: polygons(l.shape) } })));

  // ------------------------------------------------------------ layers
  spread();
  map.addSource("site-shops", { type: "geojson", data: shopData(), promoteId: "id" });
  map.addSource("site-gems", { type: "geojson", data: gemData(), promoteId: "id" });
  map.addSource("site-lots", { type: "geojson", data: lotData(), promoteId: "id" });
  const building = map.getStyle().layers.find((l) => l.type === "fill-extrusion")?.id; // lots lie on the ground, so buildings may cover them
  const plain = () => ["case", ["get", "other"], tone().other, tone().land], lotColor = () => ["to-color", ["coalesce", ["feature-state", "c"], plain()]];
  const grow = (lead = 1) => ["interpolate", ["linear"], ["zoom"], ...SIZE.flatMap(([z, s]) => [z, ["*", s, ["case", ["==", ["get", "lead"], true], lead, 1]]])];
  const none = ["==", ["get", "id"], ""], shown = () => (other ? ["literal", true] : ["!", ["get", "other"]]);
  const free = { "icon-allow-overlap": true, "icon-ignore-placement": true, "icon-pitch-alignment": "viewport", "icon-rotation-alignment": "viewport" };
  const width = (a, b, c) => ["interpolate", ["linear"], ["zoom"], 14, a, 15.5, b, 18, c], close = { source: "site-lots", minzoom: 14.5 }; // from farther out, only the marker
  map.addLayer({ ...close, id: "site-lot-fill", type: "fill", filter: shown(), paint: { "fill-color": lotColor(), "fill-opacity": .28 } }, building);
  map.addLayer({ ...close, id: "site-lot-edge", type: "line", filter: shown(), layout: { "line-join": "round" }, paint: { "line-color": INK, "line-width": width(1.6, 4, 7), "line-opacity": .85 } }, building);
  map.addLayer({ ...close, id: "site-lot-line", type: "line", filter: shown(), layout: { "line-join": "round" }, paint: { "line-color": lotColor(), "line-width": width(.8, 2.2, 4) } }, building);
  map.addLayer({ ...close, id: "site-lot-pick", type: "line", filter: none, layout: { "line-join": "round" }, paint: { "line-color": PICK, "line-width": width(3, 5, 8) } }, building);
  map.addLayer({ id: "site-land-mark", type: "symbol", source: "site-gems", filter: shown(), layout: { ...free, "icon-image": ["get", "img"], "icon-size": grow() } });
  map.addLayer({ id: "site-land-ring", type: "symbol", source: "site-gems", filter: none, layout: { ...free, "icon-image": "site-ring-gem", "icon-size": grow() } });
  const pinLook = { ...free, "icon-image": ["get", "img"], "icon-anchor": "bottom", "icon-offset": ["get", "at"] };
  map.addLayer({ id: "site-shop", type: "symbol", source: "site-shops", layout: { ...pinLook, "icon-size": grow(LEAD), "symbol-sort-key": ["get", "top"] }, paint: { "icon-opacity": ["case", ["get", "lead"], .72, 1] } });
  map.addLayer({ id: "site-shop-ring", type: "symbol", source: "site-shops", filter: none, layout: { ...pinLook, "icon-image": "site-ring-pin", "icon-size": grow(LEAD), "icon-offset": ["get", "ring"] } });
  map.addLayer({ id: "site-shop-pick", type: "symbol", source: "site-shops", filter: none, layout: { ...pinLook, "icon-size": grow(LEAD) } });

  const setShops = () => map.getSource("site-shops").setData(shopData()), setGems = () => map.getSource("site-gems").setData(gemData());
  map.on("zoom", () => { if (spread()) setShops(); });

  // ------------------------------------------------------------ clicks and taps
  const visible = (s) => on[kindOf.get(s.id)] && (kindOf.get(s.id) === "storefronts" || other || s.group !== "other");
  /** Sites under a screen point, best first. Worked out from the pins' own places, so it is the same flat or tilted. */
  function hits(p, touch) {
    const z = sizeAt(map.getZoom()), out = [];
    const near = (cx, cy, w, h, id) => {
      const dx = Math.abs(p.x - cx), dy = Math.abs(p.y - cy);
      if (dx <= Math.max(w / 2, touch ? TOUCH : 0) && dy <= Math.max(h / 2, touch ? TOUCH : 0)) out.push({ id, d: Math.hypot(dx, dy) });
    };
    if (on.storefronts) for (const s of shopsNow()) {
      const q = map.project([s.lon, s.lat]), k = z * (s.listing === "confirmed" ? 1 : LEAD);
      near(q.x + (offsets.get(s.id) || 0) * k, q.y - PIN_H / 2 * k, PIN_W * k, PIN_H * k, s.id);
    }
    if (!out.length && on.land) for (const l of lots) if (l.lon != null && visible(l)) { const q = map.project([l.lon, l.lat]); near(q.x, q.y, GEM * z, GEM * z, l.id); }
    if (!out.length && on.land) {
      const r = touch ? 8 : 1, f = map.queryRenderedFeatures([[p.x - r, p.y - r], [p.x + r, p.y + r]], { layers: ["site-lot-fill"] });
      for (const q of f) if (!out.some((o) => o.id === q.properties.id)) out.push({ id: q.properties.id, d: out.length });
    }
    return out.sort((a, b) => a.d - b.d).map((o) => o.id);
  }
  const box = map.getCanvasContainer();
  let touch = false;
  box.addEventListener("pointerdown", (e) => { touch = e.pointerType === "touch"; }, true);
  box.addEventListener("click", (e) => { // capture: runs before the map's own click, whoever asked for that first
    const r = box.getBoundingClientRect(), p = { x: e.clientX - r.left, y: e.clientY - r.top }, list = hits(p, touch);
    if (!list.length) { tapped = null; return; }
    const again = tapped && Math.hypot(tapped.x - p.x, tapped.y - p.y) < 14 ? list.indexOf(tapped.id) : -1;
    e.siteHit = again >= 0 ? list[(again + 1) % list.length] : list[0];
    tapped = { ...p, id: e.siteHit };
  }, true);
  map.on("click", (e) => { const id = e.originalEvent.siteHit; if (id) onPick?.(id, at(id)); });
  map.on("mousemove", (e) => { if (!e.originalEvent.buttons && hits(e.point, false).length) map.getCanvas().style.cursor = "pointer"; });

  const at = (id) => { const s = byId.get(id); return !s ? [] : kindOf.get(id) === "land" ? [id] : [id, ...spots.get(spot(s)).map((q) => q.id).filter((q) => q !== id)]; };
  const see = (id, yes) => map.setLayoutProperty(id, "visibility", yes ? "visible" : "none");
  function mark() {
    const s = picked && byId.get(picked), is = s && visible(s) ? ["==", ["get", "id"], picked] : none, shop = kindOf.get(picked) === "storefronts";
    for (const l of ["site-shop-ring", "site-shop-pick"]) map.setFilter(l, shop ? is : none);
    for (const l of ["site-lot-pick", "site-land-ring"]) map.setFilter(l, shop ? none : is);
  }
  return {
    show(layer, yes) {
      on[layer] = !!yes;
      for (const l of layer === "land" ? ["site-lot-fill", "site-lot-edge", "site-lot-line", "site-lot-pick", "site-land-mark", "site-land-ring"] : ["site-shop", "site-shop-ring", "site-shop-pick"]) see(l, yes);
      mark();
    },
    showOtherZoning(yes) { other = !!yes; for (const l of ["site-lot-fill", "site-lot-edge", "site-lot-line", "site-land-mark"]) map.setFilter(l, shown()); mark(); },
    /** Show only these storefronts (a Set of ids), or all with null. */
    only(ids, ranked = null) { allow = ids; order = ranked; setShops(); },
    color(kind, idToColor) {
      paint[kind] = idToColor instanceof Map ? Object.fromEntries(idToColor) : idToColor || null;
      if (kind === "storefronts") return setShops();
      for (const l of lots) if (paint.land) map.setFeatureState({ source: "site-lots", id: l.id }, { c: colorOf(l, "land") });
      if (!paint.land) map.removeFeatureState({ source: "site-lots" });
      map.setPaintProperty("site-lot-fill", "fill-opacity", paint.land ? .62 : .28);
      setGems();
    },
    pick(id) { picked = byId.has(id) ? id : null; mark(); },
    night(yes) {
      if (dark === !!yes) return;
      dark = !!yes; setGems();
      for (const [l, k] of [["site-lot-fill", "fill-color"], ["site-lot-line", "line-color"]]) map.setPaintProperty(l, k, lotColor());
      map.setPaintProperty("site-lot-edge", "line-color", dark ? "#061118" : INK);
    },
    bounds(id) {
      const s = byId.get(id); if (!s) return null;
      const c = s.shape?.flat() || [], xs = c.map((p) => p[0]), ys = c.map((p) => p[1]);
      return c.length ? [[Math.min(...xs), Math.min(...ys)], [Math.max(...xs), Math.max(...ys)]] : [[s.lon - .0012, s.lat - .0009], [s.lon + .0012, s.lat + .0009]];
    },
    at, hit: (p, isTouch = false) => hits(p, isTouch)[0] || null,
    unplaced: all.filter((s) => s.lon == null).map((s) => s.id),
  };
}

/** One list of rings into polygons: a ring that starts inside an earlier one is a hole in it. */
function polygons(rings) {
  const out = [];
  for (const r of rings) { const home = out.find((p) => inside(r[0], p[0])); if (home) home.push(r); else out.push([r]); }
  return out;
}
function inside([x, y], ring) {
  let yes = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [a, b] = ring[i], [c, d] = ring[j];
    if (b > y !== d > y && x < (c - a) * (y - b) / (d - b) + a) yes = !yes;
  }
  return yes;
}
