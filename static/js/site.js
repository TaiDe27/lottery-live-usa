/* Lottery Live USA — countdowns, number checker and quick pick generator.
 * Matching and quick-pick rules mirror the iOS app's NumberMatchingService / QuickPickGenerator. */
(function () {
  "use strict";

  // Header dropdowns (<details>): a click anywhere outside an open menu closes it, and opening one closes the others.
  if (typeof document !== "undefined") document.addEventListener("click", (e) => {
    document.querySelectorAll("details.states-menu[open]").forEach((d) => {
      if (!d.contains(e.target)) d.removeAttribute("open");
    });
  });

  const $ = (sel, root) => (root || document).querySelector(sel);
  const el = (tag, attrs, children) => {
    const node = document.createElement(tag);
    Object.entries(attrs || {}).forEach(([k, v]) => {
      if (k === "class") node.className = v;
      else if (k === "text") node.textContent = v;
      else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
      else node.setAttribute(k, v);
    });
    (children || []).forEach((c) => node.append(c));
    return node;
  };
  const money = (v) => {
    if (v == null) return null;
    if (v >= 1e9) return "$" + +(v / 1e9).toFixed(2) + " Billion";
    if (v >= 1e6) return "$" + +(v / 1e6).toFixed(2) + " Million";
    return "$" + v.toLocaleString("en-US", { maximumFractionDigits: 2 });
  };

  // MARK: - Countdown

  function initCountdowns() {
    document.querySelectorAll(".countdown").forEach((box) => {
      const draws = JSON.parse(box.dataset.draws || "[]");
      const when = $(".cd-when", box);
      const units = { d: $('[data-u="d"]', box), h: $('[data-u="h"]', box), m: $('[data-u="m"]', box), s: $('[data-u="s"]', box) };
      const fmt = new Intl.DateTimeFormat("en-US", { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short" });
      let shown = null;
      const tick = () => {
        const now = Date.now();
        const next = draws.find((t) => t > now);
        if (!next) { when.textContent = "Drawing in progress — results soon"; return; }
        if (shown !== next) { when.textContent = fmt.format(new Date(next)); shown = next; }
        let s = Math.floor((next - now) / 1000);
        const d = Math.floor(s / 86400); s -= d * 86400;
        const h = Math.floor(s / 3600); s -= h * 3600;
        const m = Math.floor(s / 60); s -= m * 60;
        units.d.textContent = String(d).padStart(2, "0");
        units.h.textContent = String(h).padStart(2, "0");
        units.m.textContent = String(m).padStart(2, "0");
        units.s.textContent = String(s).padStart(2, "0");
      };
      tick();
      setInterval(tick, 1000);
    });
  }

  // MARK: - Game data

  function gameData(node) {
    const script = document.getElementById(node.dataset.game);
    return script ? JSON.parse(script.textContent) : null;
  }

  const hasSpecial = (g) => !!(g.pick && g.pick.specialCount > 0 && g.pick.specialRangeLower != null) && g.id !== "il-lotto";
  const tierFor = (g, key) => g.payout.find((t) => t.k === key) || null;

  // MARK: - Matching (port of NumberMatchingService)

  function distinctPermutations(digits) {
    const f = (n) => (n <= 1 ? 1 : n * f(n - 1));
    const counts = {};
    digits.forEach((d) => (counts[d] = (counts[d] || 0) + 1));
    return f(digits.length) / Object.values(counts).reduce((acc, c) => acc * f(c), 1);
  }

  function positionalKey(picked, drawn, straightKey, boxKeys) {
    if (picked.length !== drawn.length) return null;
    if (picked.every((v, i) => v === drawn[i])) return straightKey || null;
    const a = [...picked].sort((x, y) => x - y), b = [...drawn].sort((x, y) => x - y);
    if (a.every((v, i) => v === b[i])) {
      const ways = distinctPermutations(drawn);
      return ways <= 1 ? straightKey || null : (boxKeys || {})[String(ways)] || null;
    }
    return null;
  }

  function prizeFor(g, tier, draw, opts) {
    if (!tier) return null;
    if (tier.j) return draw.j != null ? draw.j : "Jackpot";
    if (opts.multiplier && g.hasMultiplier && draw.x) {
      if (tier.m && tier.m[String(draw.x)] != null) return tier.m[String(draw.x)];
      return tier.p != null ? tier.p * draw.x : null;
    }
    return tier.p;
  }

  function match(g, entry, draw, opts) {
    const rule = g.matchRule || {};
    const result = (matches, tier, extra) => Object.assign({ matches, tier, label: tier ? tier.l : null, prize: prizeFor(g, tier, draw, opts) }, extra || {});
    switch (g.kind) {
      case "positionalDigits": {
        const key = positionalKey(entry.main, draw.m, rule.straightTierKey, rule.boxTierKeysByWayCount);
        return result(key ? draw.m.length : 0, key ? tierFor(g, key) : null, { won: !!key });
      }
      case "positionalDigitsWithAddOn": {
        let key = positionalKey(entry.main, draw.m, rule.straightTierKey, rule.boxTierKeysByWayCount);
        if (key) return result(draw.m.length, tierFor(g, key), { won: true });
        if (opts.addOn && draw.a != null) {
          for (let i = 0; i < draw.m.length; i++) {
            const alt = draw.m.slice(); alt[i] = draw.a;
            key = positionalKey(entry.main, alt, rule.addOnStraightTierKey, rule.addOnBoxTierKeysByWayCount);
            if (key) return result(draw.m.length, tierFor(g, key), { won: true, viaAddOn: true });
          }
        }
        return result(0, null, { won: false });
      }
      case "membershipPick": {
        const hit = draw.m.length && entry.main.includes(draw.m[0]);
        return { matches: hit ? 1 : 0, won: !!hit, tier: null, label: hit ? "Matched — prize depends on the amount printed on your ticket" : null, prize: null };
      }
      case "bullseyeMatch": {
        const drawn = new Set(draw.m);
        const matched = [...new Set(entry.main.filter((n) => drawn.has(n)))];
        const bull = draw.b != null && matched.includes(draw.b);
        const total = g.pick ? g.pick.mainCount : draw.m.length;
        const key = matched.length === total ? String(matched.length) : matched.length + (bull ? "b" : "");
        const tier = tierFor(g, key);
        return result(matched.length, tier, { won: !!tier, special: bull });
      }
      default: {
        const drawn = new Set(draw.m);
        const m = entry.main.filter((n) => drawn.has(n)).length;
        const sp = hasSpecial(g);
        const sMatched = sp && entry.special.some((n) => draw.s.includes(n));
        const key = sp ? `${m}+${sMatched ? 1 : 0}` : String(m);
        const tier = tierFor(g, key);
        return result(m, tier, { won: !!tier, special: sMatched });
      }
    }
  }

  // MARK: - Number inputs

  function numberInputs(count, lo, hi, cls) {
    return Array.from({ length: count }, () => el("input", { type: "number", inputmode: "numeric", min: lo, max: hi, class: "num-in " + (cls || "") }));
  }

  function poolPicker(lo, hi) {
    const wrap = el("div", { class: "pool" });
    for (let n = lo; n <= hi; n++) {
      wrap.append(el("button", { type: "button", class: "pool-n", text: String(n), "data-n": n, onclick: (e) => e.currentTarget.classList.toggle("on") }));
    }
    return wrap;
  }

  function readInputs(inputs) {
    return inputs.map((i) => (i.value === "" ? NaN : Number(i.value)));
  }

  // MARK: - Shareable checks: "#n=4-12-33-41-60&s=7&x=1&a=1&d=<draw label>" on a game page.
  // A fragment, so search engines never see one URL per ticket. Every value is checked against the game's own
  // rules and draw list before use; nothing from the link is ever written into the page as HTML.

  const SHARE_KEYS = ["n", "s", "x", "a", "d"];

  function readShared(g, hash) {
    const raw = String(hash == null ? location.hash : hash).replace(/^#/, "");
    if (!/^n=/.test(raw) || raw.length > 400) return null;
    const q = new URLSearchParams(raw);
    if ([...q.keys()].some((k) => !SHARE_KEYS.includes(k))) return null;
    const p = g.pick;
    const nums = (text, count, lo, hi, exact) => {
      if (text == null || text === "") return count === 0 ? [] : null;
      const parts = text.split("-");
      if (!parts.every((t) => /^\d{1,3}$/.test(t))) return null;
      const list = parts.map(Number);
      if (exact ? list.length !== count : list.length < 1 || list.length > count) return null;
      return list.every((n) => n >= lo && n <= hi) ? list : null;
    };
    const membership = g.kind === "membershipPick";
    const main = nums(q.get("n"), membership ? p.mainRangeUpper - p.mainRangeLower + 1 : p.mainCount, p.mainRangeLower, p.mainRangeUpper, !membership);
    const specialCount = hasSpecial(g) && g.kind === "combinationMatch" ? p.specialCount : 0;
    const special = nums(q.get("s"), specialCount, p.specialRangeLower, p.specialRangeUpper, true);
    if (!main || !special) return null;
    const drawIndex = q.has("d") ? g.draws.findIndex((d) => d.t === q.get("d")) : -1;
    return { main, special, multiplier: q.get("x") === "1", addOn: q.get("a") === "1", draw: drawIndex >= 0 ? String(drawIndex) : "all" };
  }

  function shareLink(entry, opts, drawLabel) {
    const q = new URLSearchParams();
    q.set("n", entry.main.join("-"));
    if (entry.special.length) q.set("s", entry.special.join("-"));
    if (opts.multiplier) q.set("x", "1");
    if (opts.addOn) q.set("a", "1");
    if (drawLabel) q.set("d", drawLabel);
    return location.origin + location.pathname + "#" + q.toString();
  }

  function shareButton(url) {
    const status = el("span", { class: "share-status", role: "status" });
    const button = el("button", { type: "button", class: "btn btn-light", text: "Share these results", onclick: async () => {
      if (navigator.share) {
        try { await navigator.share({ title: document.title, url }); return; } catch (e) { if (e && e.name === "AbortError") return; }
      }
      try { await navigator.clipboard.writeText(url); status.textContent = "Link copied."; }
      catch (e) { window.prompt("Copy this link:", url); }
    } });
    return el("div", { class: "share-row" }, [button, status]);
  }

  function initChecker(node) {
    const g = gameData(node);
    if (!g || !g.pick) return;
    const p = g.pick;
    const digits = p.mainMustBeUnique === false;
    let mainInputs = [], specialInputs = [], pool = null;
    const form = el("form", { class: "checker-form" });

    if (g.kind === "membershipPick") {
      pool = poolPicker(p.mainRangeLower, p.mainRangeUpper);
      form.append(el("div", { class: "in-label", text: "Tap the numbers you played" }), pool);
    } else {
      mainInputs = numberInputs(p.mainCount, p.mainRangeLower, p.mainRangeUpper, digits ? "digit" : "");
      form.append(el("div", { class: "in-label", text: digits ? `Your ${p.mainCount} digits, in order` : `Your ${p.mainCount} numbers (${p.mainRangeLower}–${p.mainRangeUpper})` }), el("div", { class: "in-row" }, mainInputs));
      if (hasSpecial(g) && g.kind === "combinationMatch") {
        specialInputs = numberInputs(p.specialCount, p.specialRangeLower, p.specialRangeUpper, "special " + (g.specialColor || "red"));
        form.append(el("div", { class: "in-label", text: `${p.specialName || "Bonus ball"} (${p.specialRangeLower}–${p.specialRangeUpper})` }), el("div", { class: "in-row" }, specialInputs));
      }
    }
    const options = el("div", { class: "in-options" });
    let multiplierBox = null, addOnBox = null;
    if (g.hasMultiplier && g.kind === "combinationMatch") {
      multiplierBox = el("input", { type: "checkbox" });
      options.append(el("label", {}, [multiplierBox, ` I added ${g.multiplierLabel || "the multiplier"}`]));
    }
    if (g.kind === "positionalDigitsWithAddOn") {
      addOnBox = el("input", { type: "checkbox" });
      options.append(el("label", {}, [addOnBox, " I bought the add-on (Fireball / Wild Ball / Superball)"]));
    }
    const drawSelect = el("select", { class: "draw-select" }, [el("option", { value: "all", text: `All ${g.draws.length} draws` })].concat(
      g.draws.map((d, i) => el("option", { value: String(i), text: d.t }))));
    options.append(el("label", {}, ["Compare with ", drawSelect]));
    const error = el("div", { class: "in-error" });
    const out = el("div", { class: "check-out" });
    form.append(options, el("button", { type: "submit", class: "btn", text: "Check my numbers" }), error);
    node.append(form, out);

    form.addEventListener("submit", (e) => {
      e.preventDefault();
      error.textContent = "";
      out.innerHTML = "";
      const main = pool ? [...pool.querySelectorAll(".on")].map((b) => Number(b.dataset.n)) : readInputs(mainInputs);
      const special = readInputs(specialInputs);
      const inRange = (n, lo, hi) => Number.isInteger(n) && n >= lo && n <= hi;
      if (!main.length) return (error.textContent = "Pick at least one number.");
      if (!main.every((n) => inRange(n, p.mainRangeLower, p.mainRangeUpper)) || !special.every((n) => inRange(n, p.specialRangeLower, p.specialRangeUpper)))
        return (error.textContent = "Fill in every box with a number in the allowed range.");
      if (!digits && !pool && new Set(main).size !== main.length) return (error.textContent = "Each number can only be used once.");

      const opts = { multiplier: multiplierBox && multiplierBox.checked, addOn: addOnBox && addOnBox.checked };
      const entry = { main, special };
      const draws = drawSelect.value === "all" ? g.draws : [g.draws[Number(drawSelect.value)]];
      const rows = draws.map((d) => ({ d, r: match(g, entry, d, opts) }));
      const wins = rows.filter((x) => x.r.won);
      const summary = el("div", { class: "check-summary " + (wins.length ? "win" : "lose") });
      summary.textContent = wins.length
        ? `${wins.length === 1 ? "1 winning draw" : wins.length + " winning draws"} out of ${draws.length} checked.`
        : `No prize in the ${draws.length === 1 ? "selected draw" : draws.length + " draws checked"}.`;
      out.append(summary);
      const shown = rows.filter((x) => x.r.won || (g.kind === "combinationMatch" && x.r.matches > 0) || draws.length === 1);
      if (shown.length) {
        const table = el("table", { class: "results-table" }, [el("thead", {}, [el("tr", {}, ["Date", "Winning numbers", "Matched", "Prize"].map((h) => el("th", { text: h })))])]);
        const body = el("tbody");
        shown.slice(0, 100).forEach(({ d, r }) => {
          const balls = el("div", { class: "balls sm" });
          const mainSet = new Set(main);
          const ballFor = (n, special) => el("span", { class: "ball" + (special ? " special " + (g.specialColor || "red") : "") + ((special ? special_.has(n) : mainSet.has(n)) && g.kind === "combinationMatch" ? " hit" : ""), text: String(n) });
          const special_ = new Set(special);
          const specials = d.s.map((n) => ballFor(n, true));
          if (g.specialFirst) specials.forEach((b) => balls.append(b));
          d.m.forEach((n) => balls.append(ballFor(n, false)));
          if (!g.specialFirst) specials.forEach((b) => balls.append(b));
          const matched = g.kind === "combinationMatch" ? `${r.matches}${hasSpecial(g) ? (r.special ? " + " + (p.specialName || "bonus") : "") : ""}` : r.won ? "Yes" : "—";
          const prize = r.won ? (typeof r.prize === "number" ? money(r.prize) : r.prize || r.label || "Winner") : "—";
          body.append(el("tr", { class: r.won ? "win-row" : "" }, [el("td", { text: d.t }), el("td", {}, [balls]), el("td", { text: matched }), el("td", { text: r.won && r.label && typeof r.prize === "number" ? `${prize} (${r.label})` : prize })]));
        });
        table.append(body);
        out.append(table);
      }
      out.append(el("p", { class: "fine", text: "Unofficial check. Always confirm with a lottery retailer or your state lottery before claiming or throwing away a ticket." }));
      if (shareable) {
        const url = shareLink(entry, opts, drawSelect.value === "all" ? null : g.draws[Number(drawSelect.value)].t);
        history.replaceState(null, "", url);
        out.append(shareButton(url));
      }
    });

    // Only the game page's own checker: the ad landing page already uses the fragment for its game tabs.
    const shareable = node.dataset.game === "game-data";
    const shared = shareable ? readShared(g) : null;
    if (shared) {
      if (pool) pool.querySelectorAll(".pool-n").forEach((b) => b.classList.toggle("on", shared.main.includes(Number(b.dataset.n))));
      else shared.main.forEach((n, i) => (mainInputs[i].value = String(n)));
      shared.special.forEach((n, i) => (specialInputs[i].value = String(n)));
      if (multiplierBox) multiplierBox.checked = shared.multiplier;
      if (addOnBox) addOnBox.checked = shared.addOn;
      drawSelect.value = shared.draw;
      form.requestSubmit();
      node.scrollIntoView({ block: "start" });
    }
  }

  // MARK: - Quick pick (port of QuickPickGenerator)

  const randInt = (lo, hi) => {
    const span = hi - lo + 1;
    const buf = new Uint32Array(1);
    const limit = Math.floor(0x100000000 / span) * span;
    let x;
    do { crypto.getRandomValues(buf); x = buf[0]; } while (x >= limit);
    return lo + (x % span);
  };
  const sample = (lo, hi, count) => {
    const pool = []; for (let n = lo; n <= hi; n++) pool.push(n);
    for (let i = 0; i < Math.min(count, pool.length - 1); i++) { const j = randInt(i, pool.length - 1); [pool[i], pool[j]] = [pool[j], pool[i]]; }
    return pool.slice(0, count);
  };

  function quickPick(g) {
    const p = g.pick;
    let main;
    if (g.kind === "membershipPick") main = sample(p.mainRangeLower, p.mainRangeUpper, randInt(1, 5)).sort((a, b) => a - b);
    else if (g.kind === "horseRacePick") main = sample(p.mainRangeLower, p.mainRangeUpper, p.mainCount);
    else if (p.mainMustBeUnique === false) main = Array.from({ length: p.mainCount }, () => randInt(p.mainRangeLower, p.mainRangeUpper));
    else main = sample(p.mainRangeLower, p.mainRangeUpper, p.mainCount).sort((a, b) => a - b);
    const special = p.specialCount > 0 && p.specialRangeLower != null ? sample(p.specialRangeLower, p.specialRangeUpper, p.specialCount).sort((a, b) => a - b) : [];
    return { main, special };
  }

  function initQuickPick(node) {
    const g = gameData(node);
    if (!g || !g.pick) return;
    const lines = el("select", {}, [1, 2, 3, 5, 10].map((n) => el("option", { value: n, text: n + (n === 1 ? " line" : " lines") })));
    const out = el("div", { class: "qp-out" });
    const generate = () => {
      out.innerHTML = "";
      for (let i = 0; i < Number(lines.value); i++) {
        const pick = quickPick(g);
        const row = el("div", { class: "balls" });
        const specials = pick.special.map((n) => el("span", { class: "ball special " + (g.specialColor || "red"), text: String(n) }));
        if (g.specialFirst) specials.forEach((b) => row.append(b));
        pick.main.forEach((n) => row.append(el("span", { class: "ball", text: String(n) })));
        if (!g.specialFirst) specials.forEach((b) => row.append(b));
        out.append(row);
      }
    };
    node.append(el("div", { class: "qp-controls" }, [lines, el("button", { type: "button", class: "btn", text: "Generate numbers", onclick: generate })]), out);
    generate();
  }

  // MARK: - Page tools: sortable tables, history search, odds calculator

  function initSortable(table) {
    const head = table.tHead && table.tHead.rows[0];
    if (!head) return;
    Array.from(head.cells).forEach((th, col) => {
      th.classList.add("sort-th");
      th.setAttribute("title", "Sort");
      let asc = false;
      th.addEventListener("click", () => {
        asc = !asc;
        const body = table.tBodies[0];
        const key = (tr) => {
          const td = tr.cells[col];
          const raw = td ? (td.dataset.sort != null ? td.dataset.sort : td.textContent) : "";
          const n = parseFloat(String(raw).replace(/[$,%×+]|1 in /g, "").replace("−", "-"));
          return isNaN(n) ? String(raw).trim().toLowerCase() : n;
        };
        Array.from(body.rows)
          .sort((a, b) => { const x = key(a), y = key(b); return (x > y ? 1 : x < y ? -1 : 0) * (asc ? 1 : -1); })
          .forEach((tr) => body.append(tr));
      });
    });
  }

  function initHistorySearch(node) {
    const table = document.getElementById(node.dataset.table);
    if (!table) return;
    const input = el("input", { type: "text", inputmode: "numeric", placeholder: "e.g. 7 23", "aria-label": "Numbers to find" });
    const out = el("p", { class: "fine" });
    const run = () => {
      const want = (input.value.match(/\d+/g) || []).map(Number);
      let hits = 0;
      Array.from(table.tBodies[0].rows).forEach((tr) => {
        const have = (tr.dataset.n || "").split(" ").map(Number);
        const hit = want.length > 0 && want.every((n) => have.includes(n));
        tr.classList.toggle("win-row", hit);
        if (hit) hits++;
      });
      out.textContent = want.length ? `${hits} of ${table.tBodies[0].rows.length} draws contain ${want.join(", ")}.` : "";
    };
    input.addEventListener("input", run);
    node.append(el("div", { class: "qp-controls" }, [input]), out);
  }

  function initOddsCalc(node) {
    const pTop = parseFloat(node.dataset.top), pAny = parseFloat(node.dataset.any), price = parseFloat(node.dataset.price);
    if (!(pTop > 0)) return;
    const plays = el("input", { type: "number", min: "1", value: "1", "aria-label": "Plays per drawing" });
    const draws = el("input", { type: "number", min: "1", value: "104", "aria-label": "Number of drawings" });
    const out = el("ul", { class: "facts" });
    const oneIn = (p) => (p >= 0.5 ? (p * 100).toFixed(1) + "%" : "1 in " + Math.round(1 / p).toLocaleString("en-US"));
    const run = () => {
      const t = Math.max(1, Math.floor(+plays.value || 1)), d = Math.max(1, Math.floor(+draws.value || 1));
      const n = t * d;
      const top = 1 - Math.pow(1 - pTop, n);
      const items = [`${node.dataset.topLabel} at least once: ${oneIn(top)}`];
      if (pAny > 0) {
        const any = 1 - Math.pow(1 - pAny, n);
        items.push(`At least one prize of any listed tier: ${oneIn(any)}`);
        items.push(`Average number of winning plays: ${(n * pAny).toLocaleString("en-US", { maximumFractionDigits: 1 })}`);
      }
      if (price > 0) items.push(`Total spent: $${(n * price).toLocaleString("en-US", { maximumFractionDigits: 2 })}`);
      out.innerHTML = "";
      items.forEach((txt) => out.append(el("li", { text: txt })));
    };
    [plays, draws].forEach((i) => i.addEventListener("input", run));
    node.append(el("div", { class: "qp-controls" }, [el("label", { text: "Plays per drawing " }, [plays]), el("label", { text: " Drawings " }, [draws])]), out,
      el("p", { class: "fine", text: "Assumes a different play each time; every drawing is counted separately." }));
    run();
  }

  window.LottoLive = { match, quickPick, readShared };

  if (typeof document === "undefined") return;
  document.addEventListener("DOMContentLoaded", () => {
    initCountdowns();
    document.querySelectorAll(".checker").forEach(initChecker);
    document.querySelectorAll(".quickpick").forEach(initQuickPick);
    document.querySelectorAll("table.sortable").forEach(initSortable);
    document.querySelectorAll(".hist-search").forEach(initHistorySearch);
    document.querySelectorAll(".odds-calc").forEach(initOddsCalc);
  });
})();
