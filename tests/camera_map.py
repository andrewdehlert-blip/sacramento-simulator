"""Checks the raised buildings: height, overhangs, thinning when tilted, picked streets behind them, and the page without tiles."""
import sys
from playwright.sync_api import sync_playwright
from camera_page import open_page, settle, start

fails, out = [], sys.argv[1] if len(sys.argv) > 1 else "/tmp"


def check(name, ok, *more):
    print("ok  " if ok else "FAIL", name, *more)
    if not ok: fails.append(name)


go = "([z, p, b, at]) => TEST.map.jumpTo({ center: at || [-121.4934, 38.5767], zoom: z, pitch: p, bearing: b })"
paint = "(k) => TEST.map.getPaintProperty('building', 'fill-extrusion-' + k)"
start()
with sync_playwright() as p:
    b, page = open_page(p, viewport={"width": 1000, "height": 700})
    page.evaluate(go, [17, 0, 0, None]); settle(page); flat = page.evaluate(paint, "opacity")
    page.evaluate(go, [17, 60, 30, None]); settle(page); tilted = page.evaluate(paint, "opacity")
    check("buildings thin out when tilted", .5 <= tilted < flat <= .85, flat, tilted)
    hs = page.evaluate("() => { const h = TEST.map.queryRenderedFeatures({ layers: ['building'] }).map((f) => [f.properties.render_height, f.properties.render_min_height]); return [h.length, Math.max(...h.map((q) => q[0])), Math.max(...h.map((q) => q[1]))]; }")
    check("raised buildings are drawn, one with an overhang", hs[0] > 20 and hs[1] > 60 and hs[2] == 45, hs)
    page.evaluate(go, [17.6, 60, 0, [-121.4940, 38.5762]]); settle(page); page.wait_for_timeout(500); page.screenshot(path=f"{out}/overhang.png")
    # pick the street nearest the middle and look at it from behind the tall blocks
    pid = page.evaluate("""() => { const m = TEST.map, f = m.queryRenderedFeatures({ layers: ['own'] }).sort((a, b) => a.properties.cls - b.properties.cls);
        const id = f[0].id; TEST.pick(id); return id; }""")
    page.evaluate(go, [16.4, 60, 30, None]); settle(page); page.wait_for_timeout(500); page.screenshot(path=f"{out}/picked.png")
    check("the picked street is also drawn over the buildings", page.evaluate("(id) => TEST.map.queryRenderedFeatures({ layers: ['picked-through'] }).some((f) => f.id === id)", pid), pid)
    page.evaluate("() => TEST.pick(null)"); page.wait_for_timeout(300); check("and goes away again", page.evaluate("() => JSON.stringify(TEST.map.getFilter('picked-through')) === JSON.stringify(['==', ['id'], -1])"))
    page.evaluate(go, [13.3, 45, 0, None]); settle(page); check("buildings begin at zoom 13", page.evaluate("() => TEST.map.queryRenderedFeatures({ layers: ['building'] }).length") > 0)
    check("no errors", not page.errors, page.errors[:3]); b.close()
    b, page = open_page(p, tiles=False)
    page.evaluate(go, [15, 55, -20, None]); settle(page); page.evaluate("() => TEST.pick(100)"); page.wait_for_timeout(500); page.screenshot(path=f"{out}/no-tiles.png")
    check("without tiles: no building layer, streets still drawn", page.evaluate("() => !TEST.map.getLayer('building') && TEST.map.queryRenderedFeatures({ layers: ['own'] }).length > 100"))
    b.close()
print("map: passed" if not fails else f"map: {len(fails)} failed"); sys.exit(bool(fails))
