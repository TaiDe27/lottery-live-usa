// Run: node --test backend/tests/
const { test } = require("node:test");
const assert = require("node:assert/strict");
const wheel = require("../src/api/wheel");
const tables = require("../src/api/wheels-data.json");

const pb = { kind: "lotto", k: 5, lo: 1, hi: 69, price: 2, specialRange: [1, 26] };
const combos = (arr, k) => (k === 0 ? [[]] : arr.flatMap((x, i) => combos(arr.slice(i + 1), k - 1).map((c) => [x, ...c])));
const comb = (n, k) => { let r = 1; for (let i = 1; i <= k; i++) r = (r * (n - k + i)) / i; return Math.round(r); };

test("every precomputed abbreviated wheel really meets its guarantee", () => {
  for (const [k, byV] of Object.entries(tables)) {
    for (const [v, byG] of Object.entries(byV)) {
      for (const [g, lines] of Object.entries(byG)) {
        const [t, m] = g.split("-").map(Number);
        const sets = lines.map((code) => new Set([...code].map((c) => c.charCodeAt(0) - 65)));
        assert.ok(sets.every((s) => s.size === Number(k)), `k=${k} v=${v} ${g} line size`);
        const pool = Array.from({ length: Number(v) }, (_, i) => i);
        // Big tables are exhaustively verified when they are built (build_wheels.py / weak_verify.c); keep the test fast.
        if ((Number(v) > 14 && m > 4) || comb(Number(v), m) > 20000) continue;
        for (const ms of combos(pool, m)) {
          assert.ok(sets.some((s) => ms.filter((x) => s.has(x)).length >= t), `k=${k} v=${v} ${g} misses ${ms}`);
        }
      }
    }
  }
});

test("free full wheel lists every combination and rejects oversized pools", () => {
  const r = wheel.generate({ ...pb, pool: [1, 2, 3, 4, 5, 6, 7], type: "full", specials: [10] }, "free");
  assert.equal(r.count, 21);
  assert.ok(r.lines.every((l) => l.m.length === 5 && l.s[0] === 10));
  assert.equal(r.cost, 42);
  assert.throws(() => wheel.generate({ ...pb, pool: Array.from({ length: 20 }, (_, i) => i + 1), type: "full" }, "free"), /15,504 lines/);
});

test("paid features are rejected for lower tiers", () => {
  const pool = [1, 2, 3, 4, 5, 6, 7, 8];
  assert.throws(() => wheel.generate({ ...pb, pool, type: "key", keys: [1] }, "free"), (e) => e.status === 402 && e.extra.required === "gold");
  assert.throws(() => wheel.generate({ ...pb, pool, type: "full", filters: { sumMin: 10 } }, "free"), (e) => e.extra.required === "gold");
  assert.throws(() => wheel.generate({ ...pb, pool, type: "full", filters: { consecutiveMax: 2 } }, "gold"), (e) => e.extra.required === "platinum");
  assert.throws(() => wheel.generate({ ...pb, pool, type: "abbreviated", guarantee: "3-4" }, "gold"), (e) => e.extra.required === "platinum");
});

test("key wheel keeps the keys in every line; filters apply", () => {
  const r = wheel.generate({ ...pb, pool: [3, 9, 14, 22, 30, 41, 55, 60], type: "key", keys: [9, 41], filters: { oddMin: 2, oddMax: 3 } }, "gold");
  assert.ok(r.count > 0 && r.count < 20);
  assert.ok(r.lines.every((l) => l.m.includes(9) && l.m.includes(41)));
  assert.ok(r.lines.every((l) => { const odd = l.m.filter((n) => n % 2).length; return odd >= 2 && odd <= 3; }));
});

test("abbreviated wheel maps table positions onto the chosen numbers", () => {
  const pool = [2, 8, 15, 23, 31, 38, 44, 52, 60, 67];
  const r = wheel.generate({ ...pb, pool, type: "abbreviated", guarantee: "3-4", specials: [5, 9], specialMode: "each" }, "platinum");
  assert.equal(r.count, tables["5"]["10"]["3-4"].length);
  assert.ok(r.lines.every((l) => l.m.every((n) => pool.includes(n))));
  assert.deepEqual(r.lines.slice(0, 2).map((l) => l.s[0]), [5, 9]);
  assert.ok(r.probability > 0 && r.probability < 0.01);
});

