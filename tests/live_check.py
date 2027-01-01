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
        hosts = set(); pg.on("request", lambda r, h=hosts: h.add(r.url.split("/")[2]) if r.url.startswith("http") else None); pg.on("pageerror", lambda e: err.append(str(e))); pg.on("console", lambda m: err.append(m.text[:200]) if m.type == "error" else None)
        pg.goto(U); pg.wait_for_selector("html[data-ready]", timeout=90000)
        pg.evaluate("()=>{const s=document.getElementById('scrub');s.value=780;s.dispatchEvent(new Event('input'))}")
        if name == "phone": pg.click("#panel-toggle")
        log.append([name, "billboards", pg.locator("#boards li").count(), pg.inner_text("#boards li >> nth=0")]); pg.click("#boards button >> nth=0"); pg.wait_for_timeout(9000); pg.screenshot(path=out / f"{name}_boards.png")
        pg.click("#tabs [data-v=best]"); pg.wait_for_selector(".best", timeout=60000); pg.wait_for_timeout(12000); pg.screenshot(path=out / f"{name}_1.png")
        log.append([name, pg.eval_on_selector_all("#best-type option", "q=>q.map(x=>x.textContent)"), pg.inner_text(".best >> nth=0")])
        places = pg.locator(".best").count(); pg.click(".best-head >> nth=0"); pg.wait_for_timeout(12000); pg.screenshot(path=out / f"{name}_2.png")
        pg.click(".best >> nth=0 >> .why summary"); pg.wait_for_timeout(1500); pg.screenshot(path=out / f"{name}_3.png"); log.append([name, pg.inner_text(".best >> nth=0 >> .why")])
        pg.goto(U + "accuracy.html"); pg.wait_for_selector("#made:not(:empty)", timeout=60000); pg.screenshot(path=out / f"{name}_acc.png"); log.append([name, "places", places, pg.inner_text("#answer"), pg.locator("#shops tbody tr").count(), pg.evaluate("document.documentElement.scrollWidth")])
        log.append([name, "hosts", sorted(hosts), "checks", pg.goto(U) and pg.wait_for_selector("html[data-ready]", timeout=60000) and [pg.evaluate("document.getElementById('car-check').textContent"), pg.evaluate("document.getElementById('foot-check').textContent"), pg.evaluate("document.querySelector('.match-rate').textContent"), pg.evaluate("document.getElementById('note').textContent")]]); log.append([name, "errors", err]); pg.close()
    b.close()
(out / "log.json").write_text(json.dumps(log, indent=1))
