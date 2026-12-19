// Run: node --test tests/wheel_rules.test.mjs — Budget Wheel Finder rules (static/js/wheel-rules.js).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const ctx = { window: {} };
vm.runInNewContext(readFileSync(new URL("../static/js/wheel-rules.js", import.meta.url), "utf8"), ctx);
const R = ctx.window.LLUWheelRules;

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

test("10 numbers 4-if-5 is pinned only for Pick 5, only when this game's cost fits", () => {
  assert.equal(lineCounts["5"]["10"]["4-5"], 14);
  assert.equal(pinned(powerball, 28).g, "4-5");          // 14 x $2 = $28
  assert.equal(pinned(powerball, 28).pinLabel, "Best value");
  assert.equal(pinned(powerball, 101).g, "4-5");         // 4-if-4 needs 51 x $2 = $102
  assert.equal(pinned(powerball, 27), undefined);        // just over budget
  assert.equal(pinned(megaMillions, 28), undefined);     // 14 x $5 = $70
  assert.equal(pinned(megaMillions, 70).v, 10);
  const idaho = { ...powerball, price: R.priceForState(powerball, "ID").price };
  assert.equal(pinned(idaho, 28), undefined);            // 14 x $3 = $42 in Idaho
  assert.equal(pinned(idaho, 42).g, "4-5");
  assert.equal(pinned(pick6, 1000), undefined);          // Pick 6's 4-if-5 is weak: never pinned
  assert.equal(R.isStrong(6, "4-5"), false);
});

test("with budget for it, 10 numbers 4-if-4 is pinned instead, as the pool pick", () => {
  assert.equal(lineCounts["5"]["10"]["4-4"], 51);
  const p = pinned(powerball, 102);
  assert.equal(p.g, "4-4");
  assert.equal(p.v, 10);
  assert.equal(p.pinLabel, "Recommended for pools");
  assert.match(p.pinNote, /51 lines among 4–5 people: about \$20\.40–\$25\.50 each/);
  assert.equal(R.finderOptions(powerball, lineCounts, 102).filter((o) => o.pinned).length, 1);
  assert.equal(pinned(megaMillions, 254).g, "4-5");      // 51 x $5 = $255
  assert.equal(pinned(megaMillions, 255).g, "4-4");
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
  const t = R.explainOption(powerball, v10).join(" ");
  assert.match(t, /You choose 10 numbers/);
  assert.match(t, /252 lines \(\$504\.00\)/);
  assert.match(t, /just 14 lines \(\$28\.00\)/);
  assert.match(t, /If all 5 main numbers drawn are among your 10 numbers, at least one line matches 4 of them — a prize of at least \$100\./);
  assert.match(t, /Powerball isn't part of the wheel/);
  const full6 = opts.find((o) => o.type === "full" && o.v === 6);
  assert.match(R.explainOption(powerball, full6).join(" "), /every possible 5-number line from them: 6 lines, \$12\.00 in all\..*one of your lines has all 5 — a prize of at least \$1 Million/);
  const t44 = R.explainOption(powerball, opts.find((o) => o.v === 6 && o.g === "4-4")).join(" ");
  assert.match(t44, /If at least 4 of the 5 main numbers drawn are among your 6 numbers, at least one line matches 4/);
  for (const o of R.finderOptions(keno8, lineCounts, 100)) assert.doesNotMatch(R.explainOption(keno8, o).join(" "), /special ball|Powerball/);
  for (const o of opts) assert.doesNotMatch(R.explainOption(powerball, o).join(" "), /odds|chance|improve/i);
});

test("pool size: over 56 only for the whole field; full wheels over 20 need Platinum", () => {
  const all = R.finderOptions(powerball, lineCounts, 1e9);
  assert.ok(!all.some((o) => o.v > 56 && o.v !== 69));
  assert.ok(all.some((o) => o.v === 69));
  assert.ok(!R.finderOptions(megaMillions, lineCounts, 1e9).some((o) => o.v === 69));
  assert.equal(R.poolAllowed(powerball, 60), false);
  assert.equal(R.poolAllowed(powerball, 56), true);
});
