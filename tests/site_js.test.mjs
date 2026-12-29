// Run: node --test tests/  — checks the browser checker/quick-pick ports against the app's rules.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const ctx = { window: {}, crypto: globalThis.crypto, URLSearchParams };
vm.runInNewContext(readFileSync(new URL("../static/js/site.js", import.meta.url), "utf8"), ctx);
const { match, quickPick } = ctx.window.LottoLive;

const powerball = {
  id: "powerball", kind: "combinationMatch", hasMultiplier: true,
  pick: { mainCount: 5, mainRangeLower: 1, mainRangeUpper: 69, mainMustBeUnique: true, specialCount: 1, specialRangeLower: 1, specialRangeUpper: 26 },
  payout: [
    { k: "5+1", p: null, j: true }, { k: "5+0", p: 1000000, j: false, m: { 2: 2000000, 10: 2000000 } },
    { k: "3+1", p: 100, j: false, m: { 2: 200, 10: 1000 } }, { k: "0+1", p: 4, j: false, m: null },
  ],
};
const pbDraw = { m: [18, 31, 43, 51, 62], s: [12], x: 2, j: 114000000 };

test("combination: jackpot, multiplier override and no-prize", () => {
  assert.equal(match(powerball, { main: [18, 31, 43, 51, 62], special: [12] }, pbDraw, {}).prize, 114000000);
  assert.equal(match(powerball, { main: [18, 31, 43, 1, 2], special: [12] }, pbDraw, { multiplier: true }).prize, 200);
  assert.equal(match(powerball, { main: [1, 2, 3, 4, 5], special: [12] }, pbDraw, { multiplier: true }).prize, 8);
  assert.equal(match(powerball, { main: [18, 2, 3, 4, 5], special: [1] }, pbDraw, {}).won, false);
});

const daily3 = {
  id: "ca-daily3-midday", kind: "positionalDigits",
  pick: { mainCount: 3, mainRangeLower: 0, mainRangeUpper: 9, mainMustBeUnique: false, specialCount: 0 },
  matchRule: { straightTierKey: "straight", boxTierKeysByWayCount: { 3: "box3way", 6: "box6way" } },
  payout: [{ k: "straight", p: 500 }, { k: "box3way", p: 160 }, { k: "box6way", p: 80 }],
};

test("positional digits: straight, 6-way and 3-way box", () => {
  assert.equal(match(daily3, { main: [1, 2, 3] }, { m: [1, 2, 3], s: [] }, {}).prize, 500);
  assert.equal(match(daily3, { main: [3, 2, 1] }, { m: [1, 2, 3], s: [] }, {}).prize, 80);
  assert.equal(match(daily3, { main: [1, 1, 2] }, { m: [2, 1, 1], s: [] }, {}).prize, 160);
  assert.equal(match(daily3, { main: [1, 2, 4] }, { m: [1, 2, 3], s: [] }, {}).won, false);
});

test("positional digits with add-on substitutes one drawn digit only when bought", () => {
  const pa = { ...daily3, kind: "positionalDigitsWithAddOn",
    matchRule: { straightTierKey: "straight", boxTierKeysByWayCount: { 3: "box3way" }, addOnStraightTierKey: "straight-addon", addOnBoxTierKeysByWayCount: { 3: "box3way-addon" } },
    payout: [{ k: "straight" }, { k: "box3way" }, { k: "straight-addon", l: "Straight w/ add-on" }, { k: "box3way-addon" }] };
  const draw = { m: [1, 2, 3], s: [], a: 7 };
  assert.equal(match(pa, { main: [1, 7, 3] }, draw, {}).won, false);
  const r = match(pa, { main: [1, 7, 3] }, draw, { addOn: true });
  assert.equal(r.won, true);
  assert.equal(r.tier.k, "straight-addon");
});

