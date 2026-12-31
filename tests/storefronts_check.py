"""Opens tests/storefronts.html in a real browser and checks the storefront and land layers. Usage: python tests/storefronts_check.py [folder for pictures]"""
import functools
import http.server
import pathlib
import sys
import threading

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/storefronts")
OUT.mkdir(parents=True, exist_ok=True)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT)))
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_port}/tests/storefronts.html"
results = []


def check(name, ok, info=""):
    results.append(ok)
    print("pass" if ok else "FAIL", "-", name, info)


POINT = """id => { const s = T.storefronts.spaces.find(q => q.id === id) || T.lots.find(q => q.id === id), p = T.map.project([s.lon, s.lat]); return [p.x, p.y]; }"""


def view(pg, center, zoom, pitch=0, bearing=0):
    pg.evaluate("([c, z, p, b]) => new Promise(ok => { T.map.once('idle', ok); T.map.jumpTo({ center: c, zoom: z, pitch: p, bearing: b }); T.map.triggerRepaint(); })", [center, zoom, pitch, bearing])


with sync_playwright() as p:
    start = lambda: p.chromium.launch(args=["--use-gl=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
    for name, opts in {"desktop": dict(viewport={"width": 1280, "height": 800}), "phone": dict(viewport={"width": 390, "height": 800}, has_touch=True, is_mobile=True, device_scale_factor=2)}.items():
        b = start()
        ctx = b.new_context(**opts)
        pg = ctx.new_page()
        bad, touch = [], name == "phone"
        pg.on("console", lambda m: bad.append(m.text) if m.type in ("error", "warning") and "openfreemap" not in m.text and "ERR_" not in m.text and "GL Driver" not in m.text else None)
        pg.on("pageerror", lambda e: bad.append(str(e)))
        pg.goto(URL)
        pg.wait_for_selector("html[data-ready]", timeout=60000, state="attached")
        hit = (lambda x, y: pg.touchscreen.tap(x, y)) if touch else (lambda x, y: pg.mouse.click(x, y))
        shot = lambda f: pg.screenshot(path=str(OUT / f"{name}-{f}.png"))
        ev = pg.evaluate

        view(pg, [-121.489, 38.5745], 14)
        shot("day-14")
        ev("T.sites.showOtherZoning(true)"); pg.wait_for_timeout(600); shot("other-zoning")
        ev("T.sites.showOtherZoning(false)")

        k = next(s for s in ev("T.storefronts.spaces") if s["id"] == "S032")
        view(pg, [k["lon"], k["lat"]], 16.6)
        x, y = ev(POINT, "S032")
        seen = []
        for dx in (-27, 0, 27):
            ev("T.picks = []; T.streets = []")
            hit(x + dx, y - 14); pg.wait_for_timeout(350)
            seen.append(ev("T.picks"))
        ids = {q[0][0] for q in seen if q}
        check(f"{name}: three suites at one address each open by their own pin", ids == {"S031", "S032", "S033"}, str(ids))
        check(f"{name}: the page is given every suite at the address", all(q and len(q[0][1]) == 3 for q in seen))
        check(f"{name}: a click on a pin does not also pick the street", ev("T.streets.length") == 0)
        shot("suites-picked")

        view(pg, [k["lon"], k["lat"]], 16.6, 58, 25)
        x, y = ev(POINT, "S032")
        ev("T.picks = []; T.streets = []"); hit(x, y - 14); pg.wait_for_timeout(600)
        check(f"{name}: pins work when tilted, with a 90 m building in front", ev("T.picks.length") == 1 and ev("T.picks[0][0]") == "S032", str(ev("T.picks")))
        shot("tilted")

        lot = "L001"
        q = ev("T.lots[1]")
        view(pg, [q["lon"], q["lat"]], 17)
        x, y = ev(POINT, lot)
        ev("T.sites.show('storefronts', false); T.picks = []; T.streets = []"); pg.wait_for_timeout(300)
        hit(x, y); pg.wait_for_timeout(300)
        check(f"{name}: a lot opens", ev("T.picks[0]?.[0]") == lot)
        px = ev("T.map.project(T.lots[1].shape[0][0])")
        ev("T.picks = []"); hit(px["x"] + 4, px["y"] - 4); pg.wait_for_timeout(350)
        check(f"{name}: a lot opens from its corner too", ev("T.picks[0]?.[0]") == lot)
        w, e = ev("T.sites.bounds('L001')")
        check(f"{name}: bounds of a lot", abs(w[0] - q["shape"][0][0][0]) < 1e-9 and e[1] > w[1])
        off = ev("T.lots[2]")
        view(pg, [off["lon"], off["lat"]], 17)
        x, y = ev(POINT, "L002")
        ev("T.picks = []"); hit(x, y); pg.wait_for_timeout(350)
        check(f"{name}: a hidden lot (other zoning) can't be clicked", ev("T.picks.some(q => q[0] === 'L002')") is False)
        ev("T.sites.show('storefronts', true); T.sites.pick(null)")

        ms = ev("""() => { const c = ['#2c7bb6', '#7fb8d8', '#ffffbf', '#f29e4c', '#c0392b'], m = (l) => Object.fromEntries(l.map((s, i) => [s.id, c[i % 5]]));
            const t = performance.now(); T.sites.color('storefronts', m(T.storefronts.spaces.slice(3))); T.sites.color('land', m(T.lots)); return performance.now() - t; }""")
        view(pg, [-121.4925, 38.5785], 15.6)
        shot("colored-day")
        check(f"{name}: coloring every site is quick", ms < 200, f"{ms:.0f} ms")
        ev("T.M.light(1300); T.sites.night(true)"); pg.wait_for_timeout(600); shot("colored-night")
        ev("T.sites.color('storefronts', null); T.sites.color('land', null); T.sites.pick('S002')"); pg.wait_for_timeout(600); shot("night")
        check(f"{name}: null goes back to the usual colors", ev("Object.keys(T.map.getFeatureState({source: 'site-lots', id: 'L001'})).length") == 0)
        if not touch:
            x, y = ev(POINT, "S002")
            pg.mouse.move(x, y - 10); pg.wait_for_timeout(100)
            cur = ev("T.map.getCanvas().style.cursor")
            check("desktop: hand pointer over a pin", cur == "pointer", cur)
        view(pg, [-121.47, 38.58], 10.6); shot("whole-city")
        check(f"{name}: spaces with no known place are reported, not drawn", ev("T.sites.unplaced") == [s["id"] for s in ev("T.storefronts.spaces") if s["lon"] is None])
        check(f"{name}: no errors or warnings in the browser", not bad, "; ".join(bad)[:600])
        b.close()
    b = start()
    pg = b.new_page(); pg.goto(URL + "?lots=3000"); pg.wait_for_selector("html[data-ready]", timeout=60000, state="attached")
    ms = pg.evaluate("() => { const t = performance.now(); T.sites.color('land', Object.fromEntries(T.lots.map((l, i) => [l.id, i % 2 ? '#2c7bb6' : '#c0392b']))); return performance.now() - t; }")
    hv = pg.evaluate("() => { const t = performance.now(); for (let i = 0; i < 20; i++) T.sites.hit({x: 400 + i, y: 300}); return (performance.now() - t) / 20; }")
    check("3,000 lots: coloring under half a second, a hover under 16 ms", ms < 500 and hv < 16, f"{ms:.0f} ms, {hv:.1f} ms")
    b.close()
print(f"{sum(results)} of {len(results)} checks passed")
sys.exit(0 if all(results) else 1)
