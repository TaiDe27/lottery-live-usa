/* Lottery Live USA — number stats on the wheel pages, from the stored draws (newest first).
 * Free: hot / cold / last-seen marks on the grid, the pool's balance, and the most / least / longest-since cards.
 * Gold: history window, the other stats cards, Bias Tracker, Smart Picks and the backtest.
 * Platinum: stats export (CSV).
 * Historical figures only, stated as facts. Locks here are page-side (the draw data is public anyway);
 * wheels themselves are checked by the API. */
(function (root) {
  "use strict";
  const MIN_DRAWS = 30; // below this, the figures are labelled a rough guide
  const SHARE = 0.25; // at most a quarter of the grid is marked hot (or cold); ties are never split
  const RECENT = 10; // Bias Tracker: the latest draws compared with the whole window
  const TIER_RANK = { free: 0, gold: 1, platinum: 2 };

  // MARK: - Pure calculations (tested in tests/number_stats.test.mjs)

  // [{n, count, ago}] for lo..hi; ago = draws since last drawn (0 = latest draw), null if not in these draws.
  function freq(draws, lo, hi) {
    const count = {}, ago = {};
    draws.forEach((d, i) => d.forEach((n) => { count[n] = (count[n] || 0) + 1; if (!(n in ago)) ago[n] = i; }));
    const rows = [];
    for (let n = lo; n <= hi; n++) rows.push({ n, count: count[n] || 0, ago: n in ago ? ago[n] : null });
    return rows;
  }
  const byHot = (a, b) => b.count - a.count || a.n - b.n;
  const byCold = (a, b) => a.count - b.count || a.n - b.n;
  const agoKey = (r) => (r.ago === null ? 1e9 : r.ago);
  const byAgo = (a, b) => agoKey(b) - agoKey(a) || a.n - b.n;

  // Count at or above which a number is "hot", at or below which it's "cold": the most extreme counts,
  // as many as fit in a quarter of the grid without splitting a tie (at least the single most extreme count).
  function thresholds(rows) {
    const cap = rows.length * SHARE;
    const pick = (order) => {
      const vals = [...new Set(rows.map((r) => r.count))].sort(order);
      let t = vals[0], seen = 0;
      for (const v of vals) {
        seen += rows.filter((r) => r.count === v).length;
        if (seen > cap) break;
        t = v;
      }
      return t;
    };
    return { hot: Math.max(1, pick((a, b) => b - a)), cold: pick((a, b) => a - b) };
  }

  const lowMax = (lo, hi) => lo + Math.floor((hi - lo + 1) / 2) - 1;
  function balance(nums, lo, hi) {
    const lm = lowMax(lo, hi);
    const odd = nums.filter((n) => n % 2).length;
    const low = nums.filter((n) => n <= lm).length;
    return { odd, even: nums.length - odd, low, high: nums.length - low, lowMax: lm };
  }
  function pastShares(draws, lo, hi) {
    const all = draws.flat();
    const b = balance(all, lo, hi);
    return { odd: all.length ? b.odd / all.length : 0, low: all.length ? b.low / all.length : 0 };
  }
  function bands(lo, hi) {
    const out = [];
    for (let f = lo; f <= hi; f = Math.floor(f / 10) * 10 + 10) out.push({ from: f, to: Math.min(hi, Math.floor(f / 10) * 10 + 9) });
    return out;
  }
  const bandShares = (nums, bs) => bs.map((b) => (nums.length ? nums.filter((n) => n >= b.from && n <= b.to).length / nums.length : 0));

  function sumRanges(draws, lo, hi, k) {
    if (!draws.length) return { ranges: [], min: 0, max: 0, avg: 0 };
    const sums = draws.map((d) => d.reduce((a, b) => a + b, 0));
    const span = k * (hi - lo);
    const width = Math.max(1, span <= 40 ? 3 : Math.round(span / 12 / 5) * 5 || 5);
    const counts = {};
    sums.forEach((s) => { const f = Math.floor(s / width) * width; counts[f] = (counts[f] || 0) + 1; });
    const ranges = Object.entries(counts).map(([f, c]) => ({ from: Number(f), to: Number(f) + width - 1, count: c }))
      .sort((a, b) => b.count - a.count || a.from - b.from);
    return { ranges, min: Math.min(...sums), max: Math.max(...sums), avg: sums.reduce((a, b) => a + b, 0) / sums.length };
  }

  function pairs(draws, top) {
    const c = {};
    draws.forEach((d) => {
      const s = [...new Set(d)].sort((x, y) => x - y);
      for (let i = 0; i < s.length; i++) for (let j = i + 1; j < s.length; j++) { const key = s[i] * 100 + s[j]; c[key] = (c[key] || 0) + 1; }
    });
    return Object.entries(c).filter(([, n]) => n >= 2).sort((x, y) => y[1] - x[1] || x[0] - y[0]).slice(0, top)
      .map(([key, count]) => ({ a: Math.floor(key / 100), b: key % 100, count }));
  }

  // How many draws had each split: [{a, b, count}] where a = numbers passing `test`, b = the rest; most common first.
  function splits(draws, test) {
    const c = {};
    draws.forEach((d) => { const a = d.filter(test).length; c[a] = (c[a] || 0) + 1; });
    return Object.entries(c).map(([a, count]) => ({ a: Number(a), b: (draws[0] || []).length - Number(a), count }))
      .sort((x, y) => y.count - x.count || x.a - y.a);
  }
  // Drawn numbers ending in each digit 0-9.
  function lastDigits(draws) {
    const all = draws.flat();
    return Array.from({ length: 10 }, (_, d) => {
      const count = all.filter((n) => n % 10 === d).length;
      return { d, count, share: all.length ? count / all.length : 0 };
    });
  }
  // Draws with at least one pair of consecutive numbers, and the consecutive pairs seen most.
  function adjacent(draws, top) {
    const c = {};
    let withRun = 0;
    draws.forEach((d) => {
      const s = new Set(d);
      let any = false;
      [...s].forEach((n) => { if (s.has(n + 1)) { any = true; c[n] = (c[n] || 0) + 1; } });
      if (any) withRun++;
    });
    const list = Object.entries(c).sort((x, y) => y[1] - x[1] || x[0] - y[0]).slice(0, top).map(([n, count]) => ({ a: Number(n), b: Number(n) + 1, count }));
    return { withRun, pairs: list };
  }
  // Numbers drawn in the same draw as any of `nums` most often (excluding nums themselves).
  function companions(draws, nums, top) {
    const want = new Set(nums), c = {};
    draws.forEach((d) => {
      const hits = d.filter((n) => want.has(n)).length;
      if (!hits) return;
      d.forEach((n) => { if (!want.has(n)) c[n] = (c[n] || 0) + hits; });
    });
    return Object.entries(c).sort((x, y) => y[1] - x[1] || x[0] - y[0]).slice(0, top).map(([n, count]) => ({ n: Number(n), count }));
  }
  // Skips: for each number in the latest `recent` draws, how many draws had passed since it was drawn before
  // ("none" if not earlier in the window). Returns a count per skip value.
  function skips(draws, recent) {
    const out = {};
    for (let i = 0; i < Math.min(recent, draws.length); i++) {
      draws[i].forEach((n) => {
        let j = i + 1;
        while (j < draws.length && !draws[j].includes(n)) j++;
        const key = j < draws.length ? String(j - i - 1) : "none";
        out[key] = (out[key] || 0) + 1;
      });
    }
    return out;
  }
  const positions = (draws, digits) => Array.from({ length: digits }, (_, p) => freq(draws.map((d) => [d[p]]), 0, 9));

  // Backtest a pool: how many draws had m of the drawn numbers among the pool.
  function poolTest(draws, pool) {
    const want = new Set(pool), out = {};
    draws.forEach((d) => { const m = d.filter((n) => want.has(n)).length; out[m] = (out[m] || 0) + 1; });
    return out;
  }
  // Backtest wheel lines [{m, s}] on draws (main, special); prizes {"4+1": 50000, "3": 7, "5+1": "Jackpot", "x": null}.
  // A line wins its special tier only when it carries a special ball that was drawn.
  function lineTest(lines, main, special, prizes, hasSpecial) {
    const tiers = {};
    let total = 0, jackpots = 0, unknown = 0;
    main.forEach((d, i) => {
      const dm = new Set(d), ds = new Set(special[i] || []);
      lines.forEach((l) => {
        const t = l.m.filter((n) => dm.has(n)).length;
        const sm = l.s && l.s.some((n) => ds.has(n)) ? 1 : 0;
        let key = null;
        if (hasSpecial) {
          if (`${t}+${sm}` in prizes) key = `${t}+${sm}`;
          else if (!sm && String(t) in prizes) key = String(t);
        } else if (String(t) in prizes) key = String(t);
        if (!key) return;
        const p = prizes[key];
        tiers[key] = (tiers[key] || 0) + 1;
        if (p === "Jackpot") jackpots++;
        else if (typeof p === "number") total += p;
        else unknown++;
      });
    });
    return { tiers, total, jackpots, unknown };
  }

  // Smart Picks: fill a pool of `size`, taking quota.pairs / hot / seen / cold numbers from those stats in that order,
  // then the rest to even out odd/even and low/high against past draws. Every number gets its reasons, with the figures.
  function smartPick(o) {
    const { rows, pairsList, size, quota, past, lo, hi } = o;
    const rng = o.rng || Math.random;
    const n = o.draws || 0;
    const t = thresholds(rows);
    const by = {};
    rows.forEach((r) => (by[r.n] = r));
    const seenCut = [...rows].sort(byAgo)[Math.max(0, Math.ceil(rows.length * SHARE) - 1)];
    const isSeen = (r) => seenCut && agoKey(r) >= agoKey(seenCut);
    const timesText = (c) => `Drawn ${c} time${c === 1 ? "" : "s"}`;
    const seenText = (r) => (r.ago === null ? `Not drawn in the last ${n} draws` : r.ago === 0 ? "Drawn in the latest draw" : `Last drawn ${r.ago} draw${r.ago === 1 ? "" : "s"} ago`);
    const partner = {};
    pairsList.forEach((p) => { if (!partner[p.a]) partner[p.a] = p; if (!partner[p.b]) partner[p.b] = p; });
    const pairText = (x) => { const p = partner[x]; return `Drawn with ${p.a === x ? p.b : p.a} in ${p.count} draws`; };
    const chosen = [], why = {};
    const take = (list, k, reason) => { for (const x of list) { if (k <= 0 || chosen.length >= size) break; if (!chosen.includes(x)) { chosen.push(x); why[x] = [reason(x)]; k--; } } };
    const ranked = (key) => rows.map((r) => ({ n: r.n, k: key(r), x: rng() })).sort((a, b) => a.k - b.k || a.x - b.x).map((e) => e.n);
    take(pairsList.flatMap((p) => [p.a, p.b]), quota.pairs || 0, pairText);
    take(ranked((r) => -r.count), quota.hot || 0, (x) => `${timesText(by[x].count)} (among the most drawn)`);
    take(ranked((r) => -agoKey(r)), quota.seen || 0, (x) => seenText(by[x]));
    take(ranked((r) => r.count), quota.cold || 0, (x) => `${timesText(by[x].count)} (among the least drawn)`);
    const lm = lowMax(lo, hi);
    while (chosen.length < size) {
      const left = rows.map((r) => r.n).filter((x) => !chosen.includes(x));
      if (!left.length) break;
      const len = chosen.length + 1;
      const odd0 = chosen.filter((y) => y % 2).length, low0 = chosen.filter((y) => y <= lm).length;
      const scored = left.map((x) => ({ x, s: Math.abs((odd0 + (x % 2)) / len - past.odd) + Math.abs((low0 + (x <= lm ? 1 : 0)) / len - past.low) + rng() * 0.05 }));
      const x = scored.reduce((best, e) => (e.s < best.s ? e : best)).x;
      chosen.push(x);
      why[x] = [`Evens out odd/even and low/high (${x % 2 ? "odd" : "even"}, ${x <= lm ? "low" : "high"})`];
    }
    // Other stats each number also fits, so every pick shows all its reasons.
    chosen.forEach((x) => {
      const r = by[x], w = why[x], has = (s) => w.some((y) => y.includes(s));
      if (r.count >= t.hot && !has("most drawn")) w.push(`${timesText(r.count)} (among the most drawn)`);
      if (r.count <= t.cold && !has("least drawn") && !has("most drawn") && !has("Not drawn")) w.push(`${timesText(r.count)} (among the least drawn)`);
      if (isSeen(r) && !has("draw ago") && !has("draws ago") && !has("Not drawn") && !(r.count === 0 && has("Drawn 0"))) w.push(seenText(r));
      if (partner[x] && !has("Drawn with")) w.push(pairText(x));
      if (w.length === 1 && w[0].startsWith("Evens")) w.push(timesText(r.count) + (n ? ` in the last ${n} draws` : ""));
    });
    return chosen.sort((a, b) => a - b).map((x) => ({ n: x, reasons: why[x] }));
  }

  // MARK: - Pick 2-5 (positional digits)

  const digitalRoot = (sum) => (sum === 0 ? 0 : 1 + ((sum - 1) % 9)); // same as the API's root-sum filter
  // Distinct orders of a set of digits: what a box bet on it covers (1 = all the same digit).
  const boxWays = (d) => {
    const f = (x) => (x <= 1 ? 1 : x * f(x - 1));
    const c = {};
    d.forEach((x) => (c[x] = (c[x] || 0) + 1));
    return Object.values(c).reduce((w, n) => w / f(n), f(d.length));
  };
  // Draws by how many positions' drawn digit was among the digits chosen for that position (sel[i] = digits).
  function digitPoolTest(draws, sel) {
    const out = {};
    draws.forEach((d) => { const m = d.filter((x, i) => (sel[i] || []).includes(x)).length; out[m] = (out[m] || 0) + 1; });
    return out;
  }
  // Wheel lines on past draws. Straight play wins on the exact order; box play on any order, paid by the
  // drawn result's box ways ("box6way"). prizes: {straight: 500, box6way: 80, ...}.
  function digitLineTest(lines, draws, prizes, box) {
    let straight = 0, boxed = 0, total = 0, unknown = 0;
    const key = (d) => [...d].sort().join("");
    draws.forEach((d) => {
      const exact = d.join(","), sorted = key(d);
      lines.forEach((l) => {
        if (!box) {
          if (l.m.join(",") === exact) { straight++; if (typeof prizes.straight === "number") total += prizes.straight; else unknown++; }
        } else if (key(l.m) === sorted) {
          const w = boxWays(d);
          const p = prizes[`box${w}way`];
          if (w === 1) { straight++; if (typeof prizes.straight === "number") total += prizes.straight; else unknown++; }
          else { boxed++; if (typeof p === "number") total += p; else unknown++; }
        }
      });
    });
    return { straight, boxed, total, unknown };
  }
  // Smart Picks for digit games: per position, quota.hot / seen / cold digits from those stats, the rest from the
  // middle of the list; every digit gets its reasons, with the figures.
  function digitSmartPick(o) {
    const rng = o.rng || Math.random;
    const n = o.draws || 0;
    return o.prow.map((rows) => {
      const t = thresholds(rows);
      const chosen = [], why = {};
      const times = (r) => `Drawn ${r.count} time${r.count === 1 ? "" : "s"} in this position`;
      const seen = (r) => (r.ago === null ? `Not drawn in this position in the last ${n} draws` : r.ago === 0 ? "In this position in the latest draw" : `Last in this position ${r.ago} draw${r.ago === 1 ? "" : "s"} ago`);
      const take = (key, label, k) => {
        rows.map((r) => ({ r, k: key(r), x: rng() })).sort((a, b) => a.k - b.k || a.x - b.x).forEach((e) => {
          if (k > 0 && chosen.length < o.per && !chosen.includes(e.r.n)) { chosen.push(e.r.n); why[e.r.n] = [label(e.r)]; k--; }
        });
      };
      take((r) => -r.count, (r) => `${times(r)} (among the most drawn)`, o.quota.hot || 0);
      take((r) => -agoKey(r), seen, o.quota.seen || 0);
      take((r) => r.count, (r) => `${times(r)} (among the least drawn)`, o.quota.cold || 0);
      // The rest: digits drawn about as often as average here.
      const avg = rows.reduce((a, r) => a + r.count, 0) / rows.length;
      take((r) => Math.abs(r.count - avg), (r) => `${times(r)} (about average)`, o.per);
      rows.forEach((r) => {
        const w = why[r.n];
        if (!w) return;
        if (r.count >= t.hot && !w.some((y) => y.includes("most drawn"))) w.push(`${times(r)} (among the most drawn)`);
        if (!w.some((y) => y.includes("ago") || y.includes("Not drawn") || y.includes("latest"))) w.push(seen(r));
        if (!w.some((y) => y.includes(" time"))) w.push(times(r));
      });
      return chosen.sort((a, b) => a - b).map((x) => ({ n: x, reasons: why[x] }));
    });
  }

  // MARK: - Text

  const pct = (x) => Math.round(x * 100) + "%";
  const plural = (n, w) => `${n.toLocaleString("en-US")} ${w}${n === 1 ? "" : "s"}`;
  const money = (x) => "$" + Math.round(x).toLocaleString("en-US");
  const basis = (stats, source) => {
    const n = stats.main.length;
    return `Based on the last ${plural(n, `${source ? source + " " : ""}draw`)}, through ${stats.through}.` +
      (n < MIN_DRAWS ? ` Only ${plural(n, "draw")} so far, so treat these figures as a rough guide.` : "");
  };
  // One view: red dot = among the most drawn, blue dot = among the least drawn, number = draws since last drawn.
  const legend = (n, what, need) => `<b class="legend-how">Click a ${what} to select it. Click it again to deselect it.</b> <b class="pool-short" data-pool-need>${need || ""}</b><br><span class="dot dot-hot"></span> Red dot: among the most drawn (hot numbers). <span class="dot dot-cold"></span> Blue dot: among the least drawn (cold numbers). Number under each ${what}: draws since it last came up (0 = the latest draw, – = not in the last ${plural(n, "draw")}).`;
  const agoText = (r, n) => (r.ago === null ? `not in ${n}` : r.ago === 0 ? "latest" : `${r.ago} ago`);

  // MARK: - UI helpers

  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const $q = (box, sel) => box.querySelector(sel);
  const tierName = (t) => (t === "platinum" ? "Platinum" : "Gold");
  const pricingUrl = () => (root.LLU && root.LLU.pricing) || "/pricing/";
    const ball = (n, attrs, on) => `<button type="button" class="pool-n mini${on ? " on" : ""}" ${attrs}>${n}</button>`;
  const allowed = (tier, need) => TIER_RANK[tier] >= TIER_RANK[need || "free"];
  // What each members' feature does: shown in place of the feature, with a button; the plan is named only
  // after that button is tapped (no plan badges on the pickers).
  const SMART_TEXT = "Smart Picks picks your numbers for you from the stats on this page: a mix of most drawn, longest since drawn, often drawn together and least drawn numbers, with odd/even and low/high kept close to past draws. Each number shows why it was picked, with the figures.";
  const SMART_DIGITS_TEXT = "Smart Picks picks your digits for you, position by position, from the stats on this page: a mix of most drawn, longest since drawn and other digits. Each digit shows why it was picked, with the figures.";
  // The mix Smart Picks takes from each stat (the rest is random, kept near past draws' odd/even and low/high).
  const smartQuota = (size) => ({ hot: Math.round(size * 0.3), seen: Math.round(size * 0.2), pairs: Math.round(size * 0.2), cold: Math.round(size * 0.1) });
  const ABOUT = {
    "Sum of the numbers drawn": ["Adds up the numbers in each past draw, then shows the lowest and highest totals and the most common ranges.", "Show sums"],
    "Sum of the digits drawn": ["Adds up the digits in each past draw, then shows the lowest and highest totals and the most common ranges.", "Show sums"],
    "Numbers drawn together": ["Lists pairs of numbers that came up in the same draw more than once. Tap a pair to add both numbers to your picks.", "Show pairs"],
    "Odd / even splits": ["Shows how many odd and even numbers each past draw had, and which splits came up most often.", "Show splits"],
    "Low / high splits": ["Shows how many low and high numbers each past draw had, and which splits came up most often.", "Show splits"],
    "Last digits": ["Shows how often the numbers drawn ended in 0, 1, 2 and so on up to 9.", "Show last digits"],
    "Consecutive numbers": ["Shows how often a draw had two numbers in a row, such as 12 and 13, and which ones came up most.", "Show consecutive numbers"],
    "Drawn with your numbers": ["Pick some numbers, and this shows which other numbers came up in the same draws most often. Tap one to add it.", "Show companions"],
    "Special ball": ["The most drawn and the longest-since-drawn special balls. Tap one to add it to your special-ball picks.", "Show special-ball stats"],
    "Smart Picks": [SMART_TEXT, "Try Smart Picks"],
    "Smart Picks digits": [SMART_DIGITS_TEXT, "Try Smart Picks"],
    "Bias Tracker": ["Puts the latest 10 draws side by side with all the draws we have, in eight short charts: odd/even, low/high, sums, number groups, hot and cold, skips, last digits and how often each number appears.", "Open Bias Tracker"],
    "Bias Tracker digits": ["Puts the latest 10 draws side by side with all the draws we have, in eight short charts: odd/even, high digits, sums, repeated digits, hot and cold, skips, root sums and how often each digit appears.", "Open Bias Tracker"],
    "Test Drive": ["Checks your numbers against past draws: how many of the numbers drawn were among yours each time. After you generate a wheel, it also tests every line and adds up what it would have cost and won.", "Test my numbers"],
    "Test Drive digits": ["Checks your digits against past draws, position by position. After you generate a wheel, it also tests every line, straight or box, and adds up what it would have cost and won.", "Test my digits"],
    "Line test": ["See what these lines would have cost and won over the past draws, prize by prize.", "Test these lines"],
    "History": ["", ""],
  };
  const planMsg = (need, what) => `${what} is included with ${tierName(need)} membership. <a href="${pricingUrl()}">See plans →</a>`;
  const locked = (title, need, key) => {
    const [text, btn] = ABOUT[key || title] || ABOUT[title.split(":")[0]] || ["", "Show"];
    return `<div class="stat-card teaser"><h4>${title}</h4>${text ? `<p>${text}</p>` : ""}<button type="button" class="btn btn-light" data-unlock="${need}" data-what="${esc(title)}">${btn}</button><p class="unlock-msg" hidden></p></div>`;
  };
  // chart: key of the full chart behind this card ("Go full chart" button), when it has one.
  const card = (title, body, need, tier, chart) => (allowed(tier, need)
    ? `<div class="stat-card"><h4>${title}</h4>${body}${chart ? `<button type="button" class="link-btn full-btn" data-chart="${chart}">Go full chart →</button>` : ""}</div>` : locked(title, need));
  // Tapping a teaser's button names the plan it needs.
  if (typeof document !== "undefined") document.addEventListener("click", (e) => {
    const b = e.target.closest && e.target.closest("[data-unlock]");
    if (!b) return;
    const msg = b.parentElement.querySelector(".unlock-msg");
    if (msg) { msg.innerHTML = planMsg(b.dataset.unlock, b.dataset.what); msg.hidden = false; }
  });
  const list = (rows, attr, label) => `<div class="stat-balls">${rows.map((r) => `<span class="stat-ball">${ball(r.n, `${attr}="${r.n}"`)}<small>${label(r)}</small></span>`).join("")}</div>`;
  const pairList = (ps, empty) => (ps.length
    ? `<div class="stat-pairs">${ps.map((p) => `<span class="stat-ball">${ball(p.a, `data-add="${p.a}"`)}${ball(p.b, `data-add="${p.b}"`)}<small>${plural(p.count, "time")}</small></span>`).join("")}</div>`
    : `<p class="fine">${empty}</p>`);
  const bars = (items) => `<div class="hbars">${items.map((x) => `<div class="hbar"><span class="hbar-k">${x.label}</span><span class="hbar-t"><i style="width:${pct(Math.min(1, x.share))}"></i>${x.cmp !== undefined ? `<b style="left:${pct(Math.min(1, x.cmp))}"></b>` : ""}</span><span class="hbar-v">${x.text}</span></div>`).join("")}</div>`;
  const csvButton = (tier) => (allowed(tier, "platinum")
    ? `<button type="button" class="btn btn-light" data-csv>Download stats (CSV)</button>`
    : `<button type="button" class="btn btn-light" data-unlock="platinum" data-what="Downloading stats">Download stats (CSV)</button><p class="unlock-msg" hidden></p>`);

  function paint(grid, rows, mode) {
    const by = {};
    rows.forEach((r) => (by[r.n] = r));
    const t = thresholds(rows);
    grid.querySelectorAll(".pool-n").forEach((b) => {
      b.classList.remove("heat-hot", "heat-cold", "heat");
      const old = b.querySelector(".heat-sub");
      if (old) old.remove();
      const r = by[Number(b.dataset.n)];
      if (mode === "off" || !r) return;
      b.classList.add("heat");
      if (r.count >= t.hot) b.classList.add("heat-hot");
      else if (r.count <= t.cold) b.classList.add("heat-cold");
      const sub = document.createElement("small");
      sub.className = "heat-sub";
      sub.textContent = r.ago === null ? "–" : r.ago;
      b.append(sub);
    });
  }


  // History window: Gold picks the last 20 / 50 / 100 draws (only sizes below what's stored); everyone else sees every draw.
  function windowSelect(sel, total, tier, current) {
    const opts = [20, 50, 100].filter((n) => n < total);
    sel.innerHTML = opts.map((n) => `<option value="${n}">Last ${n} draws</option>`).join("") + `<option value="0">All ${plural(total, "draw")}</option>`;
    sel.value = allowed(tier, "gold") && opts.includes(current) ? String(current) : "0";
    sel.disabled = false;
  }
  // A window other than "all draws" is a Gold feature: others see the plan note and stay on all draws.
  function windowChange(el, isGold, apply) {
    const w = Number(el.windowSel.value) || 0;
    const msg = document.querySelector("[data-window-msg]");
    if (w && !isGold) {
      el.windowSel.value = "0";
      if (msg) { msg.innerHTML = planMsg("gold", "Choosing a history window"); msg.hidden = false; }
      return;
    }
    if (msg) msg.hidden = true;
    apply(w);
  }
  const cut = (stats, n) => (n ? { main: stats.main.slice(0, n), special: (stats.special || []).slice(0, n), dates: (stats.dates || []).slice(0, n), through: stats.through } : stats);

  function csvDownload(name, rows) {
    const a = document.createElement("a");
    a.download = name;
    a.href = "data:text/csv;charset=utf-8," + encodeURIComponent(rows.map((r) => r.join(",")).join("\n"));
    document.body.append(a);
    a.click();
    a.remove();
  }


  // MARK: - Full charts (pop-up), drawn as SVG: columns, grouped columns, horizontal bars, lines.
  // One series in the site blue (two-series charts add a grey "all draws" series and a legend); every mark has a
  // hover value and the chart has a table view.

  const C_MAIN = "#1f6fe8", C_SOFT = "#9fb7d9", C_GRID = "rgba(23,62,130,.12)", C_TEXT = "#5b6b84";
  const fmtN = (x) => (Math.round(x * 10) / 10).toLocaleString("en-US");
  const svgText = (x, y, t, a = "middle", extra = "") => `<text x="${x}" y="${y}" text-anchor="${a}" font-size="11" fill="${C_TEXT}" ${extra}>${t}</text>`;
  // Rounded top (4px), square at the baseline.
  const colPath = (x, y, w, h) => {
    if (h <= 0) return "";
    const r = Math.min(4, w / 2, h);
    return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
  };
  const niceMax = (v) => { if (v <= 0) return 1; const p = 10 ** Math.floor(Math.log10(v)); const m = v / p; return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 5 ? 5 : 10) * p; };
  // Axis top with 4 even steps; counts (whole numbers) get whole-number steps.
  const axisMax = (v, whole) => (whole ? Math.max(4, Math.ceil(v / 4) * 4) : niceMax(v));
  const svgOpen = (w, h) => `<svg class="fc-svg" viewBox="0 0 ${w} ${h}" style="width:${w}px">`;
  const refLine = (pad, W, y, ref, unit) => `<line x1="${pad.l}" x2="${pad.l + W}" y1="${y}" y2="${y}" stroke="${C_TEXT}" stroke-width="1.5" stroke-dasharray="6 4"/>`
    + svgText(pad.l + W + 6, y - 2, ref.label, "start") + svgText(pad.l + W + 6, y + 11, fmtN(ref.value) + (unit || ""), "start", 'font-weight="700"');
  const yAxis = (W, H, pad, max, unit) => {
    let g = "";
    for (let i = 0; i <= 4; i++) {
      const v = (max / 4) * i, y = pad.t + H - (H * i) / 4;
      g += `<line x1="${pad.l}" x2="${pad.l + W}" y1="${y}" y2="${y}" stroke="${C_GRID}"/>` + svgText(pad.l - 6, y + 4, fmtN(v) + (unit || ""), "end");
    }
    return g;
  };
  // series: [{name, color, values[]}], labels[], tips(i, s) -> text; ref: {value, label}
  function columnChart({ labels, series, ref, unit, tip }) {
    const n = labels.length, per = series.length;
    const slot = Math.max(per * 8 + 4, Math.min(48, 940 / n));
    const pad = { t: 16, r: ref ? 64 : 16, b: 34, l: 44 }, W = n * slot, H = 220;
    const whole = !unit && series.every((s) => s.values.every((v) => Number.isInteger(v) && v <= 20));
    const max = axisMax(Math.max(1e-9, ...series.flatMap((s) => s.values), ref ? ref.value : 0), whole);
    const bw = Math.min(24, (slot - 6 - (per - 1) * 2) / per);
    let g = yAxis(W, H, pad, max, unit);
    labels.forEach((lab, i) => {
      const x0 = pad.l + i * slot + (slot - (bw * per + (per - 1) * 2)) / 2;
      series.forEach((s, j) => {
        const v = s.values[i] || 0, h = (H * v) / max, x = x0 + j * (bw + 2);
        g += `<path d="${colPath(x, pad.t + H - h, bw, h)}" fill="${(s.colorAt && s.colorAt(i)) || s.color}"/>`;
        g += `<rect x="${x - 1}" y="${pad.t}" width="${bw + 2}" height="${H}" fill="transparent" data-tip="${esc(tip(i, s, v))}"/>`;
      });
      if (n <= 40 || i % Math.ceil(n / 40) === 0) g += svgText(pad.l + i * slot + slot / 2, pad.t + H + 16, lab);
    });
    if (ref) g += refLine(pad, W, pad.t + H - (H * ref.value) / max, ref, unit);
    g += `<line x1="${pad.l}" x2="${pad.l + W}" y1="${pad.t + H}" y2="${pad.t + H}" stroke="${C_TEXT}"/>`;
    return `${svgOpen(pad.l + W + pad.r, pad.t + H + pad.b)}${g}</svg>`;
  }
  // items: [{label, value, tip}], horizontal bars, largest first.
  function barList({ items, unit }) {
    const max = Math.max(1e-9, ...items.map((x) => x.value));
    const row = 26, pad = { l: 96, r: 60, t: 4 }, W = 520, H = items.length * row;
    let g = "";
    items.forEach((x, i) => {
      const y = pad.t + i * row, w = (W * x.value) / max;
      g += svgText(pad.l - 8, y + 16, x.label, "end", 'font-weight="700" fill="#16213a"');
      g += `<path d="M${pad.l},${y + 4}H${pad.l + Math.max(0, w - 4)}Q${pad.l + w},${y + 4} ${pad.l + w},${y + 8}V${y + 16}Q${pad.l + w},${y + 20} ${pad.l + Math.max(0, w - 4)},${y + 20}H${pad.l}Z" fill="${C_MAIN}"/>`;
      g += svgText(pad.l + w + 6, y + 16, fmtN(x.value) + (unit || ""), "start");
      g += `<rect x="0" y="${y}" width="${pad.l + W + pad.r}" height="${row}" fill="transparent" data-tip="${esc(x.tip)}"/>`;
    });
    return `${svgOpen(pad.l + W + pad.r, pad.t + H + 4)}${g}</svg>`;
  }
  // points: [{label, value, tip}] oldest first; ref: {value, label}
  function lineChart({ points, ref, unit }) {
    const n = points.length;
    const pad = { t: 16, r: ref ? 64 : 24, b: 34, l: 44 }, W = Math.max(360, Math.min(900, n * 40)), H = 220;
    const whole = points.every((p) => Number.isInteger(p.value) && p.value <= 20);
    const max = axisMax(Math.max(1e-9, ...points.map((p) => p.value), ref ? ref.value : 0), whole);
    const x = (i) => pad.l + (n === 1 ? W / 2 : (W * i) / (n - 1)), y = (v) => pad.t + H - (H * v) / max;
    let g = yAxis(W, H, pad, max, unit);
    if (ref) g += refLine(pad, W, y(ref.value), ref, unit);
    g += `<path d="${points.map((p, i) => `${i ? "L" : "M"}${x(i)},${y(p.value)}`).join("")}" fill="none" stroke="${C_MAIN}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`;
    points.forEach((p, i) => {
      g += `<circle cx="${x(i)}" cy="${y(p.value)}" r="4" fill="${C_MAIN}" stroke="#fff" stroke-width="2"/>`;
      g += `<rect x="${x(i) - 12}" y="${pad.t}" width="24" height="${H}" fill="transparent" data-tip="${esc(p.tip)}"/>`;
      if (n <= 16 || i % Math.ceil(n / 16) === 0 || i === n - 1) g += svgText(x(i), pad.t + H + 16, p.label);
    });
    g += `<line x1="${pad.l}" x2="${pad.l + W}" y1="${pad.t + H}" y2="${pad.t + H}" stroke="${C_TEXT}"/>`;
    return `${svgOpen(pad.l + W + pad.r, pad.t + H + pad.b)}${g}</svg>`;
  }
  const legendHtml = (series) => (series.length > 1 ? `<div class="fc-legend">${series.map((s) => `<span><i style="background:${s.color}"></i>${s.name}</span>`).join("")}</div>` : "");
  const tableHtml = (head, rows) => `<details class="fc-table"><summary>Show as table</summary><table><thead><tr>${head.map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></details>`;

  // The pop-up: title, period picker (10 / 20 / 50 / 100 / all / custom), chart, note, table.
  let modal = null;
  function chartModal() {
    if (modal) return modal;
    modal = document.createElement("div");
    modal.className = "fc-modal";
    modal.hidden = true;
    modal.innerHTML = `<div class="fc-panel" role="dialog" aria-modal="true" aria-labelledby="fc-title">
      <button type="button" class="fc-close" aria-label="Close">×</button>
      <h3 id="fc-title"></h3>
      <div class="fc-periods"></div><p class="unlock-msg" data-fc-msg hidden></p>
      <p class="fine fc-sub"></p><div class="fc-body"></div><div class="fc-tip" hidden></div></div>`;
    document.body.append(modal);
    const close = () => { modal.hidden = true; document.body.classList.remove("fc-open"); };
    modal.addEventListener("click", (e) => { if (e.target === modal || e.target.closest(".fc-close")) close(); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !modal.hidden) close(); });
    const tipBox = modal.querySelector(".fc-tip");
    modal.addEventListener("mousemove", (e) => {
      const t = e.target.closest && e.target.closest("[data-tip]");
      if (!t) { tipBox.hidden = true; return; }
      const pr = modal.querySelector(".fc-panel").getBoundingClientRect();
      tipBox.textContent = t.getAttribute("data-tip");
      tipBox.hidden = false;
      tipBox.style.left = `${Math.min(e.clientX - pr.left + 14, pr.width - 220)}px`;
      tipBox.style.top = `${e.clientY - pr.top + 14}px`;
    });
    return modal;
  }
  /**
   * Opens a full chart. build(n) returns {title, sub, html} for the latest n draws (n = all when 0);
   * total = draws stored; isGold: periods other than "all" are a Gold feature (like the History window).
   */
  function openChart(build, total, isGold) {
    const m = chartModal();
    let n = 0;
    const periods = m.querySelector(".fc-periods"), msg = m.querySelector("[data-fc-msg]");
    const draw = () => {
      const c = build(n);
      m.querySelector("#fc-title").textContent = c.title;
      m.querySelector(".fc-sub").textContent = c.sub;
      m.querySelector(".fc-body").innerHTML = c.html;
      periods.querySelectorAll("[data-n]").forEach((b) => b.classList.toggle("on", Number(b.dataset.n) === n));
    };
    const opts = [10, 20, 50, 100];
    periods.innerHTML = `<span class="fc-plabel">Draws:</span>${opts.map((x) => `<button type="button" data-n="${x}"${x > total ? ` disabled title="Only ${total} draws so far"` : ""}>${x}</button>`).join("")}<button type="button" data-n="0">All ${total}</button><label class="fc-custom">Custom <input type="number" min="1" max="${total}" placeholder="${total}"></label>`;
    const choose = (x) => {
      if (x && x !== total && !isGold) { msg.innerHTML = planMsg("gold", "Choosing how many draws to chart"); msg.hidden = false; return; }
      msg.hidden = true;
      n = x >= total ? 0 : x;
      draw();
    };
    periods.onclick = (e) => { const b = e.target.closest("[data-n]"); if (b && !b.disabled) choose(Number(b.dataset.n)); };
    periods.querySelector("input").onchange = (e) => { const x = Math.round(Number(e.target.value)); if (x >= 1) choose(Math.min(x, total)); };
    msg.hidden = true;
    draw();
    m.hidden = false;
    document.body.classList.add("fc-open");
  }

  /**
   * Lotto and Keno: stats for one pool grid (plus the special-ball grid).
   * el: {bar, note, legend, balance, cards, body, bias, biasBox, smart, smartBox, test, testBox, source?, windowSel?}
   * opts: {poolGrid, specialGrid, onChange, sources?}
   */
  function poolStats(el, opts) {
    let mode = "all", all = null, stats = null, game = null, rows = [], srows = [], sourceName = "", tier = "free", win = 0, sourceId = "";
    const selectedNums = () => [...opts.poolGrid.querySelectorAll(".pool-n.on")].map((b) => Number(b.dataset.n));
    const addTo = (grid, n) => {
      const b = grid && grid.querySelector(`.pool-n[data-n="${n}"]`);
      if (!b || b.classList.contains("on")) return;
      if (grid === opts.poolGrid && opts.poolSize && selectedNums().length >= opts.poolSize) { b.classList.add("on"); opts.onChange && opts.onChange(b); return; }
      b.classList.add("on");
    };
    const gold = () => allowed(tier, "gold");
    const perDraw = () => (stats.main[0] || []).length;

    const renderBalance = () => {
      const nums = selectedNums();
      el.balance.hidden = !nums.length;
      if (!nums.length) { el.balance.innerHTML = ""; return; }
      const b = balance(nums, game.lo, game.hi);
      const past = pastShares(stats.main, game.lo, game.hi);
      const bs = bands(game.lo, game.hi);
      const mine = bandShares(nums, bs), theirs = bandShares(stats.main.flat(), bs);
      const top = Math.max(...mine, ...theirs) || 1;
      const h = (x) => pct(x / top);
      const bar = (share, pastShare) => `<span class="bal-bar"><i style="width:${pct(share)}"></i><b style="left:${pct(pastShare)}" title="Past draws"></b></span>`;
      el.balance.innerHTML = `
        <div class="bal-row"><span class="bal-name">Odd / even</span>${bar(b.odd / nums.length, past.odd)}
          <span class="bal-txt">Yours: ${b.odd} odd · ${b.even} even (${pct(b.odd / nums.length)} odd). Past draws: ${pct(past.odd)} odd.</span></div>
        <div class="bal-row"><span class="bal-name">Low / high</span>${bar(b.low / nums.length, past.low)}
          <span class="bal-txt">Yours: ${b.low} low (${game.lo}–${b.lowMax}) · ${b.high} high (${b.lowMax + 1}–${game.hi}). Past draws: ${pct(past.low)} low.</span></div>
        <div class="bal-row"><span class="bal-name">By range</span><span class="bal-bands">${bs.map((x, i) => `<span class="bal-band"><small>${x.from === x.to ? x.from : `${x.from}–${x.to}`}</small>
          <span class="band-col"><i style="height:${h(mine[i])}"></i><b style="height:${h(theirs[i])}"></b></span>
          <small>${Math.round(mine[i] * nums.length)}</small></span>`).join("")}</span>
          <span class="bal-txt">Blue: your numbers in each range. Grey: share of past draws' numbers.</span></div>
        <p class="fine">The line on each bar marks past draws, for comparison.</p>`;
    };

    const cardsHtml = () => {
      const n = stats.main.length, k = perDraw();
      const lm = lowMax(game.lo, game.hi);
      const out = [
        card("Most drawn", list([...rows].sort(byHot).slice(0, 8), "data-add", (r) => plural(r.count, "time")), null, tier, "freq"),
        card("Least drawn", list([...rows].sort(byCold).slice(0, 8), "data-add", (r) => plural(r.count, "time")), null, tier, "freq"),
        card("Longest since drawn", list([...rows].sort(byAgo).slice(0, 8), "data-add", (r) => agoText(r, n)), null, tier, "seen"),
      ];
      if (!gold()) {
        ["Sum of the numbers drawn", "Numbers drawn together", "Odd / even splits", "Low / high splits", "Last digits", "Consecutive numbers", "Drawn with your numbers"]
          .forEach((t) => out.push(locked(t, "gold")));
        if (srows.length) out.push(locked(`${game.specialName || "Special ball"} stats`, "gold", "Special ball"));
        return out.join("");
      }
      const sums = sumRanges(stats.main, game.lo, game.hi, k);
      const comp = companions(stats.main, selectedNums(), 6);
      const adj = adjacent(stats.main, 6);
      const oe = splits(stats.main, (x) => x % 2).slice(0, 5), lh = splits(stats.main, (x) => x <= lm).slice(0, 5);
      const ld = lastDigits(stats.main);
      const top = Math.max(...ld.map((x) => x.share)) || 1;
      const splitBars = (sp, a, b) => bars(sp.map((x) => ({ label: `${x.a} ${a} · ${x.b} ${b}`, share: x.count / n, text: `${plural(x.count, "draw")} (${pct(x.count / n)})` })));
      out.push(
        card("Sum of the numbers drawn", `<p>Past draws added up to between <b>${sums.min}</b> and <b>${sums.max}</b> (average ${Math.round(sums.avg)}). Most common ranges:</p>
          <ul class="stat-ul">${sums.ranges.slice(0, 3).map((r) => `<li>${r.from}–${r.to}: ${plural(r.count, "draw")}</li>`).join("")}</ul>`, "gold", tier, "sum"),
        card("Numbers drawn together", pairList(pairs(stats.main, 6), "No pair has come up together more than once yet."), "gold", tier, "pairs"),
        card("Odd / even splits", splitBars(oe, "odd", "even"), "gold", tier, "oe"),
        card("Low / high splits", `<p class="fine">Low = ${game.lo}–${lm}, high = ${lm + 1}–${game.hi}.</p>` + splitBars(lh, "low", "high"), "gold", tier, "lh"),
        card("Last digits", bars(ld.map((x) => ({ label: `…${x.d}`, share: x.share / top, text: `${plural(x.count, "number")} (${pct(x.share)})` }))), "gold", tier, "ld"),
        card("Consecutive numbers", `<p>${plural(adj.withRun, "draw")} of ${n} (${pct(adj.withRun / n)}) had at least two numbers in a row. Seen most:</p>` + pairList(adj.pairs, "No consecutive pair has come up more than once yet."), "gold", tier, "adj"),
        card("Drawn with your numbers", selectedNums().length
          ? (comp.length ? list(comp, "data-add", (r) => plural(r.count, "time")) : `<p class="fine">Your numbers haven't come up in these draws.</p>`)
          : `<p class="fine">Pick numbers to see which numbers came up in the same draws.</p>`, "gold", tier, "comp"));
      if (srows.length) {
        const name = game.specialName || "Special ball";
        out.push(card(`${name}: most drawn`, list([...srows].sort(byHot).slice(0, 6), "data-add-special", (r) => plural(r.count, "time")), "gold", tier, "sfreq"));
        out.push(card(`${name}: longest since drawn`, list([...srows].sort(byAgo).slice(0, 6), "data-add-special", (r) => agoText(r, n)), "gold", tier, "sseen"));
      }
      return out.join("");
    };

    // Bias Tracker: the latest draws next to the whole window.
    const biasHtml = () => {
      if (!gold()) return `<div class="stat-cards">${locked("Bias Tracker", "gold")}</div>`;
      const n = stats.main.length, k = perDraw();
      const r = Math.min(RECENT, Math.max(1, Math.floor(n / 2)));
      const recent = stats.main.slice(0, r);
      const lm = lowMax(game.lo, game.hi);
      const avg = (ds, f) => (ds.length ? ds.reduce((a, d) => a + d.filter(f).length, 0) / ds.length : 0);
      const fmt = (x) => (Math.round(x * 10) / 10).toString();
      const sR = sumRanges(recent, game.lo, game.hi, k), sA = sumRanges(stats.main, game.lo, game.hi, k);
      const bs = bands(game.lo, game.hi), bR = bandShares(recent.flat(), bs), bA = bandShares(stats.main.flat(), bs);
      const bTop = Math.max(...bR, ...bA) || 1;
      const t = thresholds(rows);
      const hot = new Set(rows.filter((x) => x.count >= t.hot).map((x) => x.n)), cold = new Set(rows.filter((x) => x.count <= t.cold).map((x) => x.n));
      const rf = recent.flat();
      const sk = skips(stats.main, r);
      const skKeys = Object.keys(sk).sort((a, b) => (a === "none") - (b === "none") || Number(a) - Number(b));
      const skTotal = Object.values(sk).reduce((a, b) => a + b, 0) || 1;
      const ldR = lastDigits(recent), ldA = lastDigits(stats.main);
      const ldTop = Math.max(...ldR.map((x) => x.share), ...ldA.map((x) => x.share)) || 1;
      const latest = `the latest ${plural(r, "draw")}`, whole = `all ${n}`;
      const cards = [
        card("Odd / even", `<p>Odd numbers per draw: <b>${fmt(avg(recent, (x) => x % 2))}</b> in ${latest}, ${fmt(avg(stats.main, (x) => x % 2))} across ${whole}.</p>`, null, tier, "b-oe"),
        card("Low / high", `<p>Low numbers (${game.lo}–${lm}) per draw: <b>${fmt(avg(recent, (x) => x <= lm))}</b> in ${latest}, ${fmt(avg(stats.main, (x) => x <= lm))} across ${whole}.</p>`, null, tier, "b-lh"),
        card("Sum", `<p>Average sum: <b>${Math.round(sR.avg)}</b> in ${latest}, ${Math.round(sA.avg)} across ${whole}.</p><p class="fine">Latest sums, newest first: ${recent.map((d) => d.reduce((a, b) => a + b, 0)).join(", ")}</p>`, null, tier, "b-sum"),
        card("Number groups", bars(bs.map((b, i) => ({ label: b.from === b.to ? String(b.from) : `${b.from}–${b.to}`, share: bR[i] / bTop, cmp: bA[i] / bTop, text: `${pct(bR[i])} · ${pct(bA[i])}` })))
          + `<p class="fine">Share of the numbers drawn in each group: ${latest} · ${whole}. The line marks ${whole}.</p>`, null, tier, "b-groups"),
        card("Hot / cold", `<p>Of the ${plural(rf.length, "number")} drawn in ${latest}, <b>${rf.filter((x) => hot.has(x)).length}</b> are among the most drawn and <b>${rf.filter((x) => cold.has(x)).length}</b> among the least drawn across ${whole}.</p>`, null, tier, "b-hc"),
        card("Skips", bars(skKeys.map((key) => ({ label: key === "none" ? "first" : key, share: sk[key] / skTotal, text: `${sk[key]} (${pct(sk[key] / skTotal)})` })))
          + `<p class="fine">For each number drawn in ${latest}: how many draws had passed since it was drawn before (0 = also in the draw before; first = not earlier in these draws).</p>`, null, tier, "b-skips"),
        card("Last digits", bars(ldR.map((x, i) => ({ label: `…${x.d}`, share: x.share / ldTop, cmp: ldA[i].share / ldTop, text: `${pct(x.share)} · ${pct(ldA[i].share)}` })))
          + `<p class="fine">${latest.charAt(0).toUpperCase() + latest.slice(1)} · ${whole}. The line marks ${whole}.</p>`, null, tier, "b-ld"),
        card("Percentage", list([...rows].sort(byHot).slice(0, 8), "data-add", (x) => `${pct(x.count / n)} of draws`) + `<p class="fine">Share of the ${n} draws each number appeared in.</p>`, null, tier, "freq"),
      ];
      return `<p class="fine">The latest ${plural(r, "draw")} compared with all ${n} draws above.</p><div class="stat-cards">${cards.join("")}</div>`;
    };

    // Smart Picks: fills the pool from the stats you choose.
    const smartHtml = () => {
      if (!gold()) return `<div class="stat-cards">${locked("Smart Picks", "gold")}</div>`;
      const maxPool = opts.poolSize || Math.min(allowed(tier, "platinum") ? 56 : 20, game.hi - game.lo + 1);
      const v = opts.poolSize || Math.min(maxPool, Math.max(game.k + 1, 10));
      return `<p>${SMART_TEXT}</p>
        <div class="sp-form">
          <label class="sp-q">How many numbers <input type="number" min="${game.k + 1}" max="${maxPool}" value="${v}" data-sp-size></label>
        </div>
        <button type="button" class="btn" data-sp-go>Smart Pick</button>
        <div data-sp-out></div>`;
    };
    const runSmart = (box) => {
      const maxPool = opts.poolSize || Math.min(allowed(tier, "platinum") ? 56 : 20, game.hi - game.lo + 1);
      const size = Math.min(maxPool, Math.max(game.k + 1, Number($q(box, "[data-sp-size]").value) || 10));
      const picks = smartPick({ rows, pairsList: pairs(stats.main, 20), size, quota: smartQuota(size), draws: stats.main.length,
        past: pastShares(stats.main, game.lo, game.hi), lo: game.lo, hi: game.hi });
      opts.poolGrid.querySelectorAll(".pool-n.on").forEach((b) => b.classList.remove("on"));
      picks.forEach((p) => addTo(opts.poolGrid, p.n));
      $q(box, "[data-sp-out]").innerHTML = `<div class="sp-list">${picks.map((p) => `<div class="sp-item">${ball(p.n, `data-add="${p.n}"`, true)}<ul>${p.reasons.map((x) => `<li>${x}</li>`).join("")}</ul></div>`).join("")}</div>
        <p class="fine">Added to your numbers above. Tap Smart Pick again for a different set.</p>`;
      opts.onChange && opts.onChange();
    };

    // Test Drive: the pool (and, after generating, the wheel's lines) against the draws above.
    const testHtml = () => (gold()
      ? `<p class="fine">See how your numbers would have done in the draws above.</p><button type="button" class="btn btn-light" data-test-pool>Test my numbers</button><div data-test-out></div>`
      : `<div class="stat-cards">${locked("Test Drive", "gold")}</div>`);
    const runPoolTest = (box) => {
      const pool = selectedNums();
      const out = $q(box, "[data-test-out]");
      if (!pool.length) { out.innerHTML = `<p class="fine">Pick some numbers first.</p>`; return; }
      const n = stats.main.length, k = perDraw(), res = poolTest(stats.main, pool);
      const keys = Object.keys(res).map(Number).sort((a, b) => b - a);
      out.innerHTML = `<p>In the last ${plural(n, "draw")}, this many of the ${game.kind === "keno" ? "numbers drawn" : game.special ? "main numbers drawn" : "numbers drawn"} were among your ${plural(pool.length, "number")}:</p>` +
        bars(keys.map((m) => ({ label: `${m} of ${k}`, share: res[m] / n, text: plural(res[m], "draw") }))) +
        (game.kind === "keno" ? "" : `<p class="fine">After you generate a wheel, its lines are tested too, with the prizes they would have won.</p>`);
    };
    const runCsv = () => {
      const n = stats.main.length;
      const out = [["pool", "number", "times_drawn", "share_of_draws", "draws_since_last"]];
      rows.forEach((r) => out.push(["main", r.n, r.count, (r.count / n).toFixed(4), r.ago === null ? "" : r.ago]));
      srows.forEach((r) => out.push([(game.specialName || "special").replace(/,/g, ""), r.n, r.count, (r.count / n).toFixed(4), r.ago === null ? "" : r.ago]));
      csvDownload(`${game.id}-stats-${n}-draws.csv`, out);
    };


    // Full charts behind the cards, for the latest n draws (all when 0).
    const chartFor = (key, n0) => {
      const st = cut(all, n0), n = st.main.length, k = (st.main[0] || []).length, lm = lowMax(game.lo, game.hi);
      const rws = freq(st.main, game.lo, game.hi);
      const sp = game.special && st.special && st.special.some((x) => x.length) ? freq(st.special, game.special[0], game.special[1]) : [];
      const sname = game.specialName || "Special ball";
      const sub = `Last ${plural(n, `${sourceName ? sourceName + " " : ""}draw`)}, through ${st.through}.`;
      const old = [...st.main].reverse(), dates = [...(st.dates || [])].reverse();
      const lbl = (i) => dates[i] || `#${i + 1}`;
      const sum = (d) => d.reduce((a, b) => a + b, 0);
      const freqChart = (rs, title, lo, what) => ({
        title, sub: `${sub} The dashed line is the average.`,
        html: columnChart({ labels: rs.map((r) => r.n), series: [{ name: "Times drawn", color: C_MAIN, values: rs.map((r) => r.count) }],
          ref: { value: rs.reduce((a, r) => a + r.count, 0) / rs.length, label: "Average" },
          tip: (i, _s, v) => `${what} ${rs[i].n}: drawn ${plural(v, "time")} (${pct(v / n)} of draws)` })
          + tableHtml([what, "Times drawn", "Share of draws", "Draws since"], rs.map((r) => [r.n, r.count, pct(r.count / n), r.ago === null ? "–" : r.ago])),
      });
      const seenChart = (rs, title, what) => ({
        title, sub: `${sub} Lighter bars: not drawn in these draws.`,
        html: legendHtml([{ name: "Draws since last drawn", color: C_MAIN }, { name: `Not drawn in the last ${n}`, color: C_SOFT }])
          + columnChart({ labels: rs.map((r) => r.n), series: [{ name: "Draws since", color: C_MAIN, colorAt: (i) => (rs[i].ago === null ? C_SOFT : C_MAIN), values: rs.map((r) => (r.ago === null ? n : r.ago)) }],
            tip: (i) => `${what} ${rs[i].n}: ${rs[i].ago === null ? `not drawn in the last ${n}` : rs[i].ago === 0 ? "in the latest draw" : `last drawn ${plural(rs[i].ago, "draw")} ago`}` })
          + tableHtml([what, "Draws since last drawn"], rs.map((r) => [r.n, r.ago === null ? `not in ${n}` : r.ago])),
      });
      const perDrawLine = (title, f, what) => {
        const pts = old.map((d, i) => ({ label: lbl(i), value: f(d), tip: `${lbl(i)}: ${what} ${fmtN(f(d))}` }));
        const avg = pts.reduce((a, p) => a + p.value, 0) / (pts.length || 1);
        return { title, sub: `${sub} Oldest on the left. The dashed line is the average.`,
          html: lineChart({ points: pts, ref: { value: avg, label: "Average" } }) + tableHtml(["Draw", what], pts.map((p) => [p.label, p.value]).reverse()) };
      };
      const splitChart = (title, test, a, b) => {
        const c = {};
        st.main.forEach((d) => { const x = d.filter(test).length; c[x] = (c[x] || 0) + 1; });
        const ks = Array.from({ length: k + 1 }, (_, i) => i);
        return { title, sub,
          html: columnChart({ labels: ks.map((x) => `${x}–${k - x}`), series: [{ name: "Draws", color: C_MAIN, values: ks.map((x) => c[x] || 0) }],
            tip: (i, _s, v) => `${ks[i]} ${a} · ${k - ks[i]} ${b}: ${plural(v, "draw")} (${pct(v / n)})` })
            + `<p class="fine">Labels: ${a}–${b}.</p>` + tableHtml([`${a} · ${b}`, "Draws", "Share"], ks.map((x) => [`${x} · ${k - x}`, c[x] || 0, pct((c[x] || 0) / n)])) };
      };
      const pairChart = (title, ps, note) => ({
        title, sub: note ? `${sub} ${note}` : sub,
        html: ps.length ? barList({ items: ps.map((x) => ({ label: `${x.a} & ${x.b}`, value: x.count, tip: `${x.a} and ${x.b}: together in ${plural(x.count, "draw")}` })) })
          + tableHtml(["Pair", "Draws together"], ps.map((x) => [`${x.a} & ${x.b}`, x.count])) : `<p class="fine">No pair has come up together more than once in these draws.</p>`,
      });
      const recentVsAll = (title, labels, rec, al, r, what) => ({
        title, sub: `${sub} Blue: the latest ${plural(r, "draw")}. Grey: all ${n}.`,
        html: legendHtml([{ name: `Latest ${r}`, color: C_MAIN }, { name: `All ${n}`, color: C_SOFT }])
          + columnChart({ labels, unit: "%", series: [{ name: `Latest ${r}`, color: C_MAIN, values: rec.map((x) => x * 100) }, { name: `All ${n}`, color: C_SOFT, values: al.map((x) => x * 100) }],
            tip: (i, s2, v) => `${what} ${labels[i]}: ${fmtN(v)}% (${s2.name.toLowerCase()})` })
          + tableHtml([what, `Latest ${r}`, `All ${n}`], labels.map((l, i) => [l, pct(rec[i]), pct(al[i])])),
      });
      const r = Math.min(RECENT, Math.max(1, Math.floor(n / 2)));
      switch (key) {
        case "freq": return freqChart(rws, "How often each number was drawn", game.lo, "Number");
        case "seen": return seenChart(rws, "Draws since each number was last drawn", "Number");
        case "sfreq": return freqChart(sp, `How often each ${sname} was drawn`, 1, sname);
        case "sseen": return seenChart(sp, `Draws since each ${sname} was last drawn`, sname);
        case "sum": case "b-sum": return perDrawLine("Sum of the numbers in each draw", sum, "sum");
        case "pairs": return pairChart("Numbers drawn together most often", pairs(st.main, 20));
        case "oe": return splitChart("Odd / even splits", (x) => x % 2, "odd", "even");
        case "lh": return splitChart(`Low / high splits (low = ${game.lo}–${lm})`, (x) => x <= lm, "low", "high");
        case "ld": {
          const ld = lastDigits(st.main);
          return { title: "Last digits of the numbers drawn", sub,
            html: columnChart({ labels: ld.map((x) => `…${x.d}`), unit: "%", series: [{ name: "Share", color: C_MAIN, values: ld.map((x) => x.share * 100) }],
              tip: (i) => `Ending in ${ld[i].d}: ${plural(ld[i].count, "number")} (${pct(ld[i].share)})` })
              + tableHtml(["Last digit", "Numbers", "Share"], ld.map((x) => [x.d, x.count, pct(x.share)])) };
        }
        case "adj": { const a = adjacent(st.main, 20); return pairChart("Consecutive numbers drawn most often", a.pairs, `${plural(a.withRun, "draw")} of ${n} (${pct(a.withRun / n)}) had at least two numbers in a row.`); }
        case "comp": {
          const sel = selectedNums();
          if (!sel.length) return { title: "Drawn with your numbers", sub, html: `<p class="fine">Pick some numbers first.</p>` };
          const cs = companions(st.main, sel, 20);
          return { title: `Drawn with your numbers (${sel.join(", ")})`, sub,
            html: cs.length ? barList({ items: cs.map((x) => ({ label: String(x.n), value: x.count, tip: `${x.n}: in the same draw as your numbers ${plural(x.count, "time")}` })) })
              + tableHtml(["Number", "Times with your numbers"], cs.map((x) => [x.n, x.count])) : `<p class="fine">Your numbers haven't come up in these draws.</p>` };
        }
        case "b-oe": return perDrawLine("Odd numbers in each draw", (d) => d.filter((x) => x % 2).length, "odd numbers");
        case "b-lh": return perDrawLine(`Low numbers (${game.lo}–${lm}) in each draw`, (d) => d.filter((x) => x <= lm).length, "low numbers");
        case "b-hc": {
          const t = thresholds(rws), hot = new Set(rws.filter((x) => x.count >= t.hot).map((x) => x.n));
          return perDrawLine("Most-drawn numbers in each draw", (d) => d.filter((x) => hot.has(x)).length, "numbers among the most drawn");
        }
        case "b-groups": {
          const bs = bands(game.lo, game.hi);
          return recentVsAll("Number groups: latest draws vs all", bs.map((b) => (b.from === b.to ? String(b.from) : `${b.from}–${b.to}`)), bandShares(st.main.slice(0, r).flat(), bs), bandShares(st.main.flat(), bs), r, "Group");
        }
        case "b-ld": return recentVsAll("Last digits: latest draws vs all", Array.from({ length: 10 }, (_, d) => `…${d}`), lastDigits(st.main.slice(0, r)).map((x) => x.share), lastDigits(st.main).map((x) => x.share), r, "Ending");
        case "b-skips": {
          const sk = skips(st.main, r);
          const keys = Object.keys(sk).sort((a, b) => (a === "none") - (b === "none") || Number(a) - Number(b));
          return { title: `Skips in the latest ${plural(r, "draw")}`, sub: `${sub} For each number drawn: how many draws had passed since it was drawn before.`,
            html: columnChart({ labels: keys.map((x) => (x === "none" ? "first" : x)), series: [{ name: "Numbers", color: C_MAIN, values: keys.map((x) => sk[x]) }],
              tip: (i, _s, v) => `${keys[i] === "none" ? "Not earlier in these draws" : `${keys[i]} draws skipped`}: ${plural(v, "number")}` })
              + tableHtml(["Draws skipped", "Numbers"], keys.map((x) => [x === "none" ? "first" : x, sk[x]])) };
        }
        default: return { title: "", sub: "", html: "" };
      }
    };
    const openFull = (key) => openChart((m) => chartFor(key, m), all.main.length, gold());

    const markCards = () => {
      const on = new Set(selectedNums());
      const son = new Set(opts.specialGrid ? [...opts.specialGrid.querySelectorAll(".pool-n.on")].map((b) => Number(b.dataset.n)) : []);
      [el.body, el.bias, el.smart].forEach((box) => {
        box.querySelectorAll("[data-add]").forEach((b) => b.classList.toggle("on", on.has(Number(b.dataset.add))));
        box.querySelectorAll("[data-add-special]").forEach((b) => b.classList.toggle("on", son.has(Number(b.dataset.addSpecial))));
      });
    };
    const renderPanels = () => {
      el.body.innerHTML = `<p class="fine">Tap a ball to add it to your numbers.</p><div class="stat-cards" data-card-list>${cardsHtml()}</div><div class="stat-csv">${csvButton(tier)}</div>`;
      el.bias.innerHTML = biasHtml();
      el.smart.innerHTML = smartHtml();
      el.test.innerHTML = testHtml();
      markCards();
    };
    const onClick = (e) => {
      const t = e.target;
      const fc = t.closest("[data-chart]");
      if (fc) { openFull(fc.dataset.chart); return; }
      const b = t.closest("[data-add],[data-add-special]");
      if (b) {
        if (b.dataset.add) addTo(opts.poolGrid, b.dataset.add); else addTo(opts.specialGrid, b.dataset.addSpecial);
        opts.onChange && opts.onChange();
        return;
      }
      if (t.closest("[data-sp-go]")) runSmart(el.smart);
      else if (t.closest("[data-test-pool]")) runPoolTest(el.test);
      else if (t.closest("[data-csv]")) runCsv();
    };
    [el.body, el.bias, el.smart, el.test].forEach((box) => box.addEventListener("click", onClick));

    const repaint = () => {
      if (!stats) return;
      paint(opts.poolGrid, rows, mode);
      if (opts.specialGrid) paint(opts.specialGrid, srows, mode);
      el.legend.innerHTML = legend(stats.main.length, "ball", opts.needText && opts.needText());
      el.legend.hidden = false;
    };

    const show = (on) => { [el.bar, el.legend, el.cards, el.biasBox, el.smartBox, el.testBox].forEach((x) => x && (x.hidden = !on)); if (!on) el.balance.hidden = true; };
    const source = () => (game.kind === "keno" && opts.sources ? opts.sources.find((s) => s.id === sourceId) || opts.sources[0] || null : null);
    function recompute() {
      stats = cut(all, gold() ? win : 0);
      rows = freq(stats.main, game.lo, game.hi);
      srows = game.special && stats.special && stats.special.some((s) => s.length) ? freq(stats.special, game.special[0], game.special[1]) : [];
      el.note.textContent = basis(stats, sourceName);
      renderPanels();
      renderBalance();
      repaint();
    }
    function set(g) {
      game = g;
      const src = source();
      all = src ? src.stats : g.stats;
      sourceName = src ? src.name : "";
      if (!all || !all.main || !all.main.length) { all = stats = null; show(false); return; }
      if (el.windowSel) windowSelect(el.windowSel, all.main.length, tier, win);
      show(true);
      recompute();
    }
    if (el.source && opts.sources) {
      el.source.innerHTML = opts.sources.map((s) => `<option value="${s.id}">${esc(s.name)} (${plural(s.stats.main.length, "draw")})</option>`).join("");
      sourceId = el.source.value;
      el.source.addEventListener("change", () => { sourceId = el.source.value; if (game) set(game); });
    }
    if (el.windowSel) el.windowSel.addEventListener("change", () => windowChange(el, gold(), (w) => { win = w; if (all) recompute(); }));
    return {
      set,
      setTier(t) { tier = t || "free"; if (game) set(game); },
      // After the pool changes: rebuilt grids lose their marks; the balance and "drawn with your numbers" follow the pool.
      update() {
        if (!stats) return;
        repaint();
        renderBalance();
        const cl = el.body.querySelector("[data-card-list]");
        if (cl) cl.innerHTML = cardsHtml();
        markCards();
      },
      // After a wheel is generated: test its lines on the same draws (Gold).
      lines(res, box) {
        if (!box || !stats) return;
        if (!gold()) { box.innerHTML = `<div class="stat-cards">${locked("Test these lines on past draws", "gold", "Line test")}</div>`; return; }
        const n = stats.main.length;
        if (game.kind === "keno" || !game.prizes || !Object.keys(game.prizes).length) {
          box.innerHTML = `<p class="fine">We don't have this game's prize amounts, so its lines can't be tested for prizes.</p>`;
          return;
        }
        const r = lineTest(res.lines, stats.main, stats.special || [], game.prizes, !!game.special);
        const cost = res.lines.length * n * (game.price || 0);
        const label = (key) => {
          const [t, s] = key.split("+");
          return `${t} number${t === "1" ? "" : "s"}${s === "1" ? ` + ${game.specialName || "special ball"}` : ""}`;
        };
        const keys = Object.keys(r.tiers).sort((a, b) => parseInt(b, 10) - parseInt(a, 10) || b.localeCompare(a));
        box.innerHTML = `<h4>Your ${plural(res.lines.length, "line")} over the last ${plural(n, "draw")}</h4>
          <p>Cost: <b>${money(cost)}</b> · Prizes: <b>${money(r.total)}</b>${r.jackpots ? ` plus ${plural(r.jackpots, "jackpot")}` : ""}${r.unknown ? ` plus ${plural(r.unknown, "prize")} we don't have an amount for` : ""}.</p>
          ${keys.length ? `<ul class="stat-ul">${keys.map((key) => `<li>${label(key)}: ${plural(r.tiers[key], "time")} (${game.prizes[key] === "Jackpot" ? "jackpot" : typeof game.prizes[key] === "number" ? money(game.prizes[key]) + " each" : "amount unknown"})</li>`).join("")}</ul>` : `<p class="fine">No line would have won a prize.</p>`}
          <p class="fine">Base prizes, without multipliers such as Power Play (California pays pari-mutuel prizes instead). Lines without a ${game.specialName || "special ball"} can only win the main-number prizes.</p>`;
      },
    };
  }

  /**
   * Pick 2-5: per-position marks and cards, Smart Picks, Bias Tracker and Test Drive.
   * el: {bar, note, legend, cards, body, windowSel?, bias, biasBox, smart, smartBox, test, testBox}; opts: {posBox}
   */
  function digitStats(el, opts) {
    let mode = "all", all = null, stats = null, prow = [], tier = "free", win = 0, game = null;
    const grids = () => [...opts.posBox.querySelectorAll(".pos-row .pool")];
    const sel = () => grids().map((g) => [...g.querySelectorAll(".pool-n.on")].map((b) => Number(b.dataset.n)));
    const gold = () => allowed(tier, "gold");
    const repaint = () => {
      if (!stats) return;
      grids().forEach((g, i) => prow[i] && paint(g, prow[i], mode));
      el.legend.innerHTML = legend(stats.main.length, "digit");
      el.legend.hidden = false;
    };
    const addDigit = (pos, d) => {
      const g = grids()[pos];
      const t = g && g.querySelector(`.pool-n[data-n="${d}"]`);
      if (t) t.classList.add("on");
    };

    const cardsHtml = () => {
      const n = stats.main.length;
      const sums = sumRanges(stats.main, 0, 9, game.digits);
      const cell = (rows, i, label) => `<div class="stat-balls">${rows.map((r) => `<span class="stat-ball">${ball(r.n, `data-pos="${i}" data-add="${r.n}"`)}<small>${label(r)}</small></span>`).join("")}</div>`;
      const cards = prow.map((rows, i) => card(`Position ${i + 1}`,
        `<h5>Most drawn</h5>${cell([...rows].sort(byHot).slice(0, 3), i, (r) => plural(r.count, "time"))}
         <h5>Least drawn</h5>${cell([...rows].sort(byCold).slice(0, 3), i, (r) => plural(r.count, "time"))}
         <h5>Longest since drawn</h5>${cell([...rows].sort(byAgo).slice(0, 3), i, (r) => agoText(r, n))}`, null, tier, "d-pos"));
      cards.push(card("Sum of the digits drawn", `<p>Past draws added up to between <b>${sums.min}</b> and <b>${sums.max}</b> (average ${Math.round(sums.avg)}). Most common ranges:</p>
        <ul class="stat-ul">${sums.ranges.slice(0, 3).map((r) => `<li>${r.from}–${r.to}: ${plural(r.count, "draw")}</li>`).join("")}</ul>`, "gold", tier, "d-sum"));
      return `<p class="fine">Tap a digit to add it to that position.</p><div class="stat-cards">${cards.join("")}</div><div class="stat-csv">${csvButton(tier)}</div>`;
    };

    // Bias Tracker: the latest draws next to the whole window.
    const biasHtml = () => {
      if (!gold()) return `<div class="stat-cards">${locked("Bias Tracker", "gold", "Bias Tracker digits")}</div>`;
      const n = stats.main.length, k = game.digits;
      const r = Math.min(RECENT, Math.max(1, Math.floor(n / 2)));
      const recent = stats.main.slice(0, r);
      const latest = `the latest ${plural(r, "draw")}`, whole = `all ${n}`;
      const avg = (ds, f) => (ds.length ? ds.reduce((a, d) => a + d.filter(f).length, 0) / ds.length : 0);
      const fmt = (x) => (Math.round(x * 10) / 10).toString();
      const sum = (d) => d.reduce((a, b) => a + b, 0);
      const distinct = (ds) => { const c = {}; ds.forEach((d) => { const x = new Set(d).size; c[x] = (c[x] || 0) + 1; }); return c; };
      const dR = distinct(recent), dA = distinct(stats.main);
      const dLabel = (x) => (x === k ? "All different" : x === 1 ? "All the same" : `${x} different digits`);
      const roots = (ds) => { const c = {}; ds.forEach((d) => { const x = digitalRoot(sum(d)); c[x] = (c[x] || 0) + 1; }); return c; };
      const rR = roots(recent), rA = roots(stats.main);
      const t = prow.map((rows) => thresholds(rows));
      let hot = 0, cold = 0;
      recent.forEach((d) => d.forEach((x, i) => { const row = prow[i][x]; if (row.count >= t[i].hot) hot++; if (row.count <= t[i].cold) cold++; }));
      const sk = {};
      recent.forEach((d, j) => d.forEach((x, i) => {
        let m = j + 1;
        while (m < stats.main.length && stats.main[m][i] !== x) m++;
        const key = m < stats.main.length ? String(m - j - 1) : "first";
        sk[key] = (sk[key] || 0) + 1;
      }));
      const skKeys = Object.keys(sk).sort((a, b) => (a === "first") - (b === "first") || Number(a) - Number(b));
      const skTotal = Object.values(sk).reduce((a, b) => a + b, 0) || 1;
      const cmpBars = (keys, cR, cA, label) => {
        const top = Math.max(...keys.map((x) => Math.max((cR[x] || 0) / r, (cA[x] || 0) / n))) || 1;
        return bars(keys.map((x) => ({ label: label(x), share: (cR[x] || 0) / r / top, cmp: (cA[x] || 0) / n / top, text: `${pct((cR[x] || 0) / r)} · ${pct((cA[x] || 0) / n)}` })));
      };
      const dKeys = [...new Set([...Object.keys(dR), ...Object.keys(dA)])].map(Number).sort((a, b) => b - a);
      const rKeys = [...new Set([...Object.keys(rR), ...Object.keys(rA)])].map(Number).sort((a, b) => a - b);
      const cards = [
        card("Odd / even", `<p>Odd digits per draw: <b>${fmt(avg(recent, (x) => x % 2))}</b> in ${latest}, ${fmt(avg(stats.main, (x) => x % 2))} across ${whole}.</p>`, null, tier, "db-oe"),
        card("Low / high", `<p>High digits (5–9) per draw: <b>${fmt(avg(recent, (x) => x >= 5))}</b> in ${latest}, ${fmt(avg(stats.main, (x) => x >= 5))} across ${whole}.</p>`, null, tier, "db-high"),
        card("Sum", `<p>Average sum: <b>${fmt(recent.reduce((a, d) => a + sum(d), 0) / r)}</b> in ${latest}, ${fmt(stats.main.reduce((a, d) => a + sum(d), 0) / n)} across ${whole}.</p><p class="fine">Latest sums, newest first: ${recent.map(sum).join(", ")}</p>`, null, tier, "db-sum"),
        card("Repeated digits", cmpBars(dKeys, dR, dA, dLabel) + `<p class="fine">${latest.charAt(0).toUpperCase() + latest.slice(1)} · ${whole}. The line marks ${whole}.</p>`, null, tier, "db-rep"),
        card("Hot / cold", `<p>Of the ${plural(r * k, "digit")} drawn in ${latest}, <b>${hot}</b> are among the most drawn in their position and <b>${cold}</b> among the least drawn, across ${whole}.</p>`, null, tier, "db-hot"),
        card("Skips", bars(skKeys.map((x) => ({ label: x, share: sk[x] / skTotal, text: `${sk[x]} (${pct(sk[x] / skTotal)})` })))
          + `<p class="fine">For each digit drawn in ${latest}: how many draws had passed since the same digit came up in that position (0 = also in the draw before; first = not earlier in these draws).</p>`, null, tier, "db-skips"),
        card("Root sum", cmpBars(rKeys, rR, rA, (x) => String(x)) + `<p class="fine">Root sum: add the digits, then add the result's digits until one digit is left. ${latest.charAt(0).toUpperCase() + latest.slice(1)} · ${whole}.</p>`, null, tier, "db-root"),
        card("Percentage", prow.map((rows, i) => `<h5>Position ${i + 1}</h5><div class="stat-balls">${[...rows].sort(byHot).slice(0, 3).map((x) => `<span class="stat-ball">${ball(x.n, `data-pos="${i}" data-add="${x.n}"`)}<small>${pct(x.count / n)}</small></span>`).join("")}</div>`).join("")
          + `<p class="fine">Share of the ${n} draws each digit appeared in, by position.</p>`, null, tier, "d-pos"),
      ];
      return `<p class="fine">The latest ${plural(r, "draw")} compared with all ${n} draws above.</p><div class="stat-cards">${cards.join("")}</div>`;
    };

    const smartHtml = () => {
      if (!gold()) return `<div class="stat-cards">${locked("Smart Picks", "gold", "Smart Picks digits")}</div>`;
      return `<p>${SMART_DIGITS_TEXT}</p>
        <div class="sp-form">
          <label class="sp-q">Digits per position <input type="number" min="1" max="10" value="3" data-sp-size></label>
        </div>
        <button type="button" class="btn" data-sp-go>Smart Pick</button>
        <div data-sp-out></div>`;
    };
    const runSmart = () => {
      const box = el.smart;
      const per = Math.min(10, Math.max(1, Number($q(box, "[data-sp-size]").value) || 3));
      const picks = digitSmartPick({ prow, per, draws: stats.main.length, quota: { hot: Math.ceil(per / 3), seen: Math.round(per / 3), cold: per >= 5 ? 1 : 0 } });
      grids().forEach((g) => g.querySelectorAll(".pool-n.on").forEach((b) => b.classList.remove("on")));
      picks.forEach((ps, i) => ps.forEach((p) => addDigit(i, p.n)));
      $q(box, "[data-sp-out]").innerHTML = picks.map((ps, i) => `<div class="sp-row"><span class="pos-label">Position ${i + 1}</span><div class="sp-list">${ps.map((p) => `<div class="sp-item">${ball(p.n, `data-pos="${i}" data-add="${p.n}"`, true)}<ul>${p.reasons.map((x) => `<li>${x}</li>`).join("")}</ul></div>`).join("")}</div></div>`).join("")
        + `<p class="fine">Added to the positions above. Tap Smart Pick again for a different set.</p>`;
    };

    const testHtml = () => (gold()
      ? `<p class="fine">See how your digits would have done in the draws above.</p><button type="button" class="btn btn-light" data-test-pool>Test my digits</button><div data-test-out></div>`
      : `<div class="stat-cards">${locked("Test Drive", "gold", "Test Drive digits")}</div>`);
    const runPoolTest = () => {
      const out = $q(el.test, "[data-test-out]");
      const s = sel();
      if (!s.some((x) => x.length)) { out.innerHTML = `<p class="fine">Pick some digits first.</p>`; return; }
      const n = stats.main.length, k = game.digits, res = digitPoolTest(stats.main, s);
      const keys = Object.keys(res).map(Number).sort((a, b) => b - a);
      out.innerHTML = `<p>In the last ${plural(n, "draw")}, this many positions' drawn digit was among the digits you chose for that position:</p>`
        + bars(keys.map((m) => ({ label: `${m} of ${k}`, share: res[m] / n, text: plural(res[m], "draw") })))
        + `<p class="fine">${k} of ${k} means one of your straight lines matched that draw exactly. After you generate a wheel, its lines are tested too, with the prizes they would have won.</p>`;
    };

    el.body.addEventListener("click", (e) => {
      if (e.target.closest("[data-csv]")) {
        const n = stats.main.length, out = [["position", "digit", "times_drawn", "share_of_draws", "draws_since_last"]];
        prow.forEach((rows, i) => rows.forEach((r) => out.push([i + 1, r.n, r.count, (r.count / n).toFixed(4), r.ago === null ? "" : r.ago])));
        csvDownload(`${game.id}-stats-${n}-draws.csv`, out);
      }
    });
    [el.body, el.bias, el.smart, el.test].forEach((box) => box && box.addEventListener("click", (e) => {
      const fc = e.target.closest("[data-chart]");
      if (fc) { openChart((m) => chartFor(fc.dataset.chart, m), all.main.length, gold()); return; }
      const b = e.target.closest("[data-pos]");
      if (b) { addDigit(Number(b.dataset.pos), b.dataset.add); b.classList.add("on"); return; }
      if (box === el.smart && e.target.closest("[data-sp-go]")) runSmart();
      if (box === el.test && e.target.closest("[data-test-pool]")) runPoolTest();
    }));


    // Full charts behind the cards, for the latest n draws (all when 0).
    const chartFor = (key, n0) => {
      const st = cut(all, n0), n = st.main.length, k = game.digits;
      const pr = positions(st.main, k);
      const sub = `Last ${plural(n, "draw")}, through ${st.through}.`;
      const old = [...st.main].reverse(), dates = [...(st.dates || [])].reverse();
      const lbl = (i) => dates[i] || `#${i + 1}`;
      const sum = (d) => d.reduce((a, b) => a + b, 0);
      const perDrawLine = (title, f, what) => {
        const pts = old.map((d, i) => ({ label: lbl(i), value: f(d), tip: `${lbl(i)} (${d.join("")}): ${what} ${fmtN(f(d))}` }));
        const avg = pts.reduce((a, p) => a + p.value, 0) / (pts.length || 1);
        return { title, sub: `${sub} Oldest on the left. The dashed line is the average.`,
          html: lineChart({ points: pts, ref: { value: avg, label: "Average" } }) + tableHtml(["Draw", what], pts.map((p) => [p.label, p.value]).reverse()) };
      };
      const r = Math.min(RECENT, Math.max(1, Math.floor(n / 2)));
      const dist = (ds, f) => { const c = {}; ds.forEach((d) => { const x = f(d); c[x] = (c[x] || 0) + 1; }); return c; };
      const recentVsAll = (title, keys, f, label, what) => {
        const cr = dist(st.main.slice(0, r), f), ca = dist(st.main, f);
        const labels = keys.map(label);
        return { title, sub: `${sub} Blue: the latest ${plural(r, "draw")}. Grey: all ${n}.`,
          html: legendHtml([{ name: `Latest ${r}`, color: C_MAIN }, { name: `All ${n}`, color: C_SOFT }])
            + columnChart({ labels, unit: "%", series: [{ name: `Latest ${r}`, color: C_MAIN, values: keys.map((x) => ((cr[x] || 0) / r) * 100) }, { name: `All ${n}`, color: C_SOFT, values: keys.map((x) => ((ca[x] || 0) / n) * 100) }],
              tip: (i, s2, v) => `${what} ${labels[i]}: ${fmtN(v)}% (${s2.name.toLowerCase()})` })
            + tableHtml([what, `Latest ${r}`, `All ${n}`], keys.map((x, i) => [labels[i], pct((cr[x] || 0) / r), pct((ca[x] || 0) / n)])) };
      };
      switch (key) {
        case "d-pos": return { title: "How often each digit was drawn, by position", sub: `${sub} The dashed line is the average.`,
          html: pr.map((rows, i) => `<h4 class="fc-h">Position ${i + 1}</h4>` + columnChart({ labels: rows.map((x) => x.n), series: [{ name: "Times drawn", color: C_MAIN, values: rows.map((x) => x.count) }],
            ref: { value: n / 10, label: "Average" }, tip: (j, _s, v) => `Position ${i + 1}, digit ${j}: drawn ${plural(v, "time")} (${pct(v / n)})` })).join("")
            + tableHtml(["Digit", ...pr.map((_, i) => `Position ${i + 1}`)], Array.from({ length: 10 }, (_, d) => [d, ...pr.map((rows) => rows[d].count)])) };
        case "d-sum": case "db-sum": return perDrawLine("Sum of the digits in each draw", sum, "sum");
        case "db-oe": return perDrawLine("Odd digits in each draw", (d) => d.filter((x) => x % 2).length, "odd digits");
        case "db-high": return perDrawLine("High digits (5–9) in each draw", (d) => d.filter((x) => x >= 5).length, "high digits");
        case "db-hot": {
          const t = pr.map((rows) => thresholds(rows));
          return perDrawLine("Most-drawn digits in each draw", (d) => d.filter((x, i) => pr[i][x].count >= t[i].hot).length, "digits among the most drawn in their position");
        }
        case "db-rep": return recentVsAll("Repeated digits: latest draws vs all", Array.from({ length: k }, (_, i) => k - i), (d) => new Set(d).size, (x) => (x === k ? "All different" : x === 1 ? "All same" : `${x} different`), "Draws with");
        case "db-root": return recentVsAll("Root sums: latest draws vs all", Array.from({ length: 10 }, (_, i) => i), (d) => digitalRoot(sum(d)), (x) => String(x), "Root sum");
        case "db-skips": {
          const sk = {};
          st.main.slice(0, r).forEach((d, j) => d.forEach((x, i) => {
            let m = j + 1;
            while (m < n && st.main[m][i] !== x) m++;
            const key2 = m < n ? String(m - j - 1) : "first";
            sk[key2] = (sk[key2] || 0) + 1;
          }));
          const keys = Object.keys(sk).sort((a, b) => (a === "first") - (b === "first") || Number(a) - Number(b));
          return { title: `Skips in the latest ${plural(r, "draw")}`, sub: `${sub} For each digit drawn: how many draws had passed since that digit came up in that position.`,
            html: columnChart({ labels: keys, series: [{ name: "Digits", color: C_MAIN, values: keys.map((x) => sk[x]) }], tip: (i, _s, v) => `${keys[i] === "first" ? "Not earlier in these draws" : `${keys[i]} draws skipped`}: ${plural(v, "digit")}` })
              + tableHtml(["Draws skipped", "Digits"], keys.map((x) => [x, sk[x]])) };
        }
        default: return { title: "", sub: "", html: "" };
      }
    };
    function render() {
      stats = cut(all, gold() ? win : 0);
      prow = positions(stats.main, game.digits);
      el.note.textContent = basis(stats, "");
      el.body.innerHTML = cardsHtml();
      if (el.bias) el.bias.innerHTML = biasHtml();
      if (el.smart) el.smart.innerHTML = smartHtml();
      if (el.test) el.test.innerHTML = testHtml();
      repaint();
    }
    function set(g) {
      game = g;
      all = g.stats && g.stats.main && g.stats.main.length ? g.stats : null;
      [el.bar, el.legend, el.cards, el.biasBox, el.smartBox, el.testBox].forEach((x) => x && (x.hidden = !all));
      if (!all) { stats = null; return; }
      if (el.windowSel) windowSelect(el.windowSel, all.main.length, tier, win);
      render();
    }
    if (el.windowSel) el.windowSel.addEventListener("change", () => windowChange(el, gold(), (w) => { win = w; if (all) render(); }));
    return {
      set, update: repaint, setTier(t) { tier = t || "free"; if (game) set(game); },
      // After a wheel is generated: test its lines on the same draws (Gold).
      lines(res, box) {
        if (!box || !stats) return;
        if (!gold()) { box.innerHTML = `<div class="stat-cards">${locked("Test these lines on past draws", "gold", "Line test")}</div>`; return; }
        const n = stats.main.length, isBox = !!(res.request && res.request.filters && res.request.filters.box);
        const prizes = game.prizes || {};
        const r = digitLineTest(res.lines, stats.main, prizes, isBox);
        const cost = res.lines.length * n * (game.price || 0);
        box.innerHTML = `<h4>Your ${plural(res.lines.length, "line")} (${isBox ? "box" : "straight"}) over the last ${plural(n, "draw")}</h4>
          <p>Cost: <b>${money(cost)}</b> · Prizes: <b>${money(r.total)}</b>${r.unknown ? ` plus ${plural(r.unknown, "win")} we don't have an amount for` : ""}.</p>
          <p>${isBox ? `Box wins: ${plural(r.boxed, "time")}${r.straight ? ` · exact-order wins on triples: ${plural(r.straight, "time")}` : ""}` : `Straight wins: ${plural(r.straight, "time")}`}.</p>
          <p class="fine">Prizes for a ${money(game.price || 1)} play from this game's prize table, without add-ons such as Fireball or Wild Ball.</p>`;
      },
    };
  }

  root.LLUNumberStats = { MIN_DRAWS, RECENT, freq, thresholds, balance, pastShares, bands, bandShares, sumRanges, pairs, splits, lastDigits, adjacent,
    companions, skips, positions, poolTest, lineTest, smartPick, digitalRoot, boxWays, digitPoolTest, digitLineTest, digitSmartPick, basis, poolStats, digitStats };
})(typeof window !== "undefined" ? window : globalThis);
