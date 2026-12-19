/* Lottery Live USA — number stats on the wheel pages, from the stored draws (newest first):
 * hot / cold / draws-since-last-seen on the number grid, the pool's balance next to past draws, and
 * stats cards whose balls add themselves to the pool. Historical figures only, stated as facts. */
(function (root) {
  "use strict";
  const MIN_DRAWS = 30; // below this, the figures are labelled a rough guide
  const SHARE = 0.25; // at most a quarter of the grid is marked hot (or cold); ties are never split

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
  const byAgo = (a, b) => (b.ago === null ? 1e9 : b.ago) - (a.ago === null ? 1e9 : a.ago) || a.n - b.n;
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
  // Odd and low counts of a set of numbers.
  function balance(nums, lo, hi) {
    const lm = lowMax(lo, hi);
    const odd = nums.filter((n) => n % 2).length;
    const low = nums.filter((n) => n <= lm).length;
    return { odd, even: nums.length - odd, low, high: nums.length - low, lowMax: lm };
  }
  // Share of all drawn numbers that were odd / low, over every draw.
  function pastShares(draws, lo, hi) {
    const all = draws.flat();
    const b = balance(all, lo, hi);
    return { odd: all.length ? b.odd / all.length : 0, low: all.length ? b.low / all.length : 0 };
  }
  // Ten-number bands over lo..hi: [{from, to}].
  function bands(lo, hi) {
    const out = [];
    for (let f = lo; f <= hi; f = Math.floor(f / 10) * 10 + 10) out.push({ from: f, to: Math.min(hi, Math.floor(f / 10) * 10 + 9) });
    return out;
  }
  const bandShares = (nums, bs) => bs.map((b) => (nums.length ? nums.filter((n) => n >= b.from && n <= b.to).length / nums.length : 0));

  // Past draws grouped by the sum of their numbers into equal ranges, most common first.
  function sumRanges(draws, lo, hi, k) {
    if (!draws.length) return { ranges: [], min: 0, max: 0 };
    const sums = draws.map((d) => d.reduce((a, b) => a + b, 0));
    const span = k * (hi - lo);
    const width = Math.max(1, span <= 40 ? 3 : Math.round(span / 12 / 5) * 5 || 5);
    const counts = {};
    sums.forEach((s) => { const f = Math.floor(s / width) * width; counts[f] = (counts[f] || 0) + 1; });
    const ranges = Object.entries(counts).map(([f, c]) => ({ from: Number(f), to: Number(f) + width - 1, count: c }))
      .sort((a, b) => b.count - a.count || a.from - b.from);
    return { ranges, min: Math.min(...sums), max: Math.max(...sums) };
  }

  // Pairs of numbers drawn together most often: [{a, b, count}], only pairs seen at least twice.
  function pairs(draws, top) {
    const c = {};
    draws.forEach((d) => {
      const s = [...new Set(d)].sort((x, y) => x - y);
      for (let i = 0; i < s.length; i++) for (let j = i + 1; j < s.length; j++) { const key = s[i] * 100 + s[j]; c[key] = (c[key] || 0) + 1; }
    });
    return Object.entries(c).filter(([, n]) => n >= 2).sort((x, y) => y[1] - x[1] || x[0] - y[0]).slice(0, top)
      .map(([key, count]) => ({ a: Math.floor(key / 100), b: key % 100, count }));
  }

  // Digit games: freq rows per position (digits 0-9).
  const positions = (draws, digits) => Array.from({ length: digits }, (_, p) => freq(draws.map((d) => [d[p]]), 0, 9));

  const pct = (x) => Math.round(x * 100) + "%";
  const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
  const basis = (stats, source) => {
    const n = stats.main.length;
    return `Based on the last ${plural(n, `${source ? source + " " : ""}draw`)}, through ${stats.through}.` +
      (n < MIN_DRAWS ? ` Only ${plural(n, "draw")} so far, so treat these figures as a rough guide.` : "");
  };
  const LEGEND = {
    hot: (n) => `Number under each ball: times drawn in the last ${plural(n, "draw")}. Red dot: among the most drawn.`,
    cold: (n) => `Number under each ball: times drawn in the last ${plural(n, "draw")}. Blue dot: among the least drawn.`,
    seen: (n) => `Number under each ball: draws since it last came up (0 = the latest draw, – = not in the last ${plural(n, "draw")}).`,
  };

  // Put the hot / cold / last-seen marks on a grid of .pool-n buttons.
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
      if (mode === "hot" && r.count >= t.hot) b.classList.add("heat-hot");
      if (mode === "cold" && r.count <= t.cold) b.classList.add("heat-cold");
      const sub = document.createElement("small");
      sub.className = "heat-sub";
      sub.textContent = mode === "seen" ? (r.ago === null ? "–" : r.ago) : r.count;
      b.append(sub);
    });
  }

  const ball = (n, attrs, extra) => `<button type="button" class="pool-n mini" ${attrs}>${n}</button>${extra || ""}`;
  const card = (title, body) => `<div class="stat-card"><h4>${title}</h4>${body}</div>`;
  const list = (rows, attr, label) => `<div class="stat-balls">${rows.map((r) => `<span class="stat-ball">${ball(r.n, `${attr}="${r.n}"`)}<small>${label(r)}</small></span>`).join("")}</div>`;
  const agoText = (r, n) => (r.ago === null ? `not in ${n}` : r.ago === 0 ? "latest" : `${r.ago} ago`);

  // Mode switch shared by both pages.
  function modeSwitch(bar, onMode) {
    bar.querySelectorAll("[data-heat]").forEach((b) => b.addEventListener("click", () => {
      bar.querySelectorAll("[data-heat]").forEach((x) => x.classList.toggle("on", x === b));
      onMode(b.dataset.heat);
    }));
  }

  /**
   * Lotto and Keno: stats for one pool grid (plus the special-ball grid).
   * el: {bar, note, legend, balance, cards, body, source?}; opts: {poolGrid, specialGrid, onChange, sources?}
   */
  function poolStats(el, opts) {
    let mode = "off", stats = null, game = null, rows = [], srows = [], sourceName = "";
    const selectedNums = () => [...opts.poolGrid.querySelectorAll(".pool-n.on")].map((b) => Number(b.dataset.n));
    const toggleIn = (grid, n) => {
      const b = grid && grid.querySelector(`.pool-n[data-n="${n}"]`);
      if (b) b.classList.add("on");
      return b;
    };

    const renderBalance = () => {
      const nums = selectedNums();
      if (!nums.length) { el.balance.innerHTML = `<p class="fine">Pick numbers to see how your selection is spread.</p>`; return; }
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

    const renderCards = () => {
      const n = stats.main.length;
      const sums = sumRanges(stats.main, game.lo, game.hi, game.kind === "keno" ? stats.main[0].length : game.k);
      const pr = pairs(stats.main, 6);
      const cards = [
        card("Most drawn", list([...rows].sort(byHot).slice(0, 8), "data-add", (r) => plural(r.count, "time"))),
        card("Least drawn", list([...rows].sort(byCold).slice(0, 8), "data-add", (r) => plural(r.count, "time"))),
        card("Longest since drawn", list([...rows].sort(byAgo).slice(0, 8), "data-add", (r) => agoText(r, n))),
        card("Sum of the numbers drawn", `<p>Past draws added up to between <b>${sums.min}</b> and <b>${sums.max}</b>. Most common ranges:</p>
          <ul class="stat-ul">${sums.ranges.slice(0, 3).map((r) => `<li>${r.from}–${r.to}: ${plural(r.count, "draw")}</li>`).join("")}</ul>`),
        card("Numbers drawn together", pr.length
          ? `<div class="stat-pairs">${pr.map((p) => `<span class="stat-ball">${ball(p.a, `data-add="${p.a}"`)}${ball(p.b, `data-add="${p.b}"`)}<small>${plural(p.count, "time")}</small></span>`).join("")}</div>`
          : `<p class="fine">No pair has come up together more than once yet.</p>`),
      ];
      if (srows.length) {
        const name = game.specialName || "Special ball";
        cards.push(card(`${name}: most drawn`, list([...srows].sort(byHot).slice(0, 6), "data-add-special", (r) => plural(r.count, "time"))));
        cards.push(card(`${name}: longest since drawn`, list([...srows].sort(byAgo).slice(0, 6), "data-add-special", (r) => agoText(r, n))));
      }
      el.body.innerHTML = `<p class="fine">Tap a ball to add it to your numbers.</p><div class="stat-cards">${cards.join("")}</div>`;
      markCards();
    };
    const markCards = () => {
      const on = new Set(selectedNums());
      const son = new Set(opts.specialGrid ? [...opts.specialGrid.querySelectorAll(".pool-n.on")].map((b) => Number(b.dataset.n)) : []);
      el.body.querySelectorAll("[data-add]").forEach((b) => b.classList.toggle("on", on.has(Number(b.dataset.add))));
      el.body.querySelectorAll("[data-add-special]").forEach((b) => b.classList.toggle("on", son.has(Number(b.dataset.addSpecial))));
    };
    el.body.addEventListener("click", (e) => {
      const b = e.target.closest("[data-add],[data-add-special]");
      if (!b) return;
      if (b.dataset.add) toggleIn(opts.poolGrid, b.dataset.add); else toggleIn(opts.specialGrid, b.dataset.addSpecial);
      opts.onChange && opts.onChange();
      markCards();
    });

    const repaint = () => {
      if (!stats) return;
      paint(opts.poolGrid, rows, mode);
      if (opts.specialGrid) paint(opts.specialGrid, srows, mode);
      el.legend.textContent = mode === "off" ? "" : LEGEND[mode](stats.main.length);
      el.legend.hidden = mode === "off";
    };
    modeSwitch(el.bar, (m) => { mode = m; repaint(); });

    const show = (on) => { [el.bar, el.balance, el.cards].forEach((x) => (x.hidden = !on)); };
    function set(g) {
      game = g;
      stats = g.kind === "keno" && opts.sources ? (opts.sources.find((s) => s.id === el.source.value) || opts.sources[0] || {}).stats : g.stats;
      sourceName = g.kind === "keno" && opts.sources ? (opts.sources.find((s) => s.id === el.source.value) || opts.sources[0] || {}).name : "";
      if (!stats || !stats.main || !stats.main.length) { stats = null; show(false); return; }
      rows = freq(stats.main, g.lo, g.hi);
      srows = g.special && stats.special && stats.special.some((s) => s.length) ? freq(stats.special, g.special[0], g.special[1]) : [];
      el.note.textContent = basis(stats, sourceName);
      show(true);
      renderCards();
      renderBalance();
      repaint();
    }
    if (el.source && opts.sources) {
      el.source.innerHTML = opts.sources.map((s) => `<option value="${s.id}">${s.name} (${plural(s.stats.main.length, "draw")})</option>`).join("");
      el.source.addEventListener("change", () => game && set(game));
    }
    return {
      set,
      // After the pool changes: rebuilt grids lose their marks, and the balance and cards follow the pool.
      update() { if (!stats) return; repaint(); renderBalance(); markCards(); },
    };
  }

  /** Pick 2-5: per-position marks and cards. el: {bar, note, legend, cards, body}; opts: {posBox} */
  function digitStats(el, opts) {
    let mode = "off", stats = null, prow = [];
    const grids = () => [...opts.posBox.querySelectorAll(".pos-row .pool")];
    const repaint = () => {
      if (!stats) return;
      grids().forEach((g, i) => prow[i] && paint(g, prow[i], mode));
      el.legend.textContent = mode === "off" ? "" : LEGEND[mode](stats.main.length).replace("each ball", "each digit");
      el.legend.hidden = mode === "off";
    };
    modeSwitch(el.bar, (m) => { mode = m; repaint(); });
    el.body.addEventListener("click", (e) => {
      const b = e.target.closest("[data-pos]");
      if (!b) return;
      const g = grids()[Number(b.dataset.pos)];
      const t = g && g.querySelector(`.pool-n[data-n="${b.dataset.add}"]`);
      if (t) t.classList.add("on");
      b.classList.add("on");
    });
    function set(game) {
      stats = game.stats && game.stats.main && game.stats.main.length ? game.stats : null;
      [el.bar, el.cards].forEach((x) => (x.hidden = !stats));
      if (!stats) return;
      const n = stats.main.length;
      prow = positions(stats.main, game.digits);
      el.note.textContent = basis(stats, "");
      const sums = sumRanges(stats.main, 0, 9, game.digits);
      const cell = (rows, i, label) => `<div class="stat-balls">${rows.map((r) => `<span class="stat-ball">${ball(r.n, `data-pos="${i}" data-add="${r.n}"`)}<small>${label(r)}</small></span>`).join("")}</div>`;
      const cards = prow.map((rows, i) => card(`Position ${i + 1}`,
        `<h5>Most drawn</h5>${cell([...rows].sort(byHot).slice(0, 3), i, (r) => plural(r.count, "time"))}
         <h5>Least drawn</h5>${cell([...rows].sort(byCold).slice(0, 3), i, (r) => plural(r.count, "time"))}
         <h5>Longest since drawn</h5>${cell([...rows].sort(byAgo).slice(0, 3), i, (r) => agoText(r, n))}`));
      cards.push(card("Sum of the digits drawn", `<p>Past draws added up to between <b>${sums.min}</b> and <b>${sums.max}</b>. Most common ranges:</p>
        <ul class="stat-ul">${sums.ranges.slice(0, 3).map((r) => `<li>${r.from}–${r.to}: ${plural(r.count, "draw")}</li>`).join("")}</ul>`));
      el.body.innerHTML = `<p class="fine">Tap a digit to add it to that position.</p><div class="stat-cards">${cards.join("")}</div>`;
      repaint();
    }
    return { set, update: repaint };
  }

  root.LLUNumberStats = { MIN_DRAWS, freq, thresholds, balance, pastShares, bands, bandShares, sumRanges, pairs, positions, basis, poolStats, digitStats };
})(typeof window !== "undefined" ? window : globalThis);
