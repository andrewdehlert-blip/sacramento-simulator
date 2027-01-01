// The "How accurate is this?" page. All numbers come from data/site/accuracy.json (scripts/check_openings.mjs).
const $ = (q) => document.querySelector(q), d = await (await fetch("data/site/accuracy.json", { cache: "no-cache" })).json(), A = d.all;
const el = (t, c, x) => { const e = document.createElement(t); if (c) e.className = c; if (x != null) e.textContent = x; return e; };
const link = (text, url) => { const a = el("a", "", text); if (/^https?:/.test(url || "")) { a.href = url; a.rel = "noopener"; } return a; };
const row = (q, cells) => { const tr = $(`${q} tbody`).insertRow(); for (const c of cells) { const td = tr.insertCell(); td.append(...[c ?? ""].flat()); } return tr; };
const pct = (a, b) => (b ? Math.round((100 * a) / b) : 0), NAME = { low: "Low risk", medium: "Medium risk", high: "High risk" }, label = Object.fromEntries(d.by_type.map((t) => [t.type, t.label]));
const MONTH = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"], month = (s) => (/^\d{4}-\d{2}/.test(s || "") ? `${MONTH[+s.slice(5, 7) - 1]} ${s.slice(0, 4)}` : s || "unknown");

$("#answer").textContent = `Our risk level matched what really happened for ${A.matched} of ${A.shops} shops (${pct(A.matched, A.shops)}%).`;
const guess = Math.max(A.lasted, A.shops - A.lasted), better = A.matched - guess;
$("#meaning").textContent = `${A.lasted} of the ${A.shops} lasted three years. Simply guessing that every shop ${A.lasted * 2 >= A.shops ? "lasts" : "closes"} would have been right ${guess} times, so our scores did ${better > 0 ? "better than" : better ? "worse than" : "no better than"} that guess. `
  + (A.order == null ? "" : `Given one shop that lasted and one that closed, our scores picked the right one ${A.order} times in 100. A coin flip gets 50. `) + `${A.too_gloomy} of the ${A.too_gloomy + A.too_hopeful} misses were too gloomy: we expected the shop to close and it lasted. With so few shops, the true match rate could be anywhere from ${A.matched_range[0]}% to ${A.matched_range[1]}%.`;

// one row for shops that lasted, one for those that closed; marks on the same number are stacked
const NS = "http://www.w3.org/2000/svg", svg = document.createElementNS(NS, "svg"), W = 760, L = 96, R = 20, X = (v) => L + ((W - L - R) * v) / 100;
const put = (t, a, text, parent = svg) => { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); if (text != null) e.textContent = text; parent.append(e); return e; };
const known = d.shops.filter((s) => s.lasted != null), lane = (yes) => { const at = {}; return known.filter((s) => s.lasted === yes).sort((a, b) => a.fails - b.fails).map((s) => { const k = Math.round(s.fails / 2.6); at[k] = (at[k] ?? -1) + 1; return [s, k * 2.6, at[k]]; }); };
const two = [["Lasted", lane(true)], ["Closed", lane(false)]]; let y = 26;
for (const [name, list] of two) {
  const h = Math.max(1, ...list.map((q) => q[2] + 1)) * 19 + 14, base = y + h; put("line", { x1: L, x2: W - R, y1: base, y2: base, class: "axis" }); put("text", { x: 0, y: base - 9, class: "lane" }, name); put("text", { x: 0, y: base + 8, class: "small" }, `${list.length} shop${list.length === 1 ? "" : "s"}`);
  for (const [s, v, n] of list) { const g = put("g", { transform: `translate(${X(Math.min(v, 100))} ${base - 11 - n * 19})`, class: name === "Lasted" ? "good" : "bad" }); put("title", {}, `${s.name}, ${label[s.type]}: fails ${s.fails} in 100`, g); if (name === "Lasted") put("circle", { r: 7 }, null, g); else put("path", { d: "M-5.5-5.5 5.5 5.5M5.5-5.5-5.5 5.5" }, null, g); }
  y = base + 22;
}
put("line", { x1: X(40), x2: X(40), y1: 20, y2: y - 20, class: "cut" }); put("text", { x: X(40) - 6, y: 13, class: "small end" }, "We expect it to last"); put("text", { x: X(40) + 6, y: 13, class: "small" }, "We expect it to close");
for (const v of [0, 20, 40, 60, 80, 100]) put("text", { x: X(v), y: y + 4, class: "small mid" }, v);
put("text", { x: X(50), y: y + 24, class: "small mid" }, "Failures in 100 runs"); svg.setAttribute("viewBox", `0 0 ${W} ${y + 32}`); svg.setAttribute("role", "img"); svg.setAttribute("aria-label", "Failure numbers of shops that lasted and shops that closed. The same numbers are in the table of every shop below."); $("#strip").append(svg);

for (const l of d.levels) row("#levels", [NAME[l.level], l.shops, l.shops ? `${l.lasted} of ${l.shops} (${pct(l.lasted, l.shops)}%)` : "None to check"]);
const off = d.by_type.filter((t) => /off/.test(t.verdict)), few = d.by_type.filter((t) => t.shops < 3);
$("#off").textContent = (off.length ? `Scores look off for: ${off.map((t) => `${t.label.toLowerCase()} (${t.verdict.replace("looks off: ", "")})`).join(", ")}. ` : "No type stands out as clearly off. ") + (few.length ? `Too few shops to judge: ${few.map((t) => t.label.toLowerCase()).join(", ")}. ` : "") + "“Looks off” means our average failure number and the real share of closings are more than 30 points apart. With so few shops of each type, it is a hint, not proof.";
for (const t of d.by_type) row("#types", [t.label, t.shops, t.shops ? `${t.average_fails} in 100` : "", t.shops ? `${t.shops - t.lasted} of ${t.shops}` : "", t.verdict[0].toUpperCase() + t.verdict.slice(1)]);
const way = (name, s, m = s.matched) => s.shops && row("#ways", [name, s.shops, s.lasted, `${m} of ${s.shops} (${pct(m, s.shops)}%)`]);
way("All shops, with the money they need", A); way("All shops, with the page’s example of $150,000", A, A.matched_example); way("Independent shops only", d.independent); way("Chains only", d.chains); way("Drawn at random from the city register", d.random_draw); way("Found in opening news", d.from_news);
for (const s of [...d.shops].sort((a, b) => a.fails - b.fails)) {
  const src = (q, name) => (q ? [q.url ? link(name, q.url) : el("span", "", name), q.text ? el("small", "", q.text) : ""] : []);
  row("#shops", [[el("strong", "", s.name), el("small", "", `${label[s.type]}, ${s.address}${s.chain ? ", chain" : ""}`)], [month(s.opened), el("br"), ...src(s.opened_source, "Source")],
    [`${s.lasted == null ? "Can’t tell" : s.lasted ? "Lasted" : "Closed within three years"}${s.now === "closed" && s.lasted ? `, closed ${month(s.closed)}` : s.now === "open" ? ", still open" : s.closed ? `, ${month(s.closed)}` : ""}`, el("br"), ...src(s.outcome_source, "Source"), s.confidence === "low" ? el("small", "", "Weak evidence") : ""],
    [`${s.fails}`, el("small", "", `${s.fails_example} with $150,000`)], s.match == null ? "Not counted" : s.match ? "Yes" : "No"]).className = s.match === false ? "miss" : "";
}
for (const t of d.how || []) $("#how").append(el("li", "", t));
$("#made").textContent = `Checked ${d.made}. Scores: estimated. Openings and closings: from the sources linked above.`;
