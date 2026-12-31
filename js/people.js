// The sample of simulated people: decode their routes and find where each one is at a given minute.
const R = Math.PI / 180;
export const mercX = (lon) => (lon + 180) / 360;
export const mercY = (lat) => (1 - Math.asinh(Math.tan(lat * R)) / Math.PI) / 2;

export function decode(file) {
  return file.people.map(([kind, income, legs, livesHere]) => ({
    kind, income, livesHere, i: 0,
    legs: legs.map(([mode, t0, t1, why, p]) => {
      const n = p.length / 2, x = new Float64Array(n), y = new Float64Array(n), s = new Float64Array(n);
      let lon = 0, lat = 0;
      for (let i = 0; i < n; i++) {
        lon += p[2 * i]; lat += p[2 * i + 1];
        x[i] = mercX(lon / 1e5); y[i] = mercY(lat / 1e5);
        if (i) s[i] = s[i - 1] + Math.hypot(x[i] - x[i - 1], y[i] - y[i - 1]);
      }
      return { mode, t0, t1, why, x, y, s };
    }),
  }));
}

function along(leg, f, out) {
  const d = Math.min(1, Math.max(0, f)) * leg.s[leg.s.length - 1];
  let a = 0, b = leg.s.length - 1;
  while (b - a > 1) { const m = (a + b) >> 1; if (leg.s[m] <= d) a = m; else b = m; }
  const g = leg.s[b] > leg.s[a] ? (d - leg.s[a]) / (leg.s[b] - leg.s[a]) : 0;
  out.x = leg.x[a] + (leg.x[b] - leg.x[a]) * g;
  out.y = leg.y[a] + (leg.y[b] - leg.y[a]) * g;
}

const HOME = 0, LEAVE = 7;
/** Fills `out` with x, y, moving, mode. Returns false when the person is not in the area. */
export function whereIs(p, t, out) {
  const L = p.legs;
  if (p.i >= L.length || L[p.i].t0 > t) p.i = 0;
  while (p.i < L.length && L[p.i].t1 < t) p.i++;
  const next = L[p.i], prev = L[p.i - 1];
  if (next && next.t0 <= t) { along(next, (t - next.t0) / (next.t1 - next.t0), out); out.moving = true; out.mode = next.mode; return true; }
  out.moving = false; out.mode = 0;
  if (!prev) { if (!p.livesHere) return false; out.x = next.x[0]; out.y = next.y[0]; return true; }
  const e = prev.x.length - 1;
  if (!next && !p.livesHere && (prev.why === HOME || prev.why === LEAVE)) return false;
  if (prev.mode !== 0 && prev.why === HOME && !p.livesHere) return false;
  if (p.livesHere && prev.mode !== 0 && prev.why !== HOME && next && next.mode !== 0) return false; // out of the area until they ride back
  out.x = prev.x[e]; out.y = prev.y[e];
  return true;
}
