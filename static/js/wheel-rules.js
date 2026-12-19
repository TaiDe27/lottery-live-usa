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
    // Best value, for every budget (the list above already dropped anything over it): among strong
    // guarantees with a prize, the highest guaranteed match, then the most numbers covered, then the lowest cost.
    const best = out.filter((o) => o.type === "abbreviated" && o.strong && o.floor !== "$0")
      .sort((a, b) => b.t - a.t || b.v - a.v || a.cost - b.cost)[0];
    if (best) {
      best.pinned = true;
      best.pinRank = 2;
      best.pinLabel = "Best value";
    }
    // 5-number lotto games: "10 numbers, match 4 if 4" (about 51 lines) also comes next when it fits, as the pool pick.
    const pool = k === 5 && game.kind !== "keno" && out.find((o) => o.type === "abbreviated" && o.v === 10 && o.g === "4-4" && o.floor !== "$0");
    if (pool && pool !== best) {
      pool.pinRank = 1;
      pool.pinLabel = "Good for pools";
      pool.pinNote = `Split ${pool.lines} lines among 4–5 people: about ${money(pool.cost / 5)}–${money(pool.cost / 4)} each.`;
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
  const sortOptions = (options, by) => [...options].sort((a, b) => ((b.pinRank || 0) - (a.pinRank || 0)) || ((a.type === "full") - (b.type === "full")) || (SORTS[by] || SORTS.strength)(a, b));

  // Prize amount of a floor text ("$7", "$1,000", "$1 Million"), or null when it isn't a fixed amount.
  const prizeValue = (text) => {
    const m = /^\$([\d,.]+)( Million)?$/.exec(String(text || "").trim());
    return m ? Number(m[1].replace(/,/g, "")) * (m[2] ? 1e6 : 1) : null;
  };
  /**
   * What all the lines of an abbreviated wheel win together when exactly m of the drawn numbers are in the pool,
   * precomputed by build.py (prize_spreads): [min, avg, max, maxText, top]. Returns {min, avg, max, maxText, top,
   * topText} in dollars, or null when there's no figure for it (Keno, games without fixed prizes, newer tables).
   */
  function prizeSpread(game, o, spread) {
    if (!spread || o.type !== "abbreviated" || game.floorText || !game.floors) return null;
    const [min, avg, max, maxText, top] = spread;
    return { min, avg, max, maxText, top: top || 0, topText: game.floors[game.k] };
  }

  // Price for a state: the national price unless that state's config sets its own (e.g. Idaho Powerball $3).
  const priceForState = (game, state) => {
    const sp = state && game.statePrices && game.statePrices[state];
    return sp && sp.price != null ? { price: sp.price, includes: sp.includes || null } : { price: game.price, includes: game.priceIncludes || null };
  };

  // Plain-English explanation of one finder option, shown when its row is opened. Says only what the
  // wheel does and what its lines win together; no claims either way about the odds of winning (site rule).
  // spread: prizeSpread() for this option, when known.
  function explainOption(game, o, spread) {
    const keno = game.kind === "keno";
    const unit = keno ? "ticket" : "line";
    const n = (x, w) => `${x.toLocaleString("en-US")} ${w}${x === 1 ? "" : "s"}`;
    const usd = (x) => "$" + Math.round(x).toLocaleString("en-US");
    const winning = keno ? "drawn numbers" : "winning numbers";
    const k = game.k;
    const out = [`Pick ${o.v} numbers you like.`];
    if (o.type === "full") {
      out.push(`This plays every combination of them: ${n(o.lines, unit)} (${money(o.cost)}).`);
      out.push(`If all ${k} ${winning} are among your ${o.v}, one of your ${unit}s has all ${k}${prizeValue(o.floor) !== null ? ` (${o.floor})` : ""}.`);
      out.push(`If fewer of them are, one of your ${unit}s still has every one that came up.`);
    } else {
      const all = comb(o.v, k);
      out.push(`Playing every combination of them would take ${n(all, unit)} (${money(costOf(game, all))}). This wheel plays just ${n(o.lines, unit)} (${money(o.cost)}), arranged so that:`);
      const cond = keno ? `If ${o.m} of the drawn numbers are among your ${o.v}` : o.m === k ? `If all ${k} winning numbers are among your ${o.v}` : `If ${o.m} of the ${k} winning numbers are among your ${o.v}`;
      if (spread) {
        const top = spread.top > 0 && spread.avg !== null ? ` (a ${Math.round(1 / spread.top) <= 1 ? "" : `1-in-${Math.round(1 / spread.top).toLocaleString("en-US")} `}chance that one ${unit} has all ${k}: ${spread.topText})` : "";
        out.push(`<b>${cond}:</b> you're sure to win. All your ${unit}s together win at least <b>${usd(spread.min)}</b>${spread.avg !== null ? `, about <b>${usd(spread.avg)}</b> on average` : ""}, and up to <b>${spread.maxText || usd(spread.max)}</b>${top}.`);
      } else {
        out.push(`<b>${cond}:</b> you're sure to win. At least one ${unit} matches ${o.t} of them${prizeValue(o.floor) !== null && prizeValue(o.floor) > 0 ? ` (${o.floor})` : o.floor === "$0" ? " (this game pays nothing for that match on its own)" : ""}.`);
      }
      if (!keno && o.m < k) out.push(`If all ${k} are among your ${o.v}, the promise still holds.`);
      // Fewer of the winning numbers in your pool: still possible prizes, never promised (no amounts).
      const lower = [];
      for (let j = o.m - 1; j >= 1; j--) if (!keno && (prizeValue(game.floors && game.floors[j]) || 0) > 0) lower.push(j);
      if (keno) out.push(`If fewer of the drawn numbers are among your ${o.v}, nothing is promised, but your tickets can still win.`);
      else if (lower.length) out.push(`If ${lower.length === 1 ? lower[0] : `${lower.slice(0, -1).join(", ")} or ${lower[lower.length - 1]}`} of the winning numbers are among your ${o.v}, nothing is promised, but your ${unit}s can still win smaller prizes.`);
      else out.push(`If fewer of the winning numbers are among your ${o.v}, nothing is promised.`);
      if (!o.strong) out.push("This is a weak guarantee: it only promises a low prize level.");
    }
    if (game.special && !keno) out.push(`The ${game.specialName || "special ball"} is separate: match it too and your prizes go up.`);
    return out;
  }

  root.LLUWheelRules = { money, comb, STRONG, isStrong, costOf, priceText, floorFor, finderOptions, sortOptions, priceForState, explainOption, poolAllowed, prizeValue, prizeSpread, FREE_MAX_LINES, PAID_MAX_LINES, POOL_GOLD_MAX, POOL_PLATINUM_MAX };
})(typeof window !== "undefined" ? window : globalThis);
