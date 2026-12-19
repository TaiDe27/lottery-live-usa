/* Lottery Live USA — shared wheel rules: guarantee classes, cost, minimum prize, and the Budget Wheel
 * Finder's option list. Used by wheels.js (builder) and budget-finder.js, and by the Node tests. */
(function (root) {
  "use strict";

  const money = (x) => "$" + x.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const comb = (n, k) => {
    if (k < 0 || k > n) return 0;
    let r = 1;
    for (let i = 1; i <= k; i++) r = (r * (n - k + i)) / i;
    return Math.round(r);
  };

  // Strong guarantees are recommended: every "t if t", plus the tiers that reach a real prize level.
  // Everything else goes in the "More guarantees" catalog.
  const STRONG = { 4: ["3-4"], 5: ["3-4", "4-5"], 6: ["4-6", "5-6"], 7: ["5-7", "6-7"], 8: ["6-7", "7-8"], 9: ["6-8", "7-9"], 10: ["6-9", "8-10"] };
  const isStrong = (k, g) => { const [t, m] = g.split("-").map(Number); return t === m || (STRONG[k] || []).includes(g); };

  // Lotto Max sells lines 4 for $6, so a wheel's cost rounds up to a whole set of 4.
  const costOf = (game, lines) => (game.priceRule === "lottomax" ? Math.ceil(lines / 4) * 6 : lines * game.price);
  const priceText = (game) => (game.priceRule === "lottomax" ? "$6 per 4 lines" : `${money(game.price)} per ${game.kind === "keno" ? "ticket" : "line"}`);

  // Prize for matching exactly t main numbers (no special ball). "$0" only when the game's prize
  // table exists and pays nothing for that match.
  const floorFor = (game, t) => game.floorText || (game.floors ? game.floors[t] || "$0" : "Prize table unavailable");

  // The API's line limits (backend/src/api/wheel.js): free 1,000, paid 5,000; full wheels use pools up to 40.
  const FREE_MAX_LINES = 1000;
  const PAID_MAX_LINES = 5000;
  const FULL_MAX_POOL = 40;
  // Pool size by tier (backend/src/api/wheel.js): over 20 numbers needs Platinum, which goes to 56 or the whole field.
  const POOL_GOLD_MAX = 20;
  const POOL_PLATINUM_MAX = 56;
  const poolAllowed = (game, v) => v <= POOL_PLATINUM_MAX || v === game.hi - game.lo + 1;

  /**
   * Every wheel for `game` whose total cost fits `budget`: abbreviated tables (counts[k][v][g] = lines)
   * and full wheels. Each option: { type, v, g, t, m, lines, cost, strong, floor, lock, pinned }.
   * lock: null (free), "gold" (full wheel over the free line limit) or "platinum" (abbreviated).
   */
  function finderOptions(game, counts, budget) {
    const k = game.k;
    const field = game.hi - game.lo + 1;
    const out = [];
    const tables = (counts && counts[String(k)]) || {};
    for (const [vs, gs] of Object.entries(tables)) {
      const v = Number(vs);
      if (v > field || !poolAllowed(game, v)) continue;
      for (const [g, lines] of Object.entries(gs)) {
        const [t, m] = g.split("-").map(Number);
        const cost = costOf(game, lines);
        if (cost > budget) continue;
        out.push({ type: "abbreviated", v, g, t, m, lines, cost, strong: isStrong(k, g), floor: floorFor(game, t), lock: "platinum", pinned: false });
      }
    }
    for (let v = k + 1; v <= Math.min(field, FULL_MAX_POOL); v++) {
      const lines = comb(v, k);
      if (lines > PAID_MAX_LINES) break;
      const cost = costOf(game, lines);
      if (cost > budget) break;
      out.push({ type: "full", v, g: `${k}-${k}`, t: k, m: k, lines, cost, strong: true, floor: floorFor(game, k),
        lock: v > POOL_GOLD_MAX ? "platinum" : lines > FREE_MAX_LINES ? "gold" : null, pinned: false });
    }
    // Recommendation, 5-number lotto games only, at this game's real price (the list above already dropped
    // anything over budget): "10 numbers, match 4 if 4" when it fits (the pool pick, about 51 lines), otherwise
    // "10 numbers, match 4 if 5" (best value, about 14 lines).
    if (k === 5 && game.kind !== "keno") {
      const find = (g) => out.find((o) => o.type === "abbreviated" && o.v === 10 && o.g === g && o.floor !== "$0");
      const pool = find("4-4");
      const value = find("4-5");
      if (pool) {
        pool.pinned = true;
        pool.pinLabel = "Recommended for pools";
        pool.pinNote = `Split ${pool.lines} lines among 4–5 people: about ${money(pool.cost / 5)}–${money(pool.cost / 4)} each.`;
      } else if (value) {
        value.pinned = true;
        value.pinLabel = "Best value";
      }
    }
    return out;
  }

  // Strength: strong before weak, then more guaranteed matches, then the easier condition (smaller m).
  const byStrength = (a, b) => (b.strong - a.strong) || (b.t - a.t) || (a.m - b.m) || (a.cost - b.cost) || (a.v - b.v);
  const SORTS = {
    strength: byStrength,
    cost: (a, b) => (a.cost - b.cost) || byStrength(a, b),
    pool: (a, b) => (a.v - b.v) || byStrength(a, b),
  };
  // The pinned option always comes first and full wheels last; the rest follow the chosen order.
  const sortOptions = (options, by) => [...options].sort((a, b) => (b.pinned - a.pinned) || ((a.type === "full") - (b.type === "full")) || (SORTS[by] || SORTS.strength)(a, b));

  // Price for a state: the national price unless that state's config sets its own (e.g. Idaho Powerball $3).
  const priceForState = (game, state) => {
    const sp = state && game.statePrices && game.statePrices[state];
    return sp && sp.price != null ? { price: sp.price, includes: sp.includes || null } : { price: game.price, includes: game.priceIncludes || null };
  };

  // Plain-English explanation of one finder option, shown when its row is opened. Says only what the
  // wheel promises; no claims either way about the odds of winning (site rule).
  function explainOption(game, o) {
    const keno = game.kind === "keno";
    const unit = keno ? "ticket" : "line";
    const n = (x, w) => `${x.toLocaleString("en-US")} ${w}${x === 1 ? "" : "s"}`;
    const drawn = keno ? "winning numbers" : game.special ? "main numbers drawn" : "numbers drawn";
    const cond = keno ? `at least ${o.m} of the ${drawn}` : o.m === game.k ? `all ${game.k} ${drawn}` : `at least ${o.m} of the ${game.k} ${drawn}`;
    const prize = o.floor === "$0" ? " (this game pays nothing for that match on its own)"
      : /^(Varies|Prize table)/.test(o.floor) ? ` (${o.floor.charAt(0).toLowerCase() + o.floor.slice(1)})`
      : ` — a prize of at least ${o.floor}`;
    const out = [`You choose ${o.v} numbers you like.`];
    if (o.type === "full") {
      out.push(`The wheel plays every possible ${game.k}-number ${unit} from them: ${n(o.lines, unit)}, ${money(o.cost)} in all.`);
      out.push(`If ${cond} are among your ${o.v} numbers, one of your ${unit}s has all ${o.t}${prize}.`);
      out.push(`If fewer land in your numbers, one of your ${unit}s still has every one that did.`);
    } else {
      const all = comb(o.v, game.k);
      out.push(`Playing every possible ${game.k}-number ${unit} from them would take ${n(all, unit)} (${money(costOf(game, all))}). This wheel uses just ${n(o.lines, unit)} (${money(o.cost)}), arranged so that:`);
      out.push(`If ${cond} are among your ${o.v} numbers, at least one ${unit} matches ${o.t} of them${prize}.`);
      out.push(`If fewer land in your numbers, nothing is guaranteed, though any ${unit} can still win on its own.`);
      if (!o.strong) out.push("This is a weak guarantee: it only promises a low prize level.");
    }
    if (game.special && !keno) out.push(`The ${game.specialName || "special ball"} isn't part of the wheel; matching it as well can raise the prize.`);
    return out;
  }

  root.LLUWheelRules = { money, comb, STRONG, isStrong, costOf, priceText, floorFor, finderOptions, sortOptions, priceForState, explainOption, poolAllowed, FREE_MAX_LINES, PAID_MAX_LINES, POOL_GOLD_MAX, POOL_PLATINUM_MAX };
})(typeof window !== "undefined" ? window : globalThis);
