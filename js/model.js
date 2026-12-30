// The shared formula from docs/DATA_FORMAT.md, so the page can answer "what if" at once.
// No page code in here: tests/model.test.mjs runs it in Node.

export const W0 = 0.5;        // outside option: go elsewhere, shop online, go without
export const SAME_CELL_KM = 0.12;

const RAD = Math.PI / 180;
const EARTH_KM = 6371.0088;

export function distanceKm(lat1, lon1, lat2, lon2) {
  const a = Math.sin((lat2 - lat1) * RAD / 2) ** 2 +
    Math.cos(lat1 * RAD) * Math.cos(lat2 * RAD) * Math.sin((lon2 - lon1) * RAD / 2) ** 2;
  return 2 * EARTH_KM * Math.asin(Math.min(1, Math.sqrt(a)));
}

// The same straight-line distance, from points on a unit sphere worked out once: much faster in long loops.
const spheres = new WeakMap();
function sphere(cells) {
  let p = spheres.get(cells);
  if (!p) {
    const n = cells.lat.length;
    p = { x: new Float64Array(n), y: new Float64Array(n), z: new Float64Array(n) };
    for (let i = 0; i < n; i++) {
      const a = cells.lat[i] * RAD, o = cells.lon[i] * RAD;
      p.x[i] = Math.cos(a) * Math.cos(o); p.y[i] = Math.cos(a) * Math.sin(o); p.z[i] = Math.sin(a);
    }
    spheres.set(cells, p);
  }
  return p;
}
function pull(p, i, j, beta) {
  if (i === j) return Math.exp(-SAME_CELL_KM / beta);
  const dx = p.x[i] - p.x[j], dy = p.y[i] - p.y[j], dz = p.z[i] - p.z[j];
  return Math.exp(-2 * EARTH_KM * Math.asin(Math.sqrt(dx * dx + dy * dy + dz * dz) / 2) / beta);
}

/** Pull of an outlet in cell j on every cell i. */
export function weightsFrom(cells, j, beta) {
  const n = cells.lat.length;
  const w = new Float64Array(n), p = sphere(cells);
  for (let i = 0; i < n; i++) w[i] = pull(p, i, j, beta);
  return w;
}

/** Sum of pulls felt in each cell, for a list of outlet cells (repeats count). */
export function totalPull(cells, outletCells, beta) {
  const W = new Float64Array(cells.lat.length);
  const count = new Map();
  for (const j of outletCells) count.set(j, (count.get(j) || 0) + 1);
  for (const [j, c] of count) {
    const w = weightsFrom(cells, j, beta);
    for (let i = 0; i < W.length; i++) W[i] += c * w[i];
  }
  return W;
}

export function unmetPerCell(D, W) {
  return Float64Array.from(D, (d, i) => d * W0 / (W0 + W[i]));
}

/** Draw of one more outlet at j, on top of the outlets already summed in W. */
export function newOutletAt(cells, D, W, j, beta) {
  let sum = 0;
  const p = sphere(cells);
  for (let i = 0; i < D.length; i++) {
    if (!D[i]) continue;
    const w = pull(p, i, j, beta);
    sum += D[i] * w / (W0 + W[i] + w);
  }
  return sum;
}

/**
 * One outlet's effect, given everything else that is open (`others` = pull without it).
 * draw = fromOthers + newlyServed, exactly.
 */
export function outletEffect(cells, D, others, j, beta) {
  const w = weightsFrom(cells, j, beta);
  let draw = 0, fromOthers = 0, newlyServed = 0;
  for (let i = 0; i < D.length; i++) {
    const before = W0 + others[i], after = before + w[i];
    draw += D[i] * w[i] / after;
    fromOthers += D[i] * others[i] * (1 / before - 1 / after);
    newlyServed += D[i] * W0 * (1 / before - 1 / after);
  }
  return { draw, fromOthers, newlyServed, w };
}

/** Draw of an outlet at k that is already counted in W. */
export function drawAt(cells, D, W, k, beta) {
  const w = weightsFrom(cells, k, beta);
  let s = 0;
  for (let i = 0; i < D.length; i++) s += D[i] * w[i] / (W0 + W[i]);
  return s;
}

/** new_outlet for the listed cells, in small slices so the page stays responsive. */
export async function newOutletMany(cells, D, W, targets, beta, isStale) {
  const out = new Array(cells.lat.length).fill(null);
  let t = now();
  for (const j of targets) {
    out[j] = newOutletAt(cells, D, W, j, beta);
    if (now() - t > 12) {
      await new Promise((r) => setTimeout(r, 0));
      if (isStale && isStale()) return null;
      t = now();
    }
  }
  return out;
}
const now = () => performance.now();
