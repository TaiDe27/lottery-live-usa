// Run: node --test tests/wheel_rules.test.mjs — Budget Wheel Finder rules (static/js/wheel-rules.js).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const ctx = { window: {} };
vm.runInNewContext(readFileSync(new URL("../static/js/wheel-rules.js", import.meta.url), "utf8"), ctx);
const R = ctx.window.LLUWheelRules;

// Precomputed by build.py prize_spreads() (checked against data/wheel-stats.json in tests/test_prize_spreads.py).
const PB = { "10-4-5": [142, 186, 1000042, null, 0.05555556], "10-4-4": [184, 206, 600, null, 0] };
const counts = JSON.parse(readFileSync(new URL("../backend/src/api/wheels-data.json", import.meta.url), "utf8"));
const lineCounts = Object.fromEntries(Object.entries(counts).map(([k, vs]) =>
  [k, Object.fromEntries(Object.entries(vs).map(([v, gs]) => [v, Object.fromEntries(Object.entries(gs).map(([g, l]) => [g, l.length]))]))]));

const powerball = { id: "powerball", k: 5, lo: 1, hi: 69, price: 2, special: [1, 26], specialName: "Powerball",
  floors: { 1: "$0", 2: "$0", 3: "$7", 4: "$100", 5: "$1 Million" },
  statePrices: { ID: { price: 3, includes: "Power Play" }, MT: { price: 3, includes: "Power Play" } } };
const megaMillions = { ...powerball, id: "mega-millions", hi: 70, price: 5, priceIncludes: "built-in multiplier", statePrices: {} };
const pick6 = { id: "pick6", k: 6, lo: 1, hi: 49, price: 1, floors: { 3: "$3", 4: "$50", 5: "$1,000", 6: "Jackpot" } };
const lottoMax = { id: "lotto-max", k: 7, lo: 1, hi: 52, price: 1.5, priceRule: "lottomax" };
const keno8 = { id: "keno-8", kind: "keno", k: 8, lo: 1, hi: 80, price: 1, floorText: "Varies by state — check your state's prize table" };

const pinned = (game, budget) => R.finderOptions(game, lineCounts, budget).find((o) => o.pinned);

test("cost: per line, and Lotto Max in whole sets of 4 for $6", () => {
  assert.equal(R.costOf(powerball, 14), 28);
  assert.equal(R.costOf(megaMillions, 14), 70);
  assert.equal(R.costOf(lottoMax, 14), 24); // 4 sets: the last 2 slots are quick picks
  assert.equal(R.costOf(lottoMax, 16), 24);
  assert.equal(R.costOf(lottoMax, 17), 30);
});

test("every budget gets a Best value: highest guaranteed match, then most numbers, then lowest cost", () => {
  assert.equal(lineCounts["5"]["10"]["4-5"], 14);
  const b = (game, budget) => { const p = pinned(game, budget); return p && `${p.v} ${p.g}`; };
  assert.equal(b(powerball, 5), "6 4-5");     // 1 line, $2
  assert.equal(b(powerball, 10), "8 4-5");    // 5 lines
  assert.equal(b(powerball, 20), "9 4-5");    // 9 lines, $18
  assert.equal(b(powerball, 28), "10 4-5");   // 14 x $2 = $28
  assert.equal(pinned(powerball, 28).pinLabel, "Best value");
  assert.equal(b(powerball, 27), "9 4-5");
  assert.equal(b(powerball, 102), "13 4-5");  // 50 lines, $100
  assert.equal(b(megaMillions, 70), "10 4-5"); // 14 x $5
  const idaho = { ...powerball, price: R.priceForState(powerball, "ID").price };
  assert.equal(b(idaho, 42), "10 4-5");       // 14 x $3 in Idaho
  assert.equal(b(powerball, 1), undefined);   // nothing fits
  assert.equal(pinned(pick6, 1000).g === "4-5", false); // Pick 6's 4-if-5 is weak: never the Best value
  assert.equal(R.isStrong(6, "4-5"), false);
  for (const budget of [5, 10, 20, 28, 50, 102]) assert.equal(R.finderOptions(powerball, lineCounts, budget).filter((o) => o.pinned).length, 1);
});

test("with budget for it, 10 numbers 4-if-4 comes second, as the pool pick", () => {
  assert.equal(lineCounts["5"]["10"]["4-4"], 51);
  const opts = R.sortOptions(R.finderOptions(powerball, lineCounts, 102), "strength");
  assert.equal(opts[0].pinLabel, "Best value");
  const p = opts[1];
  assert.equal(`${p.v} ${p.g}`, "10 4-4");
  assert.equal(p.pinLabel, "Good for pools");
  assert.match(p.pinNote, /51 lines among 4–5 people: about \$20\.40–\$25\.50 each/);
  assert.equal(R.finderOptions(powerball, lineCounts, 101).some((o) => o.pinLabel === "Good for pools"), false);
});

test("prize spread: what all the lines win together", () => {
  const o = R.finderOptions(powerball, lineCounts, 28).find((x) => x.v === 10 && x.g === "4-5");
  const sp = R.prizeSpread(powerball, o, PB["10-4-5"]);
  assert.deepEqual([sp.min, sp.avg, sp.max, sp.topText], [142, 186, 1000042, "$1 Million"]);
  assert.equal(Math.round(1 / sp.top), 18);
  assert.equal(R.prizeSpread(powerball, o, undefined), null);
  assert.equal(R.prizeSpread(keno8, R.finderOptions(keno8, lineCounts, 100)[0], [1, 2, 3, null, 0]), null);
});


