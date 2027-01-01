"""Pictures of the map flat, tilted and turned, by day and at night. Usage: python3 tests/camera_shots.py <folder>"""
import pathlib, sys
from playwright.sync_api import sync_playwright
from camera_page import open_page, settle, start

out = pathlib.Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
VIEWS = {"flat": (15.6, 0, 0), "tilted": (15.6, 55, -20), "turned": (15.6, 60, 130), "city": (12.4, 55, -20), "near": (13.8, 55, -20), "street": (17.3, 60, 40)}
start()
with sync_playwright() as p:
    b, page = open_page(p)
    for when, t in (("day", 720), ("evening", 1100), ("night", 1320)):
        if len(sys.argv) > 2 and when not in sys.argv[2:]: continue
        for name, (z, pitch, bearing) in VIEWS.items():
            if when == "evening" and name != "tilted": continue
            page.evaluate("([t, z, pitch, bearing]) => { const e = document.getElementById('scrub'); e.value = t; e.dispatchEvent(new Event('input', { bubbles: true })); TEST.map.jumpTo({ center: [-121.4934, 38.5767], zoom: z, pitch, bearing }); }", [t, z, pitch, bearing])
            settle(page); page.wait_for_timeout(700); page.screenshot(path=out / f"{when}-{name}.png")
    print("errors:", page.errors)
    b.close()
