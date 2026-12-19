// Run: node --test tests/number_stats.test.mjs — wheel-page number stats (static/js/number-stats.js).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const ctx = { window: {} };
vm.runInNewContext(readFileSync(new URL("../static/js/number-stats.js", import.meta.url), "utf8"), ctx);
const S = ctx.window.LLUNumberStats;
const plain = (x) => JSON.parse(JSON.stringify(x)); // arrays from the vm context have another prototype
const draws = [[1, 2, 3], [2, 3, 4], [3, 9, 10]]; // newest first

test("frequency and draws since last seen", () => {
  const rows = S.freq(draws, 1, 10);
  const r = Object.fromEntries(rows.map((x) => [x.n, x]));
  assert.equal(rows.length, 10);
  assert.deepEqual([r[3].count, r[3].ago], [3, 0]);
  assert.deepEqual([r[4].count, r[4].ago], [1, 1]);
  assert.deepEqual([r[9].count, r[9].ago], [1, 2]);
  assert.deepEqual([r[5].count, r[5].ago], [0, null]);
});

test("hot / cold: the most extreme counts, at most a quarter of the grid, ties never split", () => {
  const t = S.thresholds(S.freq(draws, 1, 10)); // counts: 3 x1, 2 x1, 1 x4, 0 x4
  assert.equal(t.hot, 2); // 2 numbers <= 2.5
  assert.equal(t.cold, 0); // the 4 zeros exceed 2.5, but the most extreme count is always marked
  assert.equal(S.thresholds(S.freq([], 1, 10)).hot, 1);
});

test("balance: odd/even and low/high halves", () => {
  const b = S.balance([1, 2, 35, 69], 1, 69);
  assert.deepEqual([b.odd, b.even, b.low, b.high, b.lowMax], [3, 1, 2, 2, 34]);
  assert.equal(S.pastShares([[1, 2], [3, 40]], 1, 69).odd, 0.5);
});

test("ten-number bands", () => {
  assert.deepEqual(plain(S.bands(1, 26).map((b) => [b.from, b.to])), [[1, 9], [10, 19], [20, 26]]);
  assert.deepEqual(plain(S.bands(0, 9).map((b) => [b.from, b.to])), [[0, 9]]);
  assert.deepEqual(plain(S.bandShares([1, 15, 16, 25], S.bands(1, 26))), [0.25, 0.5, 0.25]);
});

test("sum ranges and pairs", () => {
  const s = S.sumRanges(draws, 1, 10, 3);
  assert.deepEqual([s.min, s.max], [6, 22]);
  assert.equal(s.ranges.reduce((a, r) => a + r.count, 0), 3);
  assert.deepEqual(plain(S.pairs(draws, 5).map((p) => [p.a, p.b, p.count])), [[2, 3, 2]]);
});

test("digit positions and the basis line", () => {
  const p = S.positions([[1, 2, 3], [1, 5, 3]], 3);
  assert.equal(p.length, 3);
  assert.equal(p[0].find((r) => r.n === 1).count, 2);
  assert.match(S.basis({ main: draws, through: "Nov 18, 2026" }, ""), /^Based on the last 3 draws, through Nov 18, 2026\. Only 3 draws so far, so treat these figures as a rough guide\.$/);
  assert.doesNotMatch(S.basis({ main: Array(30).fill([1]), through: "x" }, ""), /rough guide/);
  assert.match(S.basis({ main: draws, through: "x" }, "New York Pick 10"), /last 3 New York Pick 10 draws/);
});

test("odd/even splits, last digits, consecutive numbers, companions", () => {
  assert.deepEqual(plain(S.splits(draws, (n) => n % 2)), [{ a: 2, b: 1, count: 2 }, { a: 1, b: 2, count: 1 }]);
  const ld = S.lastDigits(draws);
  assert.equal(ld[0].count, 1); // 10
  assert.equal(ld[3].count, 3);
  const adj = S.adjacent(draws, 5);
  assert.equal(adj.withRun, 3);
  assert.deepEqual(plain(adj.pairs.slice(0, 1)), [{ a: 2, b: 3, count: 2 }]);
  assert.deepEqual(plain(S.companions(draws, [3], 2)), [{ n: 2, count: 2 }, { n: 1, count: 1 }]);
});