test("membership pick wins when the single drawn number was played", () => {
  const pop = { kind: "membershipPick", pick: { mainCount: 15, mainRangeLower: 1, mainRangeUpper: 15 }, payout: [] };
  assert.equal(match(pop, { main: [3, 9] }, { m: [9], s: [] }, {}).won, true);
  assert.equal(match(pop, { main: [3] }, { m: [9], s: [] }, {}).won, false);
});

test("bulls-eye uses the b tier only when a matched number is the bulls-eye", () => {
  const mo = { kind: "bullseyeMatch", pick: { mainCount: 6, mainRangeLower: 1, mainRangeUpper: 42, mainMustBeUnique: true, specialCount: 0 },
    payout: [{ k: "6", j: true }, { k: "5b", p: 1500 }, { k: "5", p: 750 }, { k: "2b", p: 2 }, { k: "3", p: 3 }] };
  const draw = { m: [1, 2, 3, 4, 5, 6], s: [], b: 2, j: 3300000 };
  assert.equal(match(mo, { main: [1, 2, 3, 4, 5, 40] }, draw, {}).prize, 1500);
  assert.equal(match(mo, { main: [1, 3, 4, 5, 6, 40] }, draw, {}).prize, 750);
  assert.equal(match(mo, { main: [2, 6, 30, 31, 32, 33] }, draw, {}).prize, 2);
  assert.equal(match(mo, { main: [1, 6, 30, 31, 32, 33] }, draw, {}).won, false);
  assert.equal(match(mo, { main: [1, 2, 3, 4, 5, 6] }, draw, {}).prize, 3300000);
});

test("quick picks follow pool, uniqueness and ordering rules", () => {
  for (let i = 0; i < 300; i++) {
    const pb = quickPick(powerball);
    assert.equal(new Set(pb.main).size, 5);
    assert.deepEqual([...pb.main], [...pb.main].sort((a, b) => a - b));
    assert.ok(pb.main.every((n) => n >= 1 && n <= 69) && pb.special[0] >= 1 && pb.special[0] <= 26);
    const d = quickPick(daily3);
    assert.ok(d.main.length === 3 && d.main.every((n) => n >= 0 && n <= 9) && d.special.length === 0);
  }
});

test("shared check links: only valid numbers for the game are accepted", () => {
  const { readShared } = ctx.window.LottoLive;
  const pb = { ...powerball, draws: [{ t: "Sat, Dec 26, 2026" }, { t: "Wed, Dec 23, 2026" }] };
  const ok = readShared(pb, "#n=4-12-33-41-60&s=7&x=1&d=Wed%2C+Dec+23%2C+2026");
  assert.deepEqual([...ok.main], [4, 12, 33, 41, 60]);
  assert.deepEqual([...ok.special], [7]);
  assert.equal(ok.multiplier, true);
  assert.equal(ok.draw, "1");
  assert.equal(readShared(pb, "#n=4-12-33-41-60&s=7&d=Mon").draw, "all");  // unknown draw: check all
  assert.equal(readShared(pb, "#n=4-12-33-41-70&s=7"), null);              // out of range
  assert.equal(readShared(pb, "#n=4-12-33-41&s=7"), null);                 // too few
  assert.equal(readShared(pb, "#n=4-12-33-41-60"), null);                  // special missing
  assert.equal(readShared(pb, "#n=4-12-<img>-41-60&s=7"), null);           // not a number
  assert.equal(readShared(pb, "#n=4-12-33-41-60&s=7&z=1"), null);          // unknown key
  assert.equal(readShared(pb, "#powerball"), null);                        // ordinary anchor
  const d3 = { id: "d3", kind: "positionalDigits", pick: { mainCount: 3, mainRangeLower: 0, mainRangeUpper: 9, mainMustBeUnique: false, specialCount: 0 }, draws: [] };
  assert.deepEqual([...readShared(d3, "#n=0-0-7").main], [0, 0, 7]);
  assert.equal(readShared(d3, "#n=0-0-7&s=1"), null);
});
