// Turning and tilting the map: the middle mouse button, and a small button for people without one.
const TURN = .5, TILT = .35; // degrees for each pixel dragged
const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Hold the middle mouse button and drag: left and right turn the map, up and down tilt it. Returns a function that takes it away again. */
export function middleDrag(map) {
  const box = map.getCanvasContainer(), canvas = map.getCanvas();
  let held = false, x = 0, y = 0, bearing = 0, pitch = 0, frame = 0, before = 0, cursor = "";
  const clamp = (v) => Math.min(map.getMaxPitch(), Math.max(map.getMinPitch(), v));

  // The camera follows the hand a few hundredths of a second behind, which hides the steps of a coarse mouse.
  function step(now) {
    const f = calm() ? 1 : 1 - Math.exp(-Math.min(100, now - before) / 45), db = bearing - map.getBearing(), turn = db - 360 * Math.round(db / 360), tilt = pitch - map.getPitch();
    before = now;
    const done = Math.abs(turn) < .05 && Math.abs(tilt) < .05;
    if (turn || tilt) map.jumpTo({ bearing: map.getBearing() + (done ? turn : turn * f), pitch: map.getPitch() + (done ? tilt : tilt * f) });
    frame = done ? 0 : requestAnimationFrame(step);
  }
  function wake() { if (!frame) { before = performance.now() - 16; frame = requestAnimationFrame(step); } }
  function halt() { cancelAnimationFrame(frame); frame = 0; }

  function down(e) {
    if (e.button !== 1) { halt(); return; }
    e.preventDefault(); // no autoscroll icon
    if (held || e.buttons !== 4) return; // another button is already dragging
    halt(); map.stop();
    held = true; x = e.clientX; y = e.clientY; bearing = map.getBearing(); pitch = map.getPitch();
    cursor = canvas.style.cursor; canvas.style.cursor = "grabbing";
    for (const [k, f] of on) addEventListener(k, f, true);
  }
  function move(e) {
    if (!(e.buttons & 4)) { end(); return; } // let go where the page couldn't see it
    e.stopPropagation(); // the map would look up the street under the pointer each time
    bearing += (e.clientX - x) * TURN; pitch = clamp(pitch - (e.clientY - y) * TILT);
    x = e.clientX; y = e.clientY; wake();
  }
  function up(e) { if (e.button === 1) { e.preventDefault(); end(); } }
  function end() {
    if (!held) return;
    held = false; canvas.style.cursor = cursor;
    for (const [k, f] of on) removeEventListener(k, f, true);
  }
  const block = (e) => { e.preventDefault(); e.stopPropagation(); }; // no clicks from other buttons while turning
  const on = [["mousemove", move], ["mouseup", up], ["blur", (e) => { if (e.target === window) end(); }], ["mousedown", block], ["click", block], ["contextmenu", block]];
  const aux = (e) => { if (e.button === 1) e.preventDefault(); }; // Linux pastes on a middle click

  box.addEventListener("mousedown", down); box.addEventListener("auxclick", aux);
  box.addEventListener("wheel", halt, { passive: true }); box.addEventListener("touchstart", halt, { passive: true });
  return () => { end(); halt(); box.removeEventListener("mousedown", down); box.removeEventListener("auxclick", aux); box.removeEventListener("wheel", halt); box.removeEventListener("touchstart", halt); };
}

/** A small button that switches between flat and tilted. Sits with the zoom buttons. */
export function tiltButton(map, corner = "bottom-left") {
  const box = document.createElement("div"), b = document.createElement("button");
  box.className = "maplibregl-ctrl maplibregl-ctrl-group tilt-ctrl"; b.type = "button"; box.append(b);
  Object.assign(b.style, { color: "#12343b", fontSize: "14px", fontWeight: "600" });
  const tilted = () => map.getPitch() > 5;
  const show = () => {
    const t = tilted(), word = t ? "Flat" : "Tilt";
    if (b.textContent !== word) { b.textContent = word; b.title = t ? "Look straight down, north up" : "Tilt the map to see raised buildings"; b.setAttribute("aria-label", t ? "Flat map, north up" : "Tilt map"); }
  };
  b.onclick = () => {
    const turned = Math.abs(map.getBearing()) > 1;
    map.easeTo(tilted() ? { pitch: 0, bearing: 0, duration: 700 } : { pitch: Math.min(55, map.getMaxPitch()), bearing: turned ? map.getBearing() : -20, duration: 900 });
  };
  const control = { onAdd() { map.on("pitch", show); show(); return box; }, onRemove() { map.off("pitch", show); box.remove(); } };
  map.addControl(control, corner);
  return control;
}