test("skips: draws passed since each recent number was drawn before", () => {
  // newest [1,2,3]: 1 never earlier, 2 in the next draw (0 skipped), 3 also (0); next [2,3,4]: 2 none, 3 -> 0, 4 none
  assert.deepEqual(plain(S.skips(draws, 2)), { none: 3, 0: 3 });
});

test("backtest: pool matches per draw, and wheel lines with prizes", () => {
  assert.deepEqual(plain(S.poolTest(draws, [1, 2, 3])), { 3: 1, 2: 1, 1: 1 });
  const main = [[1, 2, 3, 4, 5], [6, 7, 8, 9, 10]], special = [[1], [2]];
  const prizes = { "5+1": "Jackpot", "5+0": 1000000, "4+0": 100, "3+0": 7, "3+1": 100, "0+1": 4 };
  const r = S.lineTest([{ m: [1, 2, 3, 4, 5], s: [1] }, { m: [1, 2, 3, 20, 21], s: [] }], main, special, prizes, true);
  assert.equal(r.jackpots, 1);
  assert.equal(r.total, 7); // the second line: 3 numbers, no special ball
  assert.deepEqual(plain(r.tiers), { "5+1": 1, "3+0": 1 });
  assert.equal(S.lineTest([{ m: [6, 7, 8, 9, 11], s: [] }], main, special, { 4: 50 }, false).total, 50);
});

test("Smart Picks: sources first, then random, with reasons; never repeats a number", () => {
  let seed = 1;
  const rng = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  const rows = S.freq(draws, 1, 10);
  const picks = S.smartPick({ rows, pairsList: S.pairs(draws, 5), size: 6, quota: { hot: 1, pairs: 2 }, past: { odd: 0.5, low: 0.5 }, lo: 1, hi: 10, rng, draws: 3 });
  const nums = picks.map((p) => p.n);
  assert.equal(new Set(nums).size, 6);
  assert.ok(nums.includes(2) && nums.includes(3)); // the pair
  const r3 = picks.find((p) => p.n === 3).reasons;
  assert.match(r3[0], /^Drawn with 2 in 2 draws$/);
  assert.ok(r3.includes("Drawn 3 times (among the most drawn)"));
  assert.equal(picks.filter((p) => p.reasons[0].startsWith("Evens out odd/even and low/high")).length, 3);
  for (const p of picks) assert.ok(p.reasons.length >= 1 && p.reasons.every((x) => /\d|odd|even|low|high/.test(x)));
  for (const p of picks) for (const r of p.reasons) assert.doesNotMatch(r, /due|smart|recommend/i);
});

test("Pick 2-5: root sum, box ways, position test, line backtest, Smart Picks", () => {
  assert.deepEqual([S.digitalRoot(0), S.digitalRoot(9), S.digitalRoot(19), S.digitalRoot(27)], [0, 9, 1, 9]);
  assert.deepEqual([S.boxWays([1, 2, 3]), S.boxWays([1, 1, 2]), S.boxWays([7, 7, 7]), S.boxWays([1, 2, 3, 4])], [6, 3, 1, 24]);
  const d = [[1, 2, 3], [3, 2, 1], [7, 7, 7]];
  assert.deepEqual(plain(S.digitPoolTest(d, [[1], [2], [3, 7]])), { 3: 1, 1: 2 });
  const prizes = { straight: 500, box6way: 80, box3way: 160 };
  const st = S.digitLineTest([{ m: [1, 2, 3] }], d, prizes, false);
  assert.deepEqual([st.straight, st.boxed, st.total], [1, 0, 500]);
  const bx = S.digitLineTest([{ m: [1, 2, 3] }, { m: [7, 7, 7] }], d, prizes, true);
  assert.deepEqual([bx.straight, bx.boxed, bx.total], [1, 2, 660]); // two 6-way box wins + 777 exact
  let seed = 7;
  const rng = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  const picks = S.digitSmartPick({ prow: S.positions(d, 3), per: 3, quota: { hot: 1, seen: 1 }, rng, draws: 3 });
  assert.equal(picks.length, 3);
  for (const ps of picks) { assert.equal(new Set(ps.map((p) => p.n)).size, 3); assert.ok(ps.every((p) => p.reasons.length >= 2)); }
  assert.ok(picks[0].some((p) => p.reasons.some((x) => x.includes("most drawn"))));
});
