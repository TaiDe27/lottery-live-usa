"use strict";
// Wheel engine: lotto (Pick 4-7) and Keno (8/9/10-spot) full / key / abbreviated wheels and Pick 2-5
// positional wheels, with filters.
// Every request is checked against the caller's tier here (server side) so paid features can't be
// unlocked from the browser.

const TIERS = { free: 0, gold: 1, platinum: 2 };
const FREE_MAX_LINES = 1000;
const PAID_MAX_LINES = 5000;
const MAX_ENUMERATE = 300000;
const POOL_GOLD_MAX = 20; // Gold (and free) pools: up to 20 numbers
const POOL_PLATINUM_MAX = 56; // Platinum: up to 56, or the whole number field

let wheelTables = null;
const tables = () => (wheelTables ||= require("./wheels-data.json"));

class WheelError extends Error {
  constructor(status, code, message, extra) {
    super(message);
    Object.assign(this, { status, code, extra });
  }
}

const need = (tier, required, feature) => {
  if (TIERS[tier] < TIERS[required]) {
    throw new WheelError(402, "upgrade_required", `A ${required === "gold" ? "Gold" : "Platinum"} membership is required for ${feature}.`, { required });
  }
};

const comb = (n, k) => {
  if (k < 0 || k > n) return 0;
  let r = 1;
  for (let i = 1; i <= k; i++) r = (r * (n - k + i)) / i;
  return Math.round(r);
};

function* combinations(items, k, start = 0, prefix = []) {
  if (prefix.length === k) { yield prefix.slice(); return; }
  for (let i = start; i <= items.length - (k - prefix.length); i++) {
    prefix.push(items[i]);
    yield* combinations(items, k, i + 1, prefix);
    prefix.pop();
  }
}

const isInt = (n) => Number.isInteger(n);
const uniqSorted = (arr) => [...new Set(arr)].sort((a, b) => a - b);
const has = (v) => v !== undefined && v !== null && v !== "";

// MARK: - Lotto filters

const LOTTO_GOLD_FILTERS = ["sumMin", "sumMax", "oddMin", "oddMax", "highMin", "highMax"];
const LOTTO_PLATINUM_FILTERS = ["consecutiveMax", "spreadMin", "spreadMax", "decadeMax", "repeatMax", "excludePast"];

function lottoFilter(filters, { lo, hi, history }) {
  const f = filters || {};
  const mid = (lo + hi) / 2;
  const last = new Set((history && history[0]) || []);
  const past = new Set((history || []).map((d) => uniqSorted(d).join(",")));
  return (line) => {
    const sum = line.reduce((a, b) => a + b, 0);
    if (has(f.sumMin) && sum < f.sumMin) return false;
    if (has(f.sumMax) && sum > f.sumMax) return false;
    const odd = line.filter((n) => n % 2).length;
    if (has(f.oddMin) && odd < f.oddMin) return false;
    if (has(f.oddMax) && odd > f.oddMax) return false;
    const high = line.filter((n) => n > mid).length;
    if (has(f.highMin) && high < f.highMin) return false;
    if (has(f.highMax) && high > f.highMax) return false;
    if (has(f.consecutiveMax)) {
      let run = 1, best = 1;
      for (let i = 1; i < line.length; i++) { run = line[i] === line[i - 1] + 1 ? run + 1 : 1; best = Math.max(best, run); }
      if (best > f.consecutiveMax) return false;
    }
    const spread = line[line.length - 1] - line[0];
    if (has(f.spreadMin) && spread < f.spreadMin) return false;
    if (has(f.spreadMax) && spread > f.spreadMax) return false;
    if (has(f.decadeMax)) {
      const counts = {};
      for (const n of line) if ((counts[Math.floor(n / 10)] = (counts[Math.floor(n / 10)] || 0) + 1) > f.decadeMax) return false;
    }
    if (has(f.repeatMax) && line.filter((n) => last.has(n)).length > f.repeatMax) return false;
    if (f.excludePast && past.has(line.join(","))) return false;
    return true;
  };
}

const usedFilters = (filters, names) => names.filter((n) => filters && has(filters[n]) && filters[n] !== false);

// MARK: - Probability helpers (shown next to every wheel; never a promise of winning)

function hypergeomAtLeast(N, drawn, v, m) {
  let p = 0;
  for (let x = m; x <= Math.min(drawn, v); x++) p += (comb(v, x) * comb(N - v, drawn - x)) / comb(N, drawn);
  return p;
}

// MARK: - Lotto and Keno wheels

// Keno: 20 of 80 numbers are drawn and each ticket plays k "spots".
const KENO = { lo: 1, hi: 80, drawn: 20 };