test("positional wheel: straight count, box dedupe and coverage", () => {
  const d = { kind: "digits", digits: 3, price: 1 };
  const straight = wheel.generate({ ...d, positions: [[1, 2], [3], [4, 5, 6]] }, "free");
  assert.equal(straight.count, 6);
  assert.equal(straight.probability, 6 / 1000);
  const box = wheel.generate({ ...d, positions: [[1, 2, 3], [1, 2, 3], [1, 2, 3]], filters: { box: true } }, "gold");
  assert.equal(box.count, 10); // 1 all-distinct + 6 doubles + 3 triples as box sets
  assert.equal(box.probability, 27 / 1000);
  const singles = wheel.generate({ ...d, positions: [[1, 2, 3], [1, 2, 3], [1, 2, 3]], filters: { box: true, patterns: ["111"] } }, "platinum");
  assert.equal(singles.count, 1);
  assert.throws(() => wheel.generate({ ...d, positions: [[1], [2], [3]], filters: { box: true } }, "free"), (e) => e.extra.required === "gold");
});

test("Pick 7 (Lotto Max 7/52) abbreviated wheel uses the 7-number tables", () => {
  const lm = { kind: "lotto", k: 7, lo: 1, hi: 52, price: 1.5 };
  const pool = [1, 5, 9, 13, 17, 21, 25, 29, 33, 37, 41, 45];
  const r = wheel.generate({ ...lm, pool, type: "abbreviated", guarantee: "5-7" }, "platinum");
  assert.equal(r.count, tables["7"]["12"]["5-7"].length);
  assert.ok(r.lines.every((l) => l.m.length === 7 && l.m.every((n) => pool.includes(n))));
  assert.ok(r.probability > 0 && r.probability < 1);
});

test("Keno wheels: 8-10 spots on 1-80, 20 drawn; other spot sizes rejected", () => {
  const keno = { kind: "keno", k: 8, price: 1 };
  const pool = [3, 7, 11, 19, 24, 33, 41, 48, 52, 60, 66, 77];
  const r = wheel.generate({ ...keno, pool, type: "abbreviated", guarantee: "6-7" }, "platinum");
  assert.equal(r.count, tables["8"]["12"]["6-7"].length);
  assert.ok(r.lines.every((l) => l.m.length === 8 && l.s.length === 0));
  // At least 7 of 12 chosen numbers among 20 drawn from 80.
  assert.ok(Math.abs(r.probability - wheel.hypergeomAtLeast(80, 20, 12, 7)) < 1e-12);
  const full = wheel.generate({ ...keno, k: 10, pool: pool.slice(0, 11), type: "full" }, "free");
  assert.equal(full.count, 11);
  assert.throws(() => wheel.generate({ ...keno, k: 7, pool, type: "full" }, "free"), /Invalid game rules/);
  assert.throws(() => wheel.generate({ ...keno, pool: [0, ...pool], type: "full" }, "free"), /between 1 and 80/);
});

test("abbreviated pools may cover a whole number field; full wheels stay at 40", () => {
  const big = Array.from({ length: 45 }, (_, i) => i + 1);
  assert.throws(() => wheel.generate({ ...pb, pool: big, type: "full" }, "platinum"), /at most 40/);
  assert.throws(() => wheel.generate({ ...pb, pool: big, type: "abbreviated", guarantee: "4-4" }, "platinum"), (e) => e.code === "no_table");
});

test("special-ball games never promise a jackpot line; plain games still may", () => {
  const pool = [1, 2, 3, 4, 5, 6];
  for (const type of ["full", "key"]) {
    const r = wheel.generate({ ...pb, specialName: "Powerball", pool, keys: [1], type }, "gold");
    assert.doesNotMatch(r.guarantee, /jackpot line/i);
    assert.match(r.guarantee, /jackpot also requires the Powerball/);
  }
  const plain = wheel.generate({ kind: "lotto", k: 5, lo: 1, hi: 39, price: 1, pool, type: "full" });
  assert.match(plain.guarantee, /Jackpot line included/);
});

test("pool size by tier: over 20 needs Platinum; Platinum to 56 or the whole field", () => {
  const n = (len, from = 1) => Array.from({ length: len }, (_, i) => i + from);
  const keyReq = (pool) => ({ ...pb, pool, keys: [pool[0]], type: "key", filters: { sumMin: 1 } });
  assert.doesNotThrow(() => wheel.generate(keyReq(n(20)), "gold"));
  assert.throws(() => wheel.generate(keyReq(n(21)), "gold"), (e) => e.status === 402 && /over 20/.test(e.message));
  assert.throws(() => wheel.generate({ ...pb, pool: n(60), type: "abbreviated", guarantee: "2-5" }, "platinum"), /at most 56 numbers, or all 69/);
  assert.doesNotThrow(() => wheel.generate({ ...pb, pool: n(69), type: "abbreviated", guarantee: "2-5" }, "platinum"));
  assert.throws(() => wheel.generate({ ...pb, pool: n(69), type: "abbreviated", guarantee: "2-5" }, "gold"), (e) => e.status === 402);
});
