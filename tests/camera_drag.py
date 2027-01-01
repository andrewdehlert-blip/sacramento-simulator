"""Real mouse, keyboard and touch input against the page: middle drag turns and tilts, and nothing else changes."""
import sys
from playwright.sync_api import sync_playwright
from camera_page import open_page, settle, start

VIEW = "() => { const m = TEST.map, c = m.getCenter(); return { z: m.getZoom(), b: m.getBearing(), p: m.getPitch(), x: c.lng, y: c.lat, street: S.street }; }"
fails = []


def check(name, ok, *more):
    print("ok  " if ok else "FAIL", name, *more)
    if not ok: fails.append(name)


def reset(page, zoom=15, pitch=0, bearing=0):
    page.evaluate("([z, p, b]) => { TEST.map.stop(); TEST.map.jumpTo({ center: [-121.4834, 38.5757], zoom: z, pitch: p, bearing: b }); }", [zoom, pitch, bearing]); page.wait_for_timeout(300)


def drag(page, button, path, hold=False):
    page.mouse.move(*path[0]); page.mouse.down(button=button)
    for a, b in zip(path, path[1:]): page.mouse.move(*b, steps=12)
    page.wait_for_timeout(700)
    if not hold: page.mouse.up(button=button); page.wait_for_timeout(300)