// Chance that all `keys` are drawn and at least `need` of the other `rest` pool numbers are too.
function keyedChance(N, drawn, keys, rest, need) {
  let p = 0;
  for (let x = need; x <= Math.min(rest, drawn - keys); x++) p += (comb(rest, x) * comb(N - keys - rest, drawn - keys - x)) / comb(N, drawn);
  return p;
}

function lottoWheel(req, tier, keno = false) {
  const { k } = req;
  const lo = keno ? KENO.lo : req.lo;
  const hi = keno ? KENO.hi : req.hi;
  const kOk = keno ? k >= 8 && k <= 10 : k >= 3 && k <= 7;
  if (![k, lo, hi].every(isInt) || !kOk || lo >= hi || hi - lo > 99) throw new WheelError(400, "bad_game", "Invalid game rules.");
  const pool = uniqSorted(req.pool || []);
  if (!pool.every((n) => isInt(n) && n >= lo && n <= hi)) throw new WheelError(400, "bad_pool", `Numbers must be between ${lo} and ${hi}.`);
  if (pool.length < k + 1) throw new WheelError(400, "bad_pool", `Choose at least ${k + 1} numbers.`);
  const type = req.type || "full";
  // Abbreviated tables go up to a game's whole number field; full and key wheels stay at 40.
  const maxPool = type === "abbreviated" ? 80 : 40;
  if (pool.length > maxPool) throw new WheelError(400, "bad_pool", `Choose at most ${maxPool} numbers.`);
  // Pool size by tier: over 20 numbers needs Platinum; Platinum goes to 56, or to the game's whole field.
  if (pool.length > POOL_PLATINUM_MAX && pool.length !== hi - lo + 1)
    throw new WheelError(400, "bad_pool", `Choose at most ${POOL_PLATINUM_MAX} numbers, or all ${hi - lo + 1}.`);
  if (pool.length > POOL_GOLD_MAX) need(tier, "platinum", `pools over ${POOL_GOLD_MAX} numbers`);
  const filters = req.filters || {};
  const goldUsed = usedFilters(filters, LOTTO_GOLD_FILTERS);
  const platUsed = usedFilters(filters, LOTTO_PLATINUM_FILTERS);
  if (goldUsed.length) need(tier, "gold", "filters");
  if (platUsed.length) need(tier, "platinum", "advanced filters");
  const N = hi - lo + 1;
  const drawn = keno ? KENO.drawn : k;
  // Games with a special ball (Powerball, Mega Ball, ...): matching every main number is not the jackpot,
  // so never call a line the "jackpot line" for them.
  const specialName = !keno && Array.isArray(req.specialRange) ? (req.specialName || "special ball") : null;
  const mainWord = specialName ? "drawn main numbers" : "winning numbers";
  const maxLines = TIERS[tier] ? PAID_MAX_LINES : FREE_MAX_LINES;
  let lines, guarantee, probability, probabilityText, notes = [];

  if (type === "full") {
    const total = comb(pool.length, k);
    if (!goldUsed.length && !platUsed.length && total > maxLines) throw new WheelError(400, "too_many", `A full wheel of ${pool.length} numbers has ${total.toLocaleString("en-US")} lines. Choose fewer numbers${TIERS[tier] ? "" : " or upgrade to use filters"}.`);
    if (total > MAX_ENUMERATE) throw new WheelError(400, "too_many", "Too many combinations to filter. Choose fewer numbers.");
    const keep = lottoFilter(filters, { lo, hi, history: req.history });
    lines = [];
    for (const line of combinations(pool, k)) if (keep(line)) lines.push(line);
    if (keno) {
      guarantee = `If ${k} or more of your ${pool.length} numbers are drawn, one ticket hits all ${k} spots`;
      probability = hypergeomAtLeast(N, drawn, pool.length, k);
      probabilityText = `Chance at least ${k} of your numbers are drawn`;
    } else {
      guarantee = specialName
        ? `If all ${k} drawn main numbers are among your ${pool.length}, one line matches all ${k} of them. The jackpot also requires the ${specialName}`
        : `Jackpot line included if all ${k} winning numbers are among your ${pool.length}`;
      probability = comb(pool.length, k) / comb(N, k);
      probabilityText = `Chance all ${mainWord} fall in your pool`;
    }
    if (goldUsed.length || platUsed.length) notes.push("Filters removed some lines, so the full-wheel guarantee no longer applies to the removed combinations.");
  } else if (type === "key") {
    need(tier, "gold", "key wheels");
    const keys = uniqSorted(req.keys || []);
    if (!keys.length || keys.length >= k || !keys.every((n) => pool.includes(n))) throw new WheelError(400, "bad_keys", `Choose 1 to ${k - 1} key numbers from your pool.`);
    const rest = pool.filter((n) => !keys.includes(n));
    const total = comb(rest.length, k - keys.length);
    if (total > MAX_ENUMERATE) throw new WheelError(400, "too_many", "Too many combinations. Choose fewer numbers.");
    const keep = lottoFilter(filters, { lo, hi, history: req.history });
    lines = [];
    for (const part of combinations(rest, k - keys.length)) {
      const line = uniqSorted(keys.concat(part));
      if (keep(line)) lines.push(line);
    }
    guarantee = `Every line contains your key number${keys.length > 1 ? "s" : ""} ${keys.join(", ")}. ${specialName
      ? `If the keys and the other drawn main numbers are all in your pool, one line matches all ${k} main numbers. The jackpot also requires the ${specialName}`
      : "Jackpot line included if the keys and the other winning numbers are all in your pool"}`;
    probability = keno ? keyedChance(N, drawn, keys.length, rest.length, k - keys.length) : comb(rest.length, k - keys.length) / comb(N, k);
    probabilityText = keno ? `Chance the keys and at least ${k - keys.length} of your other numbers are drawn` : `Chance the keys are drawn and the rest of the ${mainWord} fall in your pool`;
  } else if (type === "abbreviated") {
    need(tier, "platinum", "abbreviated wheels");
    const [t, m] = String(req.guarantee || "").split("-").map(Number);
    const table = ((tables()[String(k)] || {})[String(pool.length)] || {})[`${t}-${m}`];
    if (!table) throw new WheelError(400, "no_table", "No abbreviated wheel is available for this pool size and guarantee.", { available: availableGuarantees(k, pool.length) });
    lines = table.map((code) => [...code].map((c) => pool[c.charCodeAt(0) - 65]));
    guarantee = `At least one ${keno ? "ticket" : "line"} matches ${t} if ${m} of the ${keno ? "drawn numbers" : "winning numbers"} are among your ${pool.length}`;
    probability = hypergeomAtLeast(N, drawn, pool.length, m);
    probabilityText = `Chance at least ${m} ${keno ? "drawn numbers" : "winning numbers"} fall in your pool (the condition for the guarantee)`;
    if (goldUsed.length || platUsed.length) notes.push("Filters are not applied to abbreviated wheels because removing lines would break the guarantee.");
  } else {
    throw new WheelError(400, "bad_type", "Unknown wheel type.");
  }

  const truncated = lines.length > maxLines;
  if (truncated) lines = lines.slice(0, maxLines);
  const out = attachSpecials(lines, req, tier);
  return {
    lines: out,
    count: out.length,
    truncated,
    cost: req.price ? Math.round(out.length * req.price * 100) / 100 : null,
    guarantee,
    probability,
    probabilityText,
    jackpotOdds: keno
      ? `Each ${k}-spot ticket has the same 1 in ${Math.round(1 / hypergeomAtLeast(N, drawn, k, k)).toLocaleString("en-US")} chance of hitting all ${k} spots as any other ${k}-spot ticket.`
      : `Each line has the same 1 in ${comb(N, k).toLocaleString("en-US")} chance at the main numbers as any other line.`,
    notes,
  };
}

