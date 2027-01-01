// Failure risk: opens one business at one place 1,000 times, 36 months from signing the lease, with good, normal and bad luck.
// Pure module: no imports, no page, no clock, no Math.random. The same seed gives the same answer. Rules in docs/SCORING.md. Checked against 22 real shops: docs/ACCURACY.md.
// settings.money null: no budget. The owner starts with what this place usually needs (opening costs and a 6 month reserve).
const N = 1000, MONTHS = 36, WEEKS = 52 / 12, Z90 = 1.2815515655;
const usd = (n) => "$" + Math.round(Math.abs(n) >= 10000 ? Math.round(n / 1000) * 1000 : Math.round(n / 50) * 50).toLocaleString("en-US");
const clip = (x, a, b) => Math.min(b, Math.max(a, x));

// ---------------------------------------------------------------- luck: the same 1,000 tries for every place, so moving a slider gives smooth changes
const COLS = 20, drawn = new Map();
function luck(seed) {
  if (drawn.has(seed)) return drawn.get(seed);
  let a = (seed * 2654435761 + 12345) >>> 0;
  const rnd = () => { a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  const U = Array.from({ length: COLS }, () => { // each column covers 0 to 1 evenly, in its own order
    const c = Float64Array.from({ length: N }, (_, i) => (i + rnd()) / N);
    for (let i = N - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [c[i], c[j]] = [c[j], c[i]]; }
    return c;
  });
  U.normal = [0, 14, 15, 16].map((k) => U[k].map((x) => clip(normal(x), -3, 3))); // sales, and luck in years 1, 2 and 3
  drawn.set(seed, U);
  return U;
}
function normal(p) { // inverse normal, Acklam's formula
  const a = [-39.69683028665376, 220.9460984245205, -275.9285104469687, 138.357751867269, -30.66479806614716, 2.506628277459239], b = [-54.47609879822406, 161.5858368580409, -155.6989798598866, 66.80131188771972, -13.28068155288572],
    c = [-0.007784894002430293, -0.3223964580411365, -2.400758277161838, -2.549732539343734, 4.374664141464968, 2.938163982698783], d = [0.007784695709041462, 0.3224671290700398, 2.445134137142996, 3.754408661907416];
  if (p < 0.02425 || p > 0.97575) { const q = Math.sqrt(-2 * Math.log(Math.min(p, 1 - p))), x = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1); return p < 0.5 ? x : -x; }
  const q = p - 0.5, r = q * q;
  return ((((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q) / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1);
}
// a value between low and high, most often near the middle
function tri(u, r) { const a = r[0], m = r[1], b = r[2]; if (b <= a) return m; const c = (m - a) / (b - a); return u < c ? a + Math.sqrt(u * (b - a) * (m - a)) : b - Math.sqrt((1 - u) * (b - a) * (b - m)); }
const share = (sorted, q) => sorted[Math.min(N - 1, Math.floor(q * N))];
const sort = (v) => Float64Array.from(v).sort();
const times = (r, k) => [r[0] * k, r[1] * k, r[2] * k, r[3]];

// Costs that only partly rise and fall together (half, assumed), so the ends are not all lows or all highs.
function together(lines) {
  const mid = lines.reduce((s, l) => s + l[1], 0), spread = (f) => { let a = 0, b = 0; for (const l of lines) { const v = f(l); a += v; b += v * v; } return Math.sqrt(0.5 * a * a + 0.5 * b); };
  return [mid - spread((l) => l[1] - l[0]), mid, mid + spread((l) => l[2] - l[1])];
}
const NAMES = { equipment: "Equipment", permits_and_professional_fees: "Permits and advice", insurance_first_payment: "First insurance payment", opening_stock: "Opening stock", signage_furniture: "Signs and furniture", franchise_or_licence_fees: "Franchise fees", pre_opening_wages_marketing: "Staff and marketing before opening", other: "Other opening costs" };

// ---------------------------------------------------------------- what this place would cost
function planFor(site, cost, building) {
  const assumed = new Set(), notes = [], cautions = [], ask = [], items = [], mid = cost.size_sqft[1], land = site.kind === "land", M = cost.market, R = cost.risk;
  // The building: the small one, or as big as the zone requires. Whether a hut or an open wash is exempt from that rule isn't known.
  const small = land ? building.building_sqft?.[1] ?? mid : 0, floor = Math.max(small, land ? site.min_building_sqft || 0 : 0), bigger = floor > small * 1.02;
  const gear = !land ? 1 : building.equipment_times === "by size" ? clip(Math.min(floor, cost.size_sqft[2]) / mid, 0.4, 1) : building.equipment_times ?? 1;
  const lines = Object.entries(cost.startup).filter(([k]) => !(land && k === "permits_and_professional_fees")) // on land the building's own design and permit costs count instead
    .map(([k, v]) => [k, land && k === "equipment" ? times(v, gear) : v]);
  for (const [k, v] of lines) { items.push({ name: NAMES[k] || k, low: v[0], mid: v[1], high: v[2], status: v[3] }); if (v[3] === "assumed") assumed.add("opening costs"); }
  let fit, months, rent, price = [0, 0, 0], match = "ok", blocked = false, build = 0;
  if (land) {
    const lot = site.sqft || building.min_lot_sqft[1], need = building.min_lot_sqft, use = Math.min(lot, need[2]); // a big lot: assume only the part this needs is leased
    if (!site.sqft) assumed.add("lot size"); if (lot > need[2]) assumed.add("leasing only part of the lot");
    const parts = [[bigger ? "A new building as big as the zone requires" : "A new small building", times(building.building, floor / small)], ["Site work and utilities", building.site_work_and_utilities], ["Design, permits and city fees", building.design_permits_fees]];
    fit = together(parts.map((p) => p[1])); build = fit[1];
    for (const [name, v] of parts) items.push({ name, low: v[0], mid: v[1], high: v[2], status: v[3] });
    months = building.months_signing_to_open;
    rent = times(building.ground_rent_per_sqft_year, use / 12);
    const tax = (R.owner_tax_and_upkeep_share_of_price * build) / 12; rent = [rent[0] + tax, rent[1] + tax, rent[2] + tax]; // property tax and upkeep fall on the tenant
    ["building cost", "ground rent", "months to open"].forEach((x) => assumed.add(x));
    ask.push("Owner's price unknown, ask", "Is the lot for sale or lease at all?", "Water, sewer and power at the lot line");
    if (bigger) {
      const size = Math.round(floor).toLocaleString("en-US");
      notes.push(`The zone requires a building of at least ${size} sq ft, against ${Math.round(small).toLocaleString("en-US")} for the smallest that would do, so building costs about ${usd(parts[0][1][1])}`);
      assumed.add(cost.needs_pad ? "the city's minimum building size applies (whether a small hut or an open wash is exempt is unknown)" : "the city's minimum building size applies"); ask.push(`Does the zone's minimum building of ${size} sq ft apply?`);
    }
    if (site.doubtful) cautions.push(`This lot may already be taken or built on. ${site.news?.text || site.note || "A project or a building has been reported here."} Check in person first`);
    if (lot < need[0]) { match = "too small"; blocked = true; notes.unshift(`The lot is too small: about ${Math.round(lot).toLocaleString("en-US")} sq ft, and this needs at least ${Math.round(need[0]).toLocaleString("en-US")}`); }
  } else {
    const size = site.sqft || mid, k = clip(Math.min(size, cost.size_sqft[2]) / mid, 0.5, 2), // only the floor this business would use is fitted out
       ready = times(cost.fit_out_ready, k), shell = times(cost.fit_out_shell, k), mo = cost.months_to_open;
    if (!site.sqft) { assumed.add("size (usual for this business)"); ask.push("Exact size"); }
    const suits = !cost.needs_pad && new RegExp(cost.suits, "i").test(site.former_use || ""), c = site.condition || "unknown";
    if (cost.needs_pad) { fit = shell; months = mo; blocked = !suits; match = "needs a lot"; notes.push("This is a shop unit. This business needs its own lot, with room for a line of cars"); }
    else if (c === "vanilla shell") { fit = shell; months = [(mo[0] + mo[1]) / 2, mo[1], mo[2]]; }
    else if (c === "cold shell" || c === "needs full build-out") { fit = times(shell, 1.3); months = [mo[1], (mo[1] + mo[2]) / 2, mo[2]]; assumed.add("extra cost of a bare shell"); }
    else if (suits) { fit = ready; months = [mo[0], (mo[0] + mo[1]) / 2, mo[1]]; if (c !== "second generation") { assumed.add("condition (last use fits)"); ask.push("Condition unknown, ask the broker"); } }
    else if (c === "second generation") { fit = [ready[0], (ready[1] + shell[0]) / 2, Math.max(shell[0], (shell[0] + shell[1]) / 2)]; months = mo; assumed.add("cost of changing the last use"); }
    else { fit = [ready[0], ready[1], shell[1]]; months = mo; assumed.add("repairs (condition unknown)"); ask.push("Condition unknown, ask the broker"); }
    fit = [Math.min(fit[0], fit[1]), fit[1], Math.max(fit[1], fit[2])];
    items.push({ name: "Fitting out the space", low: Math.round(fit[0]), mid: Math.round(fit[1]), high: Math.round(fit[2]), status: "assumed" });
    assumed.add("months to open");
    if (site.sale_price && !site.rent) {
      price = [site.sale_price, site.sale_price, site.sale_price]; items.push({ name: "Buying the property, no loan", low: price[0], mid: price[1], high: price[2], status: "measured" });
      const up = (R.owner_tax_and_upkeep_share_of_price * site.sale_price) / 12; rent = [up * 0.8, up, up * 1.3]; assumed.add("property tax and upkeep");
    } else {
      const base = site.rent ? [site.rent, site.rent, site.rent] : site.core === false ? M.elsewhere : M.core;
      if (!site.rent) { assumed.add("rent (range of rents nearby)"); ask.push("Rent unknown, ask the broker"); }
      const gross = /gross|full service/i.test(site.lease_type || "");
      const extra = site.extra != null ? [site.extra, site.extra, site.extra] : /full service/i.test(site.lease_type || "") ? [0, 0, 0] : gross ? [0, 0.1, 0.3] : site.rent && !/NNN/i.test(site.lease_type || "") ? [0, M.extra[1], M.extra[2]] : M.extra;
      if (site.extra == null) { assumed.add("extra charges on top of rent"); ask.push("Extra charges for tax, insurance and upkeep"); }
      rent = { base: times(base, size), extra: times(extra, size) };
    }
    const [lo, , hi] = cost.size_sqft;
    if (match === "ok" && site.sqft > hi * 1.4) { match = "too big"; notes.push(`The space is far bigger than this business needs (${Math.round(site.sqft).toLocaleString("en-US")} sq ft against ${Math.round(lo).toLocaleString("en-US")} to ${Math.round(hi).toLocaleString("en-US")}), and you pay rent on all of it`); }
    if (match === "ok" && site.sqft && site.sqft < lo * 0.75) { match = "too small"; notes.push(`The space is small for this business (${Math.round(site.sqft).toLocaleString("en-US")} sq ft against ${Math.round(lo).toLocaleString("en-US")} to ${Math.round(hi).toLocaleString("en-US")})`); }
    if (cost.yard_sqft) { ask.push(`An outdoor play area of about ${cost.yard_sqft.toLocaleString("en-US")} sq ft, which most shop units lack`); }
  }
  if (Array.isArray(rent)) rent = { base: rent, extra: [0, 0, 0] };
  ask.push("Lease length and personal guarantee", "What you would owe if you closed early", "Have a lawyer read the lease");
  return { items, lines: together(lines.map((l) => l[1])), fit, months, price, rent, assumed, notes, cautions, ask, match, blocked, gear };
}

// Paid hours follow sales, from the lowest workable staffing to a busy shop's. My hours replace only the hours that need no license.
function staffing(cost, hoursMine) {
  const base = cost.typical_monthly_sales[1], X = [0.6, 1, 1.6], lic = [0, 0, 0], open = [0, 0, 0], hrs = [0, 0, 0];
  for (const r of cost.roles) for (let i = 0; i < 3; i++) (r.license ? (lic[i] += r.hours[i] * r.wage) : ((open[i] += r.hours[i] * r.wage), (hrs[i] += r.hours[i])));
  const left = hrs.map((h, i) => (h > 0 ? Math.max(0, h - hoursMine) * (open[i] / h) : 0) + lic[i]); // dollars a week still to pay
  const top = left[2], at = X.map((x) => x * base), a = (left[1] - left[0]) / (at[1] - at[0]), b = (left[2] - left[1]) / (at[2] - at[1]);
  const pay = (s) => WEEKS * (s <= at[0] ? left[0] : s <= at[1] ? left[0] + a * (s - at[0]) : s < at[2] ? left[1] + b * (s - at[1]) : top);
  return { pay, least: WEEKS * left[0], replaced: Math.min(hoursMine, hrs[1]), A0: at[0], A1: at[1], A2: at[2], L0: WEEKS * left[0], L1: WEEKS * left[1], L2: WEEKS * left[2], SA: WEEKS * a, SB: WEEKS * b };
}

// ---------------------------------------------------------------- the 1,000 tries
export function assess({ type, site, sales, cost, building = null, settings = {}, seed = 1 }) {
  const free = settings.money === null, hours = settings.hours ?? 20, pay = settings.pay ?? 0, R = cost.risk;
  if (site.kind === "land" && !(building ||= cost.building)) return unknown("No building cost is known yet, so this can't be tested");
  if (!sales) return unknown("Not enough facts to test this one");
  const P = planFor(site, cost, building), U = luck(seed), staff = staffing(cost, hours), [sLo, sMid, sHi] = sales.sales, top = sales.most_sales ?? sHi * 1.2;
  const dn = Math.log(sMid / Math.max(1, sLo)) / Z90, up = Math.log(Math.max(sHi, sMid) / sMid) / Z90;
  const ramp = [0, 1, 2].map((i) => clip(cost.months_to_mature[i], ...R.ramp_limits_months)), equip = (cost.startup.equipment?.[1] ?? 0) * P.gear;
  const G = { need: new Float64Array(N), left: new Float64Array(N), rs: new Float64Array(N), start: new Float64Array(N), rent: new Float64Array(N), wage: new Float64Array(N), owed: new Float64Array(N) };
  const bust = new Uint8Array(N), even = new Float64Array(N); // did this try fail; the month after opening in which it first covered its costs
  const lowest = new Float64Array(N), third3 = new Float64Array(N); // the deepest the cash gets, before counting the owner's money; the third year's result
  let failed = 0, outOfMoney = 0, stillLosing = 0;
  const zs = U.normal[0], Y1 = U.normal[1], Y2 = U.normal[2], Y3 = U.normal[3], swing = R.yearly_luck;
  const { A0, A1, A2, L0, L1, L2, SA, SB } = staff;
  for (let i = 0; i < N; i++) {
    const rent = tri(U[12][i], P.rent.base) + tri(U[13][i], P.rent.extra), open = Math.round(tri(U[8][i], P.months)), v = tri(U[5][i], cost.variable_share), other = tri(U[4][i], cost.other_fixed);
    const load = tri(U[1][i], cost.wage_growth) * (1 + tri(U[2][i], cost.payroll_load)) * (0.92 + 0.16 * U[3][i]);
    const start = P.price[1] + tri(U[6][i], P.lines) + tri(U[7][i], P.fit) + rent * (tri(U[11][i], R.deposit_months) + open);
    const mature = Math.min(top, sMid * Math.exp(zs[i] * (zs[i] < 0 ? dn : up))), s0 = tri(U[10][i], R.start_share), grow = tri(U[9][i], ramp);
    const bad = equip * tri(U[17][i], R.surprise_repairs_share_of_equipment), badAt = open + 1 + Math.floor(U[18][i] * Math.max(1, MONTHS - open));
    let cash = -start, low = cash, y3 = 0, s3 = 0, w3 = 0;
    for (let mth = open + 1; mth <= MONTHS;) {
      const y = mth <= 12 ? 0 : mth <= 24 ? 1 : 2, k = mth - open - 1, full = Math.min(top, mature * (1 + swing * (y === 0 ? Y1 : y === 1 ? Y2 : Y3)[i])), building_up = k < grow;
      const last = building_up ? mth : badAt > mth && badAt <= (y + 1) * 12 ? badAt - 1 : badAt === mth ? mth : Math.min(MONTHS, (y + 1) * 12), n = last - mth + 1; // months that are all alike are added in one step
      const sale = building_up ? full * (s0 + ((1 - s0) * k) / grow) : full, wages = (sale <= A0 ? L0 : sale <= A1 ? L0 + SA * (sale - A0) : sale < A2 ? L1 + SB * (sale - A1) : L2) * load, margin = sale * (1 - v) - rent - other - wages - pay, sum = n * margin - (mth === badAt ? bad : 0);
      if (margin >= 0 && !even[i]) even[i] = k + 1;
      cash += sum; if (cash < low) low = cash;
      if (y === 2) { y3 += sum; s3 += n * sale; w3 += n * wages; }
      mth = last + 1;
    }
    if (open >= 24) y3 -= rent * Math.min(12, open - 24); // still waiting to open in the third year
    lowest[i] = low; third3[i] = y3; if (!even[i]) even[i] = Infinity;
    const n3 = Math.max(1, Math.min(12, MONTHS - open));
    G.need[i] = start + R.reserve_months * (rent + other + staff.least * load);
    G.left[i] = y3 / 12 + pay; G.rs[i] = s3 > 0 ? rent / (s3 / n3) : 9.99; G.start[i] = start; G.rent[i] = rent; G.wage[i] = w3 / n3;
    G.owed[i] = rent * tri(U[19][i], R.owed_after_closing_months);
  }
  const money = free ? share(sort(G.need), 0.5) : settings.money ?? 150000;
  for (let i = 0; i < N; i++) { const run = money + lowest[i] < 0, lose = third3[i] < 0; if (run || lose) { failed++; bust[i] = 1; } if (run) outOfMoney++; if (lose) stillLosing++; }
  const Q = Object.fromEntries(Object.entries(G).map(([k, v]) => [k, sort(v)])), q = (k, p) => (k === "open" ? Math.round(tri(p, P.months)) : k === "mature" ? Math.min(top, sMid * Math.exp(normal(p) * (p < 0.5 ? dn : up))) : share(Q[k], p));
  const need = { low: q("need", 0.1), mid: q("need", 0.5), high: q("need", 0.9) }, part = failed / N;
  const mean = (r) => (r[0] + r[1] + r[2]) / 3, mRent = q("rent", 0.5), mOther = mean(cost.other_fixed), mV = mean(cost.variable_share), mLoad = mean(cost.wage_growth) * (1 + mean(cost.payroll_load));
  let a = 0, b = 1e6; // sales that cover every cost and the pay I take
  for (let i = 0; i < 40; i++) { const s = (a + b) / 2; s * (1 - mV) - mRent - mOther - staff.pay(s) * mLoad - pay < 0 ? (a = s) : (b = s); }
  const fit = free ? "fits" : need.mid > money ? "over budget" : need.mid > R.tight_over * money ? "tight" : "fits";
  // Luck on sales sorts the tries: the best third, the middle third and the worst third, each as failures in 100.
  const order = Array.from({ length: N }, (_, i) => i).sort((x, y) => zs[y] - zs[x]), third = (a, b) => { let n = 0; for (let i = a; i < b; i++) n += bust[order[i]]; return Math.round((100 * n) / (b - a)); };
  const luckily = { good: third(0, 333), normal: third(333, 667), bad: third(667, N) }, evens = sort(even), month = (p) => { const v = share(evens, p); return Number.isFinite(v) ? v : null; };
  const level = P.blocked || part > R.high_over ? "high" : part >= R.low_under ? "medium" : "low";

  // reasons, by dollars at stake over the three years
  const openFor = Math.max(1, MONTHS - q("open", 0.5)), sNow = q("mature", 0.5), sBad = q("mature", 0.1), wage = q("wage", 0.5), start = q("start", 0.5), wait = q("open", 0.5) * mRent, rivals = (sales.compete5?.length || 0) + (sales.compete10?.length || 0) + (sales.more10 || 0);
  const near = rivals > 2 ? `, with ${rivals} similar businesses within 10 minutes ${cost.by_car ? "by car" : "on foot"}` : "";
  const why = [
    [start * 0.25 + 2 * Math.max(0, need.mid - money), free ? `Opening costs about ${usd(start)} before it pays its way` : start > money ? `Opening costs about ${usd(start)}, more than the ${usd(money)} you have` : `Opening takes about ${usd(start)} of your ${usd(money)} before it pays its way`],
    [openFor * (0.25 * mRent + Math.max(0, mRent - 0.1 * sNow)), `Rent is about ${usd(mRent)} a month, ${Math.round((100 * mRent) / sNow)}% of likely sales`],
    [openFor * (0.25 * wage + Math.max(0, wage - 0.35 * sNow)), `Wages are about ${usd(wage)} a month${staff.replaced >= 1 ? `, even with you covering ${Math.round(staff.replaced)} hours a week` : ""}`],
    [openFor * (1 - mV) * (sNow - sBad + 1.5 * Math.max(0, b - sNow)), Math.abs(sNow / b - 1) < 0.06 ? `Likely sales of about ${usd(sNow)} a month only just match what is needed to break even${near}` : sNow < b ? `Likely sales of ${usd(sNow)} a month are under the ${usd(b)} needed to break even${near}` : `Sales could come in low: 1 chance in 10 of under ${usd(sBad)} a month, and it needs ${usd(b)}${near}`],
    [wait, `About ${Math.round(q("open", 0.5))} months of rent, ${usd(wait)}, before opening day`],
    [0.3 * ramp[1] * sNow * (1 - mV) * (1 - R.start_share[1]), `Sales take about ${Math.round(ramp[1])} months to build up, and the bills start at once`],
    [openFor * 0.25 * mOther, `Other fixed bills are about ${usd(mOther)} a month, busy or not`],
    [openFor * pay, `You take out ${usd(pay)} a month`],
  ].sort((x, y) => y[0] - x[0]).map((x) => x[1]);
  const assumed = P.assumed; assumed.add("how sales build up"); assumed.add("customers and spending habits");
  if (cost.roles.some((r) => r.hours[3] === "assumed")) assumed.add("paid hours"); if (cost.other_fixed[3] === "assumed") assumed.add("monthly bills"); if (cost.ticket[3] === "assumed") assumed.add("average sale");
  assumed.add("what you owe after closing early");
  return {
    tries: N, failed, level, fit, needed: need, short: Math.max(0, need.mid - money), monthly_left: { low: q("left", 0.1), mid: q("left", 0.5), high: q("left", 0.9) }, rent_share: { low: q("rs", 0.1), high: q("rs", 0.9) }, break_even_sales: b,
    reasons: [...P.notes, ...why].slice(0, 3), assumed: [...assumed], startup_items: [...P.items, { name: "Deposit and rent before opening", low: Math.round(q("rent", 0.1) * (R.deposit_months[0] + q("open", 0.1))), mid: Math.round(mRent * (R.deposit_months[1] + q("open", 0.5))), high: Math.round(q("rent", 0.9) * (R.deposit_months[2] + q("open", 0.9))), status: "assumed" }],
    luck: luckily, break_even_month: month(0.5), break_even_range: [month(0.1), month(0.9)], never_breaks_even: evens.filter((v) => !Number.isFinite(v)).length / N, startup: { low: q("start", 0.1), mid: start, high: q("start", 0.9) },
    match: P.match, blocked: P.blocked, ran_out: outOfMoney, losing_in_year_3: stillLosing, owed_if_closed: { low: q("owed", 0.1), high: q("owed", 0.9) }, hours_replaced: staff.replaced, monthly_rent: { low: q("rent", 0.1), mid: mRent, high: q("rent", 0.9) }, ask: P.ask, cautions: P.cautions, status: "not tested",
  };
}
const unknown = (why) => ({ tries: N, failed: null, level: "unknown", fit: "unknown", needed: { low: 0, mid: 0, high: 0 }, short: 0, monthly_left: { low: 0, mid: 0, high: 0 }, rent_share: { low: 0, high: 0 }, break_even_sales: 0, reasons: [why], assumed: [], startup_items: [], match: "unknown", blocked: false, ask: [], cautions: [], status: "not tested" });

// All types at one place, safest first. allTypes: {key: {cost, sales}} or the `types` of site_scores.json with `sales` given as the fourth argument.
// Order: allowed and affordable by share of failures, then money left; then over budget, by how much is missing; then not suited; then not allowed.
export function rank(site, allTypes, settings, salesByType = null, seed = 1) {
  const out = Object.entries(allTypes).map(([type, t]) => { const cost = t.cost || t; return { type, allowed: site.allowed?.[type]?.s || "unknown", ...assess({ type, site, sales: salesByType?.[type] ?? t.sales, cost, building: site.kind === "land" ? cost.building : null, settings, seed }) }; });
  const step = (r) => (r.allowed === "no" ? 4 : r.failed == null ? 3 : r.blocked ? 2 : r.fit === "over budget" ? 1 : 0);
  return out.sort((x, y) => step(x) - step(y) || (step(x) === 0 ? x.failed - y.failed || y.monthly_left.low - x.monthly_left.low : x.short - y.short || x.failed - y.failed));
}

// Which assumptions move this place's score most: each one 25% lower and 25% higher, everything else the same.
const scaled = (r, f) => (Array.isArray(r) ? r.map((v) => (typeof v === "number" ? v * f : v)) : r);
export function why({ type, site, sales, cost, building = null, settings = {}, seed = 1, by = 0.25 }) {
  const land = site.kind === "land", b = building || cost.building, now = assess({ type, site, sales, cost, building, settings, seed });
  if (now.failed == null) return { now: null, moves: [] };
  const each = (o, f) => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, scaled(v, f)])), worst = (...v) => (v.some((x) => x?.[3] === "assumed") ? "assumed" : "estimated");
  const tests = [
    ["Customers and what they spend", (f) => ({ sales: { ...sales, sales: scaled(sales.sales, f), most_sales: sales.most_sales && sales.most_sales * f } }), "assumed"],
    ["Paid staff hours", (f) => ({ cost: { ...cost, roles: cost.roles.map((r) => ({ ...r, hours: scaled(r.hours, f) })) } }), worst(...cost.roles.map((r) => r.hours))],
    ["Monthly bills besides rent and wages", (f) => ({ cost: { ...cost, other_fixed: scaled(cost.other_fixed, f) } }), cost.other_fixed[3]],
    ["Cost of goods and supplies", (f) => ({ cost: { ...cost, variable_share: scaled(cost.variable_share, f) } }), cost.variable_share[3]],
    ["Equipment, stock and permits to open", (f) => ({ cost: { ...cost, startup: each(cost.startup, f) } }), worst(...Object.values(cost.startup))],
    ["Months for sales to build up", (f) => ({ cost: { ...cost, months_to_mature: scaled(cost.months_to_mature, f) } }), cost.months_to_mature[3] || "assumed"],
  ];
  if (land) tests.push(["Cost of the new building and site work", (f) => ({ building: { ...b, building: scaled(b.building, f), site_work_and_utilities: scaled(b.site_work_and_utilities, f), design_permits_fees: scaled(b.design_permits_fees, f) } }), "assumed"],
    ["Rent for the land", (f) => ({ building: { ...b, ground_rent_per_sqft_year: scaled(b.ground_rent_per_sqft_year, f) } }), "assumed"]);
  else {
    tests.push(["Fitting out the space", (f) => ({ cost: { ...cost, fit_out_ready: scaled(cost.fit_out_ready, f), fit_out_shell: scaled(cost.fit_out_shell, f) } }), "assumed"], ["Months until you can open", (f) => ({ cost: { ...cost, months_to_open: scaled(cost.months_to_open, f) } }), "assumed"]);
    if (!site.rent && !site.sale_price) tests.push(["Rent (not stated, nearby range used)", (f) => ({ cost: { ...cost, market: { ...cost.market, core: scaled(cost.market.core, f), elsewhere: scaled(cost.market.elsewhere, f) } } }), "assumed"]);
    if (site.extra == null) tests.push(["Extra charges on top of rent", (f) => ({ cost: { ...cost, market: { ...cost.market, extra: scaled(cost.market.extra, f) } } }), "assumed"]);
  }
  const moves = tests.map(([name, change, status]) => {
    const [lo, hi] = [1 - by, 1 + by].map((f) => assess({ type, site, sales, cost, building, settings, seed, ...change(f) }));
    return { name, status, lower: Math.round(lo.failed / 10), higher: Math.round(hi.failed / 10), money: Math.abs(hi.monthly_left.mid - lo.monthly_left.mid) };
  }).sort((x, y) => Math.abs(y.higher - y.lower) - Math.abs(x.higher - x.lower) || y.money - x.money);
  return { now: Math.round(now.failed / 10), moves: moves.slice(0, 5) };
}
