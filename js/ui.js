// Small helpers. Text from the data only ever reaches the page through text nodes.
export const $ = (id) => document.getElementById(id);

export function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || (v === false && !k.startsWith("aria-"))) continue;
    if (k === "on") for (const [ev, fn] of Object.entries(v)) el.addEventListener(ev, fn);
    else if (k === "style") for (const [p, val] of Object.entries(v)) el.style.setProperty(p, val);
    else if (k === "class") el.className = v;
    else if (k === "value" || k === "checked" || k === "selected") el[k] = v;
    else el.setAttribute(k, v === true && !k.startsWith("aria-") ? "" : v);
  }
  for (const kid of kids.flat(Infinity)) if (kid != null && kid !== false) el.append(kid);
  return el;
}

/** Replace children but keep keyboard focus on the control with the same data-key. */
export function fill(el, ...kids) {
  const key = el.contains(document.activeElement) ? document.activeElement.dataset.key : null;
  el.replaceChildren(...kids.flat(Infinity).filter((k) => k != null && k !== false));
  if (key) el.querySelector(`[data-key="${CSS.escape(key)}"]`)?.focus({ preventScroll: true });
}

const nf = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumSignificantDigits: 3 });
const sig3 = (v) => (Math.abs(v) < 1000 ? Math.round(v) : Number(v.toPrecision(3)));
export const num = (v) => (v == null ? "unknown" : nf.format(sig3(v)));
export const exact = (v) => (v == null ? "unknown" : nf.format(v));
export function amount(v, unit, short) {
  if (v == null || !Number.isFinite(v)) return "unknown";
  if (Math.abs(v) < 0.5) v = 0;
  const n = Math.abs(v) < 10000 ? nf.format(sig3(v)) : compact.format(v);
  if (unit === "dollars_per_year") return "$" + n + (short ? "" : " a year");
  return n + (short ? " visits" : " visits a year");
}
export const pct = (v) => Math.round(v * 100) + "%";
export const hourName = (x) => (x === 0 ? "midnight" : x === 12 ? "noon" : (x % 12) + (x < 12 ? " am" : " pm"));

const STATUS = {
  measured: "Measured: counted by a source",
  estimated: "Estimated: worked out from sources",
  assumed: "Assumed: our own judgement",
};
export function chip(status) {
  if (!STATUS[status]) return null;
  return h("span", { class: "chip " + status, title: STATUS[status] }, h("i", { "aria-hidden": "true" }), status);
}

export function safeUrl(u) {
  try {
    const url = new URL(u);
    return url.protocol === "https:" || url.protocol === "http:" ? url.href : null;
  } catch { return null; }
}

/** Break points that split values into 6 bins, on round numbers. */
export function breaks(values) {
  const v = values.filter((x) => x > 0).sort((a, b) => a - b);
  if (!v.length) return [1];
  const out = [];
  for (const q of [0.2, 0.45, 0.7, 0.88, 0.97]) {
    const x = v[Math.floor(q * (v.length - 1))];
    const p = 10 ** Math.floor(Math.log10(x));
    const r = [1, 1.5, 2, 3, 4, 5, 6, 8, 10].reduce((a, b) => (Math.abs(b * p - x) < Math.abs(a * p - x) ? b : a)) * p;
    if (!out.length || r > out[out.length - 1]) out.push(r);
  }
  return out;
}
export function binOf(v, br) {
  if (v == null || !Number.isFinite(v)) return null;
  let b = 0;
  while (b < br.length && v >= br[b]) b++;
  return b;
}