function attachSpecials(lines, req, tier) {
  const specials = uniqSorted(req.specials || []);
  if (!specials.length) return lines.map((m) => ({ m, s: [] }));
  if (req.specialRange && !specials.every((n) => isInt(n) && n >= req.specialRange[0] && n <= req.specialRange[1])) {
    throw new WheelError(400, "bad_special", "Special ball out of range.");
  }
  if (req.specialMode === "all") {
    const total = lines.length * specials.length;
    if (total > (TIERS[tier] ? PAID_MAX_LINES : FREE_MAX_LINES)) throw new WheelError(400, "too_many", "Too many lines when every special ball is played with every line. Choose fewer special balls.");
    return lines.flatMap((m) => specials.map((s) => ({ m, s: [s] })));
  }
  return lines.map((m, i) => ({ m, s: [specials[i % specials.length]] }));
}

function availableGuarantees(k, v) {
  return Object.keys((tables()[String(k)] || {})[String(v)] || {});
}

// MARK: - Positional (Pick 2-5) wheels

const DIGIT_GOLD_FILTERS = ["sumMin", "sumMax", "oddMin", "oddMax", "highMin", "highMax", "box"];
const DIGIT_PLATINUM_FILTERS = ["patterns", "spreadMin", "spreadMax", "rootSums", "excludePast"];

function patternOf(digits) {
  const counts = {};
  digits.forEach((d) => (counts[d] = (counts[d] || 0) + 1));
  return Object.values(counts).sort((a, b) => b - a).join("");
}

