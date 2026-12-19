"""build.py prize_spreads(): what all the lines of a wheel win together, from data/wheel-stats.json,
checked against a brute force over every draw for a few small tables."""
import itertools
import json
import unittest
from pathlib import Path

import build

ROOT = Path(__file__).resolve().parent.parent
POWERBALL = {"id": "powerball", "k": 5, "floors": {1: "$0", 2: "$0", 3: "$7", 4: "$100", 5: "$1 Million"}}
PICK6 = {"id": "pick6", "k": 6, "floors": {1: "Prize table unavailable", 2: "Prize table unavailable", 3: "$2", 4: "$25", 5: "$1,000", 6: "Jackpot"}}


def brute(k, v, g, prizes):
    lines = [[ord(c) - 65 for c in l] for l in json.loads((ROOT / "backend/src/api/wheels-data.json").read_text())[str(k)][str(v)][g]]
    m = int(g.split("-")[1])
    totals, no_top = [], []
    for s in itertools.combinations(range(v), m):
        s = set(s)
        hits = [len(s & set(l)) for l in lines]
        tot = sum(prizes.get(h, 0) for h in hits)
        totals.append(tot)
        if k not in hits:
            no_top.append(tot)
    return min(totals), round(sum(no_top) / len(no_top)), max(totals), 1 - len(no_top) / len(totals)


@unittest.skipUnless((ROOT / "data/wheel-stats.json").exists(), "run build_wheel_stats.py first")
class PrizeSpreadTests(unittest.TestCase):
    def test_matches_brute_force(self):
        r = build.prize_spreads([POWERBALL])
        sp = r["spreads"][r["ids"]["powerball"]]
        prizes = {3: 7, 4: 100, 5: 1_000_000}
        for v, g in [(10, "4-5"), (10, "4-4"), (12, "3-4"), (9, "3-3")]:
            mn, avg, mx, top = brute(5, v, g, prizes)
            got = sp[f"{v}-{g}"]
            self.assertEqual(got[:3], [mn, avg, mx], (v, g))
            self.assertAlmostEqual(got[4], top, places=6)
        self.assertEqual(sp["10-4-5"][:3], [142, 186, 1000042])

    def test_unfixed_prizes(self):
        r = build.prize_spreads([PICK6])
        got = r["spreads"][r["ids"]["pick6"]]["10-5-6"]
        self.assertEqual(got[3], "Jackpot")  # the best draws reach the jackpot: named, not summed
        self.assertIsNone(got[1])            # unknown low tiers: no average
        self.assertEqual(build.prize_value("$1 Million"), 1e6)
        self.assertIsNone(build.prize_value("Share of prize pool"))


if __name__ == "__main__":
    unittest.main()
