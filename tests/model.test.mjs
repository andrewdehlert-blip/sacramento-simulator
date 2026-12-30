// Run: node --test tests/
import test from "node:test";
import assert from "node:assert/strict";
import * as m from "../js/model.js";

const near = (a, b, e = 1e-9) => assert.ok(Math.abs(a - b) <= e * Math.max(1, Math.abs(b)), `${a} vs ${b}`);
// Two cells one kilometre apart (north-south), beta 1 km.
const dLat = 1 / (6371.0088 * Math.PI / 180);
const cells = { lat: [38.5, 38.5 + dLat], lon: [-121.5, -121.5] };

test("distance", () => near(m.distanceKm(38.5, -121.5, 38.5 + dLat, -121.5), 1, 1e-6));

test("fast and plain distance agree", () => {
  const c = { lat: [38.55, 38.61], lon: [-121.51, -121.4] };
  near(m.weightsFrom(c, 0, 0.8)[1], Math.exp(-m.distanceKm(38.55, -121.51, 38.61, -121.4) / 0.8), 1e-9);
});

test("matches a sum worked by hand", () => {
  // One shop in cell 1. Demand 1000 in cell 0, 500 in cell 1.
  const D = [1000, 500], W = m.totalPull(cells, [1], 1);
  const same = Math.exp(-0.12), far = Math.exp(-1);     // 0.886920, 0.367879
  near(m.unmetPerCell(D, W)[0], 1000 * 0.5 / (0.5 + far), 1e-6);  // 576.12
  near(m.unmetPerCell(D, W)[1], 500 * 0.5 / (0.5 + same), 1e-6);  // 180.26
  // Add one in cell 0.
  const want = 1000 * same / (0.5 + far + same) + 500 * far / (0.5 + same + far);
  near(m.newOutletAt(cells, D, W, 0, 1), want, 1e-6);
  near(m.newOutletAt(cells, D, W, 0, 1), 610.25, 1e-4);
});

test("draw splits exactly into taken and newly served", () => {
  const D = [1000, 500], W = m.totalPull(cells, [1, 1, 0], 1);
  const e = m.outletEffect(cells, D, W, 0, 1);
  near(e.draw, e.fromOthers + e.newlyServed);
  near(e.draw, m.newOutletAt(cells, D, W, 0, 1));
  const after = m.totalPull(cells, [1, 1, 0, 0], 1);
  const drop = [0, 1].reduce((s, i) => s + m.unmetPerCell(D, W)[i] - m.unmetPerCell(D, after)[i], 0);
  near(e.newlyServed, drop);
  // What others lose is what the newcomer takes from them.
  const lost = [1, 1, 0].reduce((s, k) => s + m.drawAt(cells, D, W, k, 1) - m.drawAt(cells, D, after, k, 1), 0);
  near(e.fromOthers, lost);
});

test("sliced version agrees", async () => {
  const D = [1000, 500], W = m.totalPull(cells, [1], 1);
  const r = await m.newOutletMany(cells, D, W, [0], 1);
  near(r[0], m.newOutletAt(cells, D, W, 0, 1));
  assert.equal(r[1], null);
});