function digitsWheel(req, tier) {
  const n = req.digits;
  if (!isInt(n) || n < 2 || n > 5) throw new WheelError(400, "bad_game", "Invalid digit game.");
  const positions = req.positions || [];
  if (positions.length !== n || positions.some((p) => !Array.isArray(p) || !p.length || !p.every((d) => isInt(d) && d >= 0 && d <= 9))) {
    throw new WheelError(400, "bad_positions", "Choose at least one digit for every position.");
  }
  const filters = req.filters || {};
  const goldUsed = usedFilters(filters, DIGIT_GOLD_FILTERS);
  const platUsed = usedFilters(filters, DIGIT_PLATINUM_FILTERS).filter((k) => !(k === "patterns" && !(filters.patterns || []).length) && !(k === "rootSums" && !(filters.rootSums || []).length));
  if (goldUsed.length) need(tier, "gold", "filters");
  if (platUsed.length) need(tier, "platinum", "advanced filters");
  const maxLines = TIERS[tier] ? PAID_MAX_LINES : FREE_MAX_LINES;
  const lists = positions.map(uniqSorted);
  const total = lists.reduce((a, l) => a * l.length, 1);
  if (!goldUsed.length && !platUsed.length && total > maxLines) throw new WheelError(400, "too_many", `${total.toLocaleString("en-US")} combinations. Choose fewer digits${TIERS[tier] ? "" : " or upgrade to use filters"}.`);
  const past = new Set((req.history || []).map((d) => d.join("")));
  const pastBox = new Set((req.history || []).map((d) => [...d].sort().join("")));
  const seenBox = new Set();
  const f = filters;
  const lines = [];
  const walk = (i, acc) => {
    if (i === n) {
      const sum = acc.reduce((a, b) => a + b, 0);
      if (has(f.sumMin) && sum < f.sumMin) return;
      if (has(f.sumMax) && sum > f.sumMax) return;
      const odd = acc.filter((d) => d % 2).length;
      if (has(f.oddMin) && odd < f.oddMin) return;
      if (has(f.oddMax) && odd > f.oddMax) return;
      const high = acc.filter((d) => d >= 5).length;
      if (has(f.highMin) && high < f.highMin) return;
      if (has(f.highMax) && high > f.highMax) return;
      if ((f.patterns || []).length && !f.patterns.includes(patternOf(acc))) return;
      const spread = Math.max(...acc) - Math.min(...acc);
      if (has(f.spreadMin) && spread < f.spreadMin) return;
      if (has(f.spreadMax) && spread > f.spreadMax) return;
      if ((f.rootSums || []).length && !f.rootSums.includes(sum === 0 ? 0 : 1 + ((sum - 1) % 9))) return;
      const key = acc.join("");
      const boxKey = [...acc].sort().join("");
      if (f.excludePast && (f.box ? pastBox.has(boxKey) : past.has(key))) return;
      if (f.box) { if (seenBox.has(boxKey)) return; seenBox.add(boxKey); }
      lines.push(acc.slice());
      return;
    }
    for (const d of lists[i]) { acc.push(d); walk(i + 1, acc); acc.pop(); }
  };
  if (total > MAX_ENUMERATE) throw new WheelError(400, "too_many", "Too many combinations. Choose fewer digits.");
  walk(0, []);
  const space = 10 ** n;
  // Box lines win on any arrangement, so each covers all of its distinct orderings.
  const fact = (x) => (x <= 1 ? 1 : x * fact(x - 1));
  const ways = (l) => fact(n) / Object.values(l.reduce((c, d) => ((c[d] = (c[d] || 0) + 1), c), {})).reduce((a, c) => a * fact(c), 1);
  const covered = f.box ? lines.reduce((a, l) => a + ways(l), 0) : lines.length;
  const truncated = lines.length > maxLines;
  const shown = truncated ? lines.slice(0, maxLines) : lines;
  return {
    lines: shown.map((m) => ({ m, s: [] })),
    count: shown.length,
    truncated,
    cost: req.price ? Math.round(shown.length * req.price * 100) / 100 : null,
    guarantee: f.box ? "Box play: each line wins in any order" : "Straight play: each line must match in exact order",
    probability: covered / space,
    probabilityText: `Share of all ${space.toLocaleString("en-US")} possible results covered (your chance to hit${f.box ? " a box prize" : " straight"})`,
    notes: goldUsed.length || platUsed.length ? ["Filters remove combinations; a removed combination can still be drawn."] : [],
  };
}

function generate(req, tier = "free") {
  if (!TIERS.hasOwnProperty(tier)) tier = "free";
  if (req.kind === "digits") return digitsWheel(req, tier);
  if (req.kind === "lotto") return lottoWheel(req, tier);
  if (req.kind === "keno") return lottoWheel({ ...req, specials: [] }, tier, true);
  throw new WheelError(400, "bad_kind", "Unknown wheel kind.");
}

module.exports = { generate, availableGuarantees, WheelError, TIERS, patternOf, hypergeomAtLeast };
