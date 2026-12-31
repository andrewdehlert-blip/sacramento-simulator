const $ = (q) => document.querySelector(q);
const get = async (u) => (await fetch(u, { cache: "no-cache" })).json();
const link = (text, url) => { const a = document.createElement("a"); a.textContent = text; if (/^https?:/.test(url || "")) a.href = url; return a; };
const row = (body, cells) => { const tr = body.insertRow(); for (const c of cells) tr.insertCell().append(c ?? ""); };
const [s, t] = await Promise.all([get("data/site/sources.json"), get("data/source_terms.json")]);
$("#read").textContent = `Downloaded ${s.read}. The data refreshes early every Monday.`;
for (const x of s.sources) row($("#used tbody"), [link(x.name, x.url), x.used_for, x.date, x.rows.toLocaleString("en-US")]);
const say = { yes: "Yes", no: "No", unclear: "Unclear", "yes with conditions": "Yes, with conditions" };
for (const x of t) row($("#terms tbody"), [link(x.source, x.terms_url), say[x.may_sell_work_based_on_it] || x.may_sell_work_based_on_it, x.conditions]);
