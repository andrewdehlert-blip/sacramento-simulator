"""Checks js/projector.js against the map's own project() for random points at many tilts, turns and zooms, and times it."""
from playwright.sync_api import sync_playwright
from camera_page import open_page, start

CHECK = """async () => {
  const { projector } = await import('/js/projector.js'), { mercX, mercY } = await import('/js/people.js');
  const m = TEST.map, o = {}, rows = []; let worst = 0, seen = 0, hidden = 0, wrong = 0, near = 0;
  const size = m.getContainer().getBoundingClientRect();
  for (const zoom of [9.6, 11, 13, 14.7, 16.2, 18.3]) for (const pitch of [0, 23, 45, 60]) for (const bearing of [-160, -20, 0, 77, 133]) {
    m.jumpTo({ center: [-121.55 + Math.random() * .15, 38.45 + Math.random() * .2], zoom, pitch, bearing });
    const P = projector(m), c = m.getCenter(), span = 900 / 512 / 2 ** zoom * 360 * 3; let bad = 0;
    // what the camera's own matrix says about each point: in front of it or not
    const M = m._camera.projectedCamera.modelViewProjectionMatrix, W = 512 * 2 ** m.getZoom();
    for (let i = 0; i < 300; i++) {
      const lon = c.lng + (Math.random() - .5) * span, lat = c.lat + (Math.random() - .5) * span;
      P(mercX(lon), mercY(lat), o);
      const x = mercX(lon) * W, y = mercY(lat) * W, w = M[3] * x + M[7] * y + M[15];
      if (o.visible) {
        if (w <= 0) wrong++;
        const q = m.project([lon, lat]), e = Math.hypot(q.x - o.sx, q.y - o.sy), on = q.x > -200 && q.y > -200 && q.x < size.width + 200 && q.y < size.height + 200;
        if (on) { seen++; worst = Math.max(worst, e); bad = Math.max(bad, e); }
      } else { hidden++; if (w > 0) { const q = m.project([lon, lat]); if (q.x > 0 && q.y > 0 && q.x < size.width && q.y < size.height) near++; } }
    }
  }
  const P = projector(m), n = 2e6, t = performance.now(); let s = 0;
  for (let i = 0; i < n; i++) { P(.1625 + i * 1e-12, .38, o); s += o.sx; }
  const each = (performance.now() - t) / n * 2000; // for 2,000 people
  const t2 = performance.now(); for (let i = 0; i < 2000; i++) projector(m); const setup = (performance.now() - t2) / 2000;
  return { points_checked: seen, worst_error_px: worst, hidden, drawn_behind_camera: wrong, hidden_on_screen: near, ms_for_2000_points: each, ms_setup: setup };
}"""
start()
with sync_playwright() as p:
    for name, view in (("desktop", {"width": 1280, "height": 800}), ("phone", {"width": 390, "height": 844})):
        b, page = open_page(p, tiles=False, viewport=view)
        r = page.evaluate(CHECK); print(name, r)
        assert r["worst_error_px"] < .5 and not r["drawn_behind_camera"] and not r["hidden_on_screen"] and r["points_checked"] > 2000 and r["hidden"] > 100
        b.close()
print("projector: passed")
