"""lotto/jackpot.py: jackpot won / rolled over, federal tax, annuity schedule; big-jackpot social post."""
import unittest
from decimal import Decimal

from lotto.jackpot import annuity_payments, federal_tax, jackpot_result
from tools.social_post import LIMITS, alert_post, render

GAME = {"payout": [{"tierKey": "5+1", "label": "5 + Powerball", "isJackpotTier": True},
                   {"tierKey": "5+0", "label": "5 + 0"}],
        "states": [{"code": "OH", "name": "Ohio"}, {"code": "FL", "name": "Florida"}]}


class JackpotResultTests(unittest.TestCase):
    def test_reported_winner_with_state(self):
        r = jackpot_result(GAME, {"jackpot": Decimal(900e6), "nextJackpot": Decimal(20e6),
                                  "winnersByTier": [{"tierKey": "5+1", "winnerCount": 1, "states": ["OH"]}]})
        self.assertTrue(r["won"])
        self.assertEqual(r["states"], ["Ohio"])
        self.assertIsNone(r["next"])

    def test_rollover_without_jackpot_tier_and_second_tier_states(self):
        # Mega Millions reports no jackpot-tier row when nobody won: the growing jackpot says so.
        r = jackpot_result(GAME, {"jackpot": Decimal(80e6), "nextJackpot": Decimal(90e6),
                                  "winnersByTier": [{"tierKey": "5+0", "winnerCount": 1, "states": ["FL"]}]})
        self.assertFalse(r["won"])
        self.assertEqual(r["next"], Decimal(90e6))
        self.assertEqual(r["others"], [{"tier": "Match 5", "count": 1, "states": ["Florida"]}])

    def test_drop_means_won_and_unknown_is_none(self):
        self.assertTrue(jackpot_result(GAME, {"jackpot": Decimal(300e6), "nextJackpot": Decimal(20e6)})["won"])
        self.assertIsNone(jackpot_result(GAME, {"jackpot": Decimal(20e6), "nextJackpot": Decimal(20e6)}))
        self.assertIsNone(jackpot_result(GAME, {"jackpot": None}))


class TaxTests(unittest.TestCase):
    def test_federal_brackets_2026(self):
        self.assertEqual(federal_tax(0), 0)
        self.assertAlmostEqual(federal_tax(12400), 1240)
        # Everything over $640,600 at 37%: the brackets below save a fixed amount versus a flat 37%.
        saving = 0.37 * 1e8 - federal_tax(1e8)
        self.assertAlmostEqual(saving, 0.37 * 2e8 - federal_tax(2e8), places=2)
        self.assertGreater(saving, 0)

    def test_annuity_sums_to_jackpot_and_grows_5_percent(self):
        p = annuity_payments(1e9)
        self.assertEqual(len(p), 30)
        self.assertAlmostEqual(sum(p), 1e9, places=0)
        self.assertAlmostEqual(p[1] / p[0], 1.05)


class AlertPostTests(unittest.TestCase):
    def test_alert_fits_and_is_keyed_per_drawing(self):
        e = {"kind": "alert", "url": "https://lotteryliveusa.com/powerball/#jackpot-2027-01-02", "id": "powerball",
             "link": "https://lotteryliveusa.com/powerball/", "game": "Powerball", "jackpot": "$1.2 Billion",
             "cash": "$540.3 Million", "when": "Saturday, January 2 at 10:59 PM EST", "tax_url": None}
        p = alert_post(e)
        self.assertLessEqual(len(render(p)), min(LIMITS.values()))
        self.assertEqual(p["key"], [e["url"]])
        self.assertIn("18+", render(p))
        self.assertNotRegex(render(p).lower(), r"\bbuy|ticket")


if __name__ == "__main__":
    unittest.main()