test("every listed option fits the budget, and full wheels are free up to 1,000 lines", () => {
  for (const o of R.finderOptions(powerball, lineCounts, 50)) assert.ok(o.cost <= 50);
  const full = R.finderOptions(powerball, lineCounts, 100000).filter((o) => o.type === "full");
  assert.equal(full[0].v, 6);
  assert.equal(full[0].lines, 6);
  assert.ok(full.every((o) => (o.lines > 1000 ? o.lock === "gold" : o.lock === null)));
  assert.ok(full.every((o) => o.lines <= 5000 && o.v <= 40));
  assert.ok(R.finderOptions(powerball, lineCounts, 100000).filter((o) => o.type === "abbreviated").every((o) => o.lock === "platinum"));
});

test("sorting: pinned first; strength = strong, more matches, easier condition", () => {
  const opts = R.sortOptions(R.finderOptions(powerball, lineCounts, 100), "strength");
  assert.equal(opts[0].pinned, true);
  const rest = opts.slice(1);
  const abbr = rest.filter((o) => o.type !== "full");
  const firstWeak = abbr.findIndex((o) => !o.strong);
  assert.ok(firstWeak === -1 || abbr.slice(firstWeak).every((o) => !o.strong));
  const firstFull = rest.findIndex((o) => o.type === "full");
  assert.ok(firstFull > 0 && rest.slice(firstFull).every((o) => o.type === "full"));
  const byCost = R.sortOptions(R.finderOptions(powerball, lineCounts, 100), "cost").slice(1).filter((o) => o.type !== "full");
  for (let i = 1; i < byCost.length; i++) assert.ok(byCost[i - 1].cost <= byCost[i].cost);
  const byPool = R.sortOptions(R.finderOptions(powerball, lineCounts, 100), "pool").slice(1).filter((o) => o.type !== "full");
  for (let i = 1; i < byPool.length; i++) assert.ok(byPool[i - 1].v <= byPool[i].v);
});

test("minimum prize text follows the floor rules", () => {
  assert.equal(R.floorFor(powerball, 3), "$7");
  assert.equal(R.floorFor(powerball, 2), "$0");
  assert.equal(R.floorFor({ k: 5 }, 3), "Prize table unavailable");
  assert.equal(R.floorFor(keno8, 6), "Varies by state — check your state's prize table");
  assert.ok(R.finderOptions(keno8, lineCounts, 100).every((o) => o.floor.startsWith("Varies by state")));
});

test("state prices: national by default, Idaho and Montana Powerball $3 with Power Play", () => {
  assert.deepEqual({ ...R.priceForState(powerball, "") }, { price: 2, includes: null });
  assert.deepEqual({ ...R.priceForState(powerball, "MT") }, { price: 3, includes: "Power Play" });
  assert.deepEqual({ ...R.priceForState(megaMillions, "CA") }, { price: 5, includes: "built-in multiplier" });
});

test("plain-English explanation of a finder option", () => {
  const opts = R.finderOptions(powerball, lineCounts, 102);
  const v10 = opts.find((o) => o.v === 10 && o.g === "4-5");
  const t = R.explainOption(powerball, v10, R.prizeSpread(powerball, v10, PB["10-4-5"])).join(" ");
  assert.match(t, /Pick 10 numbers you like\./);
  assert.match(t, /252 lines \(\$504\.00\)/);
  assert.match(t, /just 14 lines \(\$28\.00\)/);
  assert.match(t, /If all 5 winning numbers are among your 10:<\/b> you're sure to win\. All your lines together win at least <b>\$142<\/b>, about <b>\$186<\/b> on average, and up to <b>\$1,000,042<\/b> \(a 1-in-18 chance that one line has all 5: \$1 Million\)\./);
  assert.match(t, /If 4 or 3 of the winning numbers are among your 10, nothing is promised, but your lines can still win smaller prizes\./);
  assert.match(t, /Powerball is separate/);
  const t2 = R.explainOption(powerball, v10).join(" ");
  assert.match(t2, /At least one line matches 4 of them \(\$100\)/);
  const full6 = opts.find((o) => o.type === "full" && o.v === 6);
  assert.match(R.explainOption(powerball, full6).join(" "), /every combination of them: 6 lines \(\$12\.00\)\..*one of your lines has all 5 \(\$1 Million\)/);
  const t44 = R.explainOption(powerball, opts.find((o) => o.v === 6 && o.g === "4-4")).join(" ");
  assert.match(t44, /If 4 of the 5 winning numbers are among your 6:<\/b> you're sure to win/);
  assert.match(t44, /If all 5 are among your 6, the promise still holds\./);
  assert.match(t44, /If 3 of the winning numbers are among your 6, nothing is promised/);
  for (const o of R.finderOptions(keno8, lineCounts, 100)) assert.doesNotMatch(R.explainOption(keno8, o).join(" "), /special ball|Powerball/);
  for (const o of opts) assert.doesNotMatch(R.explainOption(powerball, o).join(" "), /odds|improve/i);
});


test("pool size: over 56 only for the whole field; full wheels over 20 need Platinum", () => {
  const all = R.finderOptions(powerball, lineCounts, 1e9);
  assert.ok(!all.some((o) => o.v > 56 && o.v !== 69));
  assert.ok(all.some((o) => o.v === 69));
  assert.ok(!R.finderOptions(megaMillions, lineCounts, 1e9).some((o) => o.v === 69));
  assert.equal(R.poolAllowed(powerball, 60), false);
  assert.equal(R.poolAllowed(powerball, 56), true);
});
