"""Opens the real page for the camera tests, with the lead's three-line hookup patched into js/app.js if it isn't there yet."""
import functools, http.server, os, threading
from playwright.sync_api import sync_playwright
import camera_fixture as fixture

PORT = int(os.environ.get("CAMERA_PORT", 8771))
ARGS = ["--disable-dev-shm-usage", "--use-gl=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass


def start():
    s = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Quiet, directory=str(fixture.ROOT)))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def app_js():
    s = (fixture.ROOT / "js/app.js").read_text()
    if "projector.js" not in s:
        a = s.index("/** Screen position from map position."); b = s.index("function drawPeople")
        s = 'import { projector } from "./projector.js";\n' + s[:a] + s[b:]
        s = s.replace("P = projector()", "P = projector(M.map)").replace("P(out.x, out.y, out);", "P(out.x, out.y, out); if (!out.visible) continue;", 1)
        s = s.replace("P(was.x, was.y, was); tx = was.sx; ty = was.sy;", "P(was.x, was.y, was); if (was.visible) { tx = was.sx; ty = was.sy; }")
    if "camera.js" not in s:
        s = 'import { middleDrag, tiltButton } from "./camera.js";\n' + s.replace('M.map.on("move"', 'middleDrag(M.map); tiltButton(M.map); M.map.on("move"', 1)
    return s.replace('M.map.on("move"', 'window.TEST = M; window.S = S; M.map.on("move"', 1)


def open_page(p, tiles=True, asked=None, **kw):
    b = p.chromium.launch(args=ARGS)
    c = b.new_context(**{"viewport": {"width": 1280, "height": 800}, **kw})
    fixture.serve(c, tiles, asked)
    c.route("**/js/app.js", lambda r: r.fulfill(body=app_js(), content_type="text/javascript"))
    page = c.new_page(); page.errors = []
    page.on("console", lambda m: m.type == "error" and page.errors.append(m.text)); page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.goto(f"http://127.0.0.1:{PORT}/index.html"); 
    for _ in range(300):  # the page's own rules block wait_for_function
        if page.evaluate("() => !!window.TEST"): break
        page.wait_for_timeout(200)
    else: raise RuntimeError(f"the page did not start: {page.errors}")
    page.evaluate("() => { const n = document.getElementById('play'); if (S.playing) n.click(); }")
    return b, page


def settle(page, ms=60000):
    page.evaluate("() => new Promise((ok) => { const m = TEST.map; if (m.loaded() && !m.isMoving()) ok(); else m.once('idle', ok); setTimeout(ok, 40000); })")
