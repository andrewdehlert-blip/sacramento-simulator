import { h, chip, exact, safeUrl } from "./ui.js";

const two = (v) => (v == null ? "unknown" : v.toFixed(2));

function rating(o) {
  if (o.ci_low != null && o.ci_low <= 0.5) return "That is not clearly better than guessing";
  if (o.auc < 0.6) return "That is only a little better than guessing";
  if (o.auc < 0.75) return "That is better than guessing, but far from sure";
  return "That is clearly better than guessing";
}
/** One plain line for the "What's missing" view. */
export function verdict(v, type) {
  if (!v?.overall || v.overall.auc == null) return "Nobody has tested these gap scores yet, so treat them as untested.";
  const own = v.by_type?.[type], use = own?.auc != null ? own : v.overall;
  return `When tested against real businesses${own?.auc != null ? " of this type" : ""}, the model scored ${two(use.auc)}, where 0.50 is guessing and 1.00 is perfect. ${rating(use)}.`;
}

export function aboutContent(D, { check, close }) {
  const m = D.meta, v = D.validation, o = v?.overall, counted = ["people", "jobs", "businesses", "spaces"].filter((k) => typeof m.counts?.[k] === "number").map((k) => `${exact(m.counts[k])} ${k === "spaces" ? "listed spaces" : k}`), list = (x) => (Array.isArray(x) ? x : x ? [x] : []);
  return h("div", { class: "sheetin" },
    h("div", { class: "row" }, h("h2", { id: "about-title" }, "About the numbers"), h("button", { on: { click: close }, autofocus: true }, "Close")),
    h("p", { class: "lead" }, "These are estimates, not financial advice."),
    m.fixture && h("p", { class: "lead" }, "This is TEST DATA. Every number is made up."),
    h("p", {}, "Last worked out: ", String(m.generated || "unknown").slice(0, 10), ". ", counted.length > 0 && `It covers ${counted.join(", ")}, in and around the map area.`),
    D.missing.length > 0 && h("p", {}, "Some files did not load: " + D.missing.join(", ") + "."),
    h("h3", {}, "What the labels mean"),
    h("ul", { class: "labels" },
      h("li", {}, chip("measured"), " Counted by a source, such as the Census."),
      h("li", {}, chip("estimated"), " Worked out from those counts."),
      h("li", {}, chip("assumed"), " Our own judgement. It could be wrong.")),
    h("h3", {}, "Does the model work?"),
    o?.auc != null ? [
      h("p", {}, `It scored ${two(o.auc)}, where 0.50 is guessing and 1.00 is perfect. The likely range is ${two(o.ci_low)} to ${two(o.ci_high)}, from ${o.n == null ? "an unknown number of" : exact(o.n)} tests. ${rating(o)}.`),
      v.baseline?.auc != null && h("p", {}, v.baseline.auc >= o.auc ? `A simple rule did as well or better: “${v.baseline.name}” scored ${two(v.baseline.auc)}.` : `A simple rule, “${v.baseline.name}”, scored ${two(v.baseline.auc)}.`),
      h("p", {}, "How it was tested: ", String(v.method || "not described")),
      list(v.limits).length > 0 && h("ul", {}, list(v.limits).map((x) => h("li", {}, String(x)))),
      v.by_type && h("details", {}, h("summary", {}, "Results for each type of business"), h("div", { class: "scroll", tabindex: 0, role: "region", "aria-label": "Results by type" }, h("table", {},
        h("thead", {}, h("tr", {}, ["Type", "Score", "Likely range", "Tests"].map((x) => h("th", { scope: "col" }, x)))),
        h("tbody", {}, Object.entries(v.by_type).map(([t, r]) => h("tr", {}, h("th", { scope: "row" }, m.types?.[t]?.label || t), h("td", {}, two(r?.auc)), h("td", {}, r?.ci_low == null ? "unknown" : `${two(r.ci_low)} to ${two(r.ci_high)}`), h("td", {}, r?.n == null ? "unknown" : exact(r.n)))))))),
    ] : h("p", {}, "No test has been published yet. Treat the gap scores as untested."),
    h("h3", {}, "How “Add a business” works"),
    h("p", {}, "People’s yearly spending or visits are shared between nearby businesses of the same type. Closer ones get more. Some always goes elsewhere, online or unspent. Adding one shares it out again. Every business is treated as average: size, price, quality, parking and rivers are ignored."),
    check && h("p", {}, check.worst < 0.01 ? `Your browser repeats the published sums to within 1% for all ${check.tried} types.` : `Your browser’s sums differ from the published ones by up to ${(check.worst * 100).toFixed(1)}%. Treat “before and after” figures with extra care.`),
    list(m.assumptions).length > 0 && [h("h3", {}, "What we assumed"), h("ul", { class: "assume" }, m.assumptions.map((a) => h("li", {}, String(a.text).replace(/\.$/, ""), a.value != null ? `: ${typeof a.value === "object" ? JSON.stringify(a.value) : a.value} ` : " ", chip(a.status))))],
    D.flows?.note && [h("h3", {}, "The moving dots"), h("p", {}, String(D.flows.note))],
    h("h3", {}, "Where the figures come from"),
    list(m.sources).length ? h("ul", { class: "sources" }, m.sources.map((s) => {
      const url = safeUrl(s.url);
      return h("li", {}, url ? h("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, String(s.name)) : h("b", {}, String(s.name)), " ", chip(s.status),
        h("span", {}, [s.what, "Date: " + (s.date || "unknown"), s.rows != null && exact(s.rows) + (s.rows === 1 ? " row" : " rows"), s.licence && "License: " + s.licence].filter(Boolean).join(". ")));
    })) : h("p", {}, "No sources were listed with this data."),
    h("p", {}, "Most businesses, the street map and place names: ", h("a", { href: "https://www.openstreetmap.org/copyright", target: "_blank", rel: "noopener" }, "© OpenStreetMap contributors"), ", under the Open Database License. Map tiles: ",
      h("a", { href: "https://openfreemap.org/", target: "_blank", rel: "noopener" }, "OpenFreeMap"), " and ", h("a", { href: "https://openmaptiles.org/", target: "_blank", rel: "noopener" }, "© OpenMapTiles"), "."),
    h("p", {}, "Race and ethnicity are never used."));
}
