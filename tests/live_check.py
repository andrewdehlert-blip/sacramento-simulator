"""Open the live page once and take pictures of what a visitor sees."""
import pathlib, json
from playwright.sync_api import sync_playwright
out = pathlib.Path("live"); out.mkdir(exist_ok=True)
U = "https://andrewdehlert-blip.github.io/sacramento-simulator/"
log = []
with sync_playwright() as p:
    b = p.chromium.launch(args=["--use-gl=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
    for name, vp in (("desk", (1280, 800)), ("phone", (390, 800))):
        pg = b.new_page(viewport=dict(width=vp[0], height=vp[1]), reduced_motion="reduce"); err = []
        pg.on("pageerror", lambda e: err.append(str(e))); pg.on("console", lambda m: err.append(m.text[:200]) if m.type == "error" else None)
        pg.goto(U); pg.wait_for_selector("html[data-ready]", timeout=90000)
        pg.evaluate("()=>{const s=document.getElementById('scrub');s.value=780;s.dispatchEvent(new Event('input'))}")
        if name == "phone": pg.click("#panel-toggle")
        pg.click("#tabs [data-v=sites]"); pg.wait_for_selector("#site-type option:nth-child(3)", state="attached", timeout=60000); pg.wait_for_timeout(15000)
        pg.select_option("#site-type", "tutoring"); pg.wait_for_timeout(6000); pg.screenshot(path=out / f"{name}_1.png")
        log.append([name, pg.inner_text("#site-results")[:300]])
        pg.click("#site-results .result >> nth=0"); pg.wait_for_timeout(15000); pg.screenshot(path=out / f"{name}_2.png")
        if name == "desk":
            pg.mouse.move(560, 380); pg.mouse.down(button="middle"); pg.mouse.move(700, 180, steps=14); pg.mouse.up(button="middle"); pg.wait_for_timeout(15000); pg.screenshot(path=out / "desk_tilt.png")
            pg.evaluate("()=>{const s=document.getElementById('scrub');s.value=1290;s.dispatchEvent(new Event('input'))}"); pg.wait_for_timeout(9000); pg.screenshot(path=out / "desk_night.png")
        log.append([name, "errors", err]); pg.close()
    b.close()
(out / "log.json").write_text(json.dumps(log, indent=1))