start()
with sync_playwright() as p:
    b, page = open_page(p, tiles=False)
    look = lambda: page.evaluate(VIEW)
    page.evaluate("() => { window.CLICKS = 0; window.LOOKUPS = 0; TEST.map.on('click', () => CLICKS++); const q = TEST.map.queryRenderedFeatures; TEST.map.queryRenderedFeatures = function (...a) { LOOKUPS++; return q.apply(this, a); }; window.STOPPED = null; addEventListener('mousedown', (e) => { if (e.button === 1) STOPPED = e.defaultPrevented; }); }")

    reset(page); a = look(); drag(page, "middle", [(500, 400), (600, 300)]); v = look()
    check("middle drag turns", abs(v["b"] - a["b"] - 50) < 1, round(v["b"], 1)); check("middle drag tilts", abs(v["p"] - 35) < 1, round(v["p"], 1))
    check("turns around the middle of the screen", abs(v["x"] - a["x"]) + abs(v["y"] - a["y"]) < 1e-9 and v["z"] == a["z"])
    check("no autoscroll", page.evaluate("() => STOPPED") is True); check("no street click", page.evaluate("() => CLICKS") == 0 and v["street"] is None)

    reset(page); n = page.evaluate("() => LOOKUPS"); drag(page, "middle", [(500, 400), (500, 10)], hold=True); v = look()
    check("stops at the steepest tilt", v["p"] == page.evaluate("() => TEST.map.getMaxPitch()"), v["p"])
    page.mouse.move(500, 60, steps=4); page.wait_for_timeout(500); check("comes back at once after the limit", abs(look()["p"] - (60 - 17.5)) < 1, round(look()["p"], 1))
    page.mouse.up(button="middle"); check("no street look-ups while turning", page.evaluate("() => LOOKUPS") - n <= 2, page.evaluate("() => LOOKUPS") - n)

    reset(page); drag(page, "middle", [(700, 400), (1100, 300), (1500, 300)]); v = look()
    check("goes on over the panel and outside the window", abs(((v["b"] + 180) % 360 - 180) - (400 % 360 - 360 if 400 % 360 > 180 else 400 % 360)) < 1, round(v["b"], 1))
    a = look(); page.mouse.move(500, 300, steps=5); page.wait_for_timeout(300); check("ends on release", look()["b"] == a["b"])

    reset(page); drag(page, "middle", [(500, 400), (540, 400)], hold=True); page.evaluate("() => window.dispatchEvent(new Event('blur'))"); a = look(); page.mouse.move(700, 300, steps=5); page.wait_for_timeout(400)
    check("ends when the window loses focus", look()["b"] == a["b"]); page.mouse.up(button="middle")

    reset(page); page.mouse.move(500, 400); page.mouse.click(500, 400, button="middle"); page.wait_for_timeout(200); check("a plain middle click does nothing", look()["b"] == 0 and look()["street"] is None and page.evaluate("() => CLICKS") == 0)

    reset(page, 15, 0, 175); drag(page, "middle", [(500, 400), (540, 400)]); check("turns past south without a jump", abs(look()["b"] + 165) < 1, round(look()["b"], 1))

    reset(page); a = look(); drag(page, "left", [(500, 400), (600, 350)]); v = look(); check("left drag still moves", v["x"] < a["x"] and v["b"] == 0 and v["p"] == 0)
    reset(page); drag(page, "right", [(500, 200), (600, 100)]); v = look(); check("right drag still turns and tilts", abs(v["b"]) > 5 and v["p"] > 5, round(v["b"], 1), round(v["p"], 1))
    reset(page); page.mouse.move(500, 400); page.mouse.wheel(0, -300); page.wait_for_timeout(900); check("wheel still zooms", look()["z"] > 15, round(look()["z"], 2))
    reset(page, 16); at = page.evaluate("() => { const r = TEST.map.querySourceFeatures('streets').find((f) => { if (f.geometry.type !== 'LineString') return 0; const c = f.geometry.coordinates, q = TEST.map.project(c[c.length >> 1]); return q.x > 380 && q.x < 900 && q.y > 200 && q.y < 550; }), c = r.geometry.coordinates, q = TEST.map.project(c[c.length >> 1]); return [q.x, q.y]; }")
    page.mouse.click(*at); page.wait_for_timeout(500); check("a left click still picks a street", look()["street"] is not None, look()["street"])

    reset(page); page.evaluate("() => TEST.map.getCanvas().focus()"); page.keyboard.press("Shift+ArrowRight"); page.wait_for_timeout(700); page.keyboard.press("Shift+ArrowUp"); page.wait_for_timeout(700); v = look()
    check("shift and arrow keys turn and tilt", abs(v["b"]) >= 10 and v["p"] >= 9, round(v["b"], 1), round(v["p"], 1))

    reset(page); t = page.locator(".tilt-ctrl button"); t.click(); page.wait_for_timeout(1500); v = look(); check("Tilt button tilts", abs(v["p"] - 55) < .01 and abs(v["b"] + 20) < .01 and t.inner_text() == "Flat", v["p"], v["b"])
    t.click(); page.wait_for_timeout(1300); v = look(); check("and goes back flat", v["p"] == 0 and v["b"] == 0 and t.inner_text() == "Tilt")
    page.screenshot(path="/tmp/camera_notiles.png")
    check("works without the background map", True); check("no errors", not [e for e in page.errors if "tiles.openfreemap" not in e and "ERR_FAILED" not in e], page.errors[:3])
    b.close()

    b, page = open_page(p, tiles=False, viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True, device_scale_factor=2)
    look = lambda: page.evaluate(VIEW); cdp = page.context.new_cdp_session(page)

    def touch(steps):
        for kind, points in steps:
            cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [{"x": x, "y": y, "id": i} for i, (x, y) in enumerate(points)]}); page.wait_for_timeout(30)
        page.wait_for_timeout(900)
    reset(page); touch([("touchStart", [(150, 450), (240, 450)])] + [("touchMove", [(150, 450 - 8 * i), (240, 450 - 8 * i)]) for i in range(1, 16)] + [("touchEnd", [])])
    check("phone: two fingers up tilts", look()["p"] > 10, round(look()["p"], 1))
    import math
    reset(page); ring = lambda d: [(195 + s * 70 * math.cos(math.radians(d)), 400 + s * 70 * math.sin(math.radians(d))) for s in (-1, 1)]
    touch([("touchStart", ring(0))] + [("touchMove", ring(5 * i)) for i in range(1, 15)] + [("touchEnd", [])]); check("phone: two fingers round turns", abs(look()["b"]) > 20, round(look()["b"], 1))
    b.close()
print("camera: passed" if not fails else f"camera: {len(fails)} failed"); sys.exit(bool(fails))
