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
