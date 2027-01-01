/** Screen position from map position, quick enough for thousands of points a frame.
 *  Worked out from the camera itself, so it stays right when the map is tilted and turned.
 *  `x` and `y` run from 0 to 1 across the world (see mercX and mercY in people.js).
 *  Fills out.sx, out.sy and out.visible. Visible is false for ground behind the camera or past the horizon:
 *  don't draw those. It is still true for points a little off the screen, so tails can run over the edge. */
export function projector(map) {
  const c = map.getCenter(), mid = map.project(c), R = Math.PI / 180, size = 512 * 2 ** map.getZoom();
  const ox = (c.lng + 180) / 360, oy = (1 - Math.asinh(Math.tan(c.lat * R)) / Math.PI) / 2;
  const far = map.getContainer().clientHeight / 2 / Math.tan(map.getVerticalFieldOfView() * R / 2); // camera to center, in pixels
  const b = map.getBearing() * R, p = map.getPitch() * R, cx = Math.cos(b) * size, sx = Math.sin(b) * size, cp = Math.cos(p), sp = Math.sin(p) / far;
  const near = .05, end = 40; // depth against the center's: closer is behind or at the lens, farther is a thin line at the horizon
  return (x, y, o) => {
    x -= ox; y -= oy;
    const up = x * sx - y * cx, w = 1 + up * sp;
    o.visible = w > near && w < end;
    o.sx = mid.x + (x * cx + y * sx) / w; o.sy = mid.y - up * cp / w;
  };
}
