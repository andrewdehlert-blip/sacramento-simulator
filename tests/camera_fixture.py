"""Stand-in background tiles for the camera tests: streets from the page's own file and made-up buildings on Downtown blocks.
The real tile server can't be reached from every test machine. These buildings are NOT real; they only prove how the map draws them."""
import json, math, pathlib, struct

ROOT = pathlib.Path(__file__).resolve().parent.parent
EXTENT = 4096


def _varint(n):
    out = bytearray()
    while n > 127:
        out.append(n & 127 | 128); n >>= 7
    out.append(n)
    return bytes(out)


def _field(num, kind, body):
    return _varint(num << 3 | kind) + (_varint(len(body)) + body if kind == 2 else _varint(body))


def _geometry(kind, lines):
    out, x, y, zig = [], 0, 0, lambda v: v << 1 if v >= 0 else (-v << 1) - 1
    for line in lines:
        for i, (px, py) in enumerate(line):
            if i == 0: out.append(1 << 3 | 1)
            if i == 1: out.append(len(line) - 1 << 3 | 2)
            out += [zig(px - x), zig(py - y)]; x, y = px, py
        if kind == 3: out.append(1 << 3 | 7)
    return b"".join(map(_varint, out))


def layer(name, features):
    """features: (kind 2 line or 3 polygon, lines, properties)"""
    keys, values, body = {}, {}, b""
    for kind, lines, props in features:
        tags = b"".join(_varint(keys.setdefault(k, len(keys))) + _varint(values.setdefault(v, len(values))) for k, v in props.items())
        body += _field(2, 2, _field(2, 2, tags) + _field(3, 0, kind) + _field(4, 2, _geometry(kind, lines)))
    out = _field(15, 0, 2) + _field(1, 2, name.encode()) + body
    for k in keys: out += _field(3, 2, k.encode())
    for v in values:
        out += _field(4, 2, _field(1, 2, v.encode()) if isinstance(v, str) else _varint(3 << 3 | 1) + struct.pack("<d", v))
    return _field(3, 2, out + _field(5, 0, EXTENT))


def merc(lon, lat): return (lon + 180) / 360, (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2


def buildings():
    """Blocks turned like Sacramento's grid, taller toward the Capitol Mall, one tower with an overhang (render_min_height)."""
    out, lat0, lon0, turn = [], 38.5767, -121.4934, math.radians(-18.4)
    kx, ky = 1 / (111320 * math.cos(math.radians(lat0))), 1 / 110940
    put = lambda x, y: merc(lon0 + (x * math.cos(turn) - y * math.sin(turn)) * kx, lat0 + (x * math.sin(turn) + y * math.cos(turn)) * ky)
    box = lambda x, y, w, d: [put(x, y), put(x, y + d), put(x + w, y + d), put(x + w, y)]  # clockwise, or the walls show inside out
    for i in range(-14, 24):
        for j in range(-9, 10):
            for k in range(4):
                x, y, n = i * 122 + 12 + (k % 2) * 48, j * 122 + 12 + (k // 2) * 48, (i * 7 + j * 13 + k * 5) % 11
                if n == 3 or (i == -1 and j == -1): continue
                far = math.hypot(i, j * 1.4)
                out.append((box(x, y, 40, 40), {"render_height": float(max(5, (110 if n == 1 else 45) * max(0, 1 - far / 9) + 5 + n)), "render_min_height": 0.0}))
    out.append((box(-60, -50, 40, 40), {"render_height": 90.0, "render_min_height": 45.0}))  # in the empty block: it floats, and the ground under it must show
    return out


STREETS = json.loads((ROOT / "data/site/streets.json").read_text())["streets"]
BOXES, LINES = buildings(), []
for s in STREETS:
    x = y = 0; at = []
    for i in range(0, len(s[2]), 2):
        x += s[2][i]; y += s[2][i + 1]; at.append(merc(x / 1e5, y / 1e5))
    xs, ys = [p[0] for p in at], [p[1] for p in at]
    LINES.append((min(xs), min(ys), max(xs), max(ys), at, "primary" if s[1] <= 2 else "minor"))


def tile(z, x, y):
    n = 2 ** z; w = .02
    x0, y0, x1, y1 = (x - w) / n, (y - w) / n, (x + 1 + w) / n, (y + 1 + w) / n
    spot = lambda p: (round((p[0] * n - x) * EXTENT), round((p[1] * n - y) * EXTENT))
    roads = [(2, [[spot(p) for p in at]], {"class": c}) for a, b, c2, d, at, c in LINES if a < x1 and c2 > x0 and b < y1 and d > y0 and (z >= 12 or c == "primary")]
    blocks = [(3, [[spot(p) for p in b]], h) for b, h in BOXES if z >= 13 and any(x0 < px < x1 and y0 < py < y1 for px, py in b)]
    return (layer("transportation", roads) if roads else b"") + (layer("building", blocks) if blocks else b"")


def serve(context, tiles=True, asked=None):
    """Answer the page's calls to the tile server from here."""
    def answer(route):
        path = route.request.url.split("tiles.openfreemap.org")[1]
        if asked is not None: asked.append(path)
        if not tiles: return route.abort()
        head = {"access-control-allow-origin": "*"}
        if path == "/planet": return route.fulfill(json={"tilejson": "3.0.0", "tiles": ["https://tiles.openfreemap.org/t/{z}/{x}/{y}.pbf"], "minzoom": 0, "maxzoom": 14}, headers=head)
        if path.startswith("/t/"): return route.fulfill(body=tile(*map(int, path[3:-4].split("/"))), content_type="application/x-protobuf", headers=head)
        return route.fulfill(body=b"", content_type="application/x-protobuf", headers=head)  # empty letters: names are not drawn
    context.route("https://tiles.openfreemap.org/**", answer)
