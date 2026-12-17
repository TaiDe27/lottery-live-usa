import unittest

from build import prize_floors


def game(payout):
    return {"payout": payout}


class PrizeFloorTests(unittest.TestCase):
    def test_floor_reads_match_without_special(self):
        payout = [{"tierKey": "5+1", "isJackpotTier": True}, {"tierKey": "5+0", "basePrize": 1000000},
                  {"tierKey": "3+0", "basePrize": 7}, {"tierKey": "2+1", "basePrize": 7}]
        floors = prize_floors(game(payout), 5)
        self.assertEqual(floors[3], "$7")
        self.assertEqual(floors[2], "$0")  # 2 white balls pay only with the Powerball
        self.assertEqual(floors[5], "$1 Million")

    def test_floor_key_formats_and_pari_mutuel(self):
        self.assertEqual(prize_floors(game([{"tierKey": "3of4", "basePrize": 20}]), 4)[3], "$20")
        self.assertEqual(prize_floors(game([{"tierKey": "3", "basePrize": None}]), 4)[3], "Varies")
        self.assertEqual(prize_floors(game([{"tierKey": "4", "isJackpotTier": True}]), 4)[4], "Jackpot")

    def test_top_tier_only_table_is_unavailable_not_zero(self):
        # Many games' payout data lists only the jackpot tier; lower matches are unknown, not $0.
        floors = prize_floors(game([{"tierKey": "5", "isJackpotTier": True}]), 5)
        self.assertEqual(floors[3], "Prize table unavailable")
        self.assertEqual(floors[5], "Jackpot")

    def test_missing_payout_table_is_not_zero(self):
        self.assertIsNone(prize_floors(game([]), 5))


DATA = __import__("pathlib").Path(__file__).resolve().parents[1].parent / "Lotto-Live-Data"


@unittest.skipUnless((DATA / "data").exists(), "needs the Lotto-Live-Data checkout next to this repo")
class StatePriceTests(unittest.TestCase):
    def test_national_and_state_prices(self):
        from datetime import datetime, timezone
        from pathlib import Path
        from build import wheel_games
        from lotto.model import Site
        site = Site(DATA, Path(__file__).resolve().parents[1] / "data" / "states.json", now=datetime.now(timezone.utc))
        games = {g["id"]: g for g in wheel_games(site)["lotto"]}
        pb, mm = games["powerball"], games["mega-millions"]
        self.assertEqual(pb["price"], 2)
        self.assertEqual(pb["statePrices"]["ID"], {"price": 3.0, "includes": "Power Play"})
        self.assertEqual(pb["statePrices"]["MT"], {"price": 3.0, "includes": "Power Play"})
        self.assertNotIn("AZ", pb["statePrices"])
        self.assertEqual(mm["price"], 5)
        self.assertEqual(mm["priceIncludes"], "built-in multiplier")


if __name__ == "__main__":
    unittest.main()
