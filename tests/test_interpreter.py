import unittest
from decimal import Decimal

from lotto.interpreter import make_drawings, parse_money
from lotto.model import format_money, format_odds

POWERBALL_RULE = {
    "shape": "numeric", "mainNumbersField": "white_balls", "multiplierField": "power_play",
    "specialNumbers": {"field": "red_ball", "wrapScalar": True},
    "drawDate": {"field": "draw_date", "dateFormat": "EEE, MMM d, yyyy", "timeZoneIdentifier": "America/New_York",
                 "anchorHour": 22, "anchorMinute": 59},
    "jackpot": {"source": "previousEntryLookback", "field": "next_drawing.estimated_jackpot", "moneyFormat": "compactWords"},
    "nextJackpot": {"source": "directField", "field": "next_drawing.estimated_jackpot", "moneyFormat": "compactWords"},
    "winnersByTier": {"mode": "dictionaryByTierName", "field": "winners_by_tier", "countMode": "plain",
                      "tierKeyRemap": {"Powerball JACKPOT": "{mainCount}+1"}},
}


class InterpreterTests(unittest.TestCase):
    def test_numeric_entry_with_lookback_jackpot(self):
        entries = [
            {"draw_date": "Wed, Nov 18, 2026", "white_balls": [18, 31, 43, 51, 62], "red_ball": 12, "power_play": 2,
             "next_drawing": {"estimated_jackpot": "114 Million"},
             "winners_by_tier": {"Powerball JACKPOT": {"states": ["CA"]}}},
            {"draw_date": "Mon, Nov 16, 2026", "white_balls": [1, 2, 3, 4, 5], "red_ball": "7",
             "next_drawing": {"estimated_jackpot": "$1.5 Billion"}},
        ]
        latest, older = make_drawings(entries, POWERBALL_RULE)
        self.assertEqual(latest["mainNumbers"], [18, 31, 43, 51, 62])
        self.assertEqual(latest["specialNumbers"], [12])
        self.assertEqual(latest["multiplier"], 2)
        self.assertEqual(latest["jackpot"], Decimal("1500000000"))
        self.assertEqual(latest["nextJackpot"], Decimal("114000000"))
        self.assertEqual(latest["drawDate"].hour, 22)
        self.assertEqual(latest["winnersByTier"], [{"tierKey": "5+1", "winnerCount": 1, "states": ["CA"]}])
        self.assertIsNone(older["jackpot"])
        self.assertEqual(older["specialNumbers"], [7])

    def test_session_filter_and_scalar_main_number(self):
        rule = {"shape": "numeric", "mainNumbersField": "number", "sessionFilter": {"field": "session", "equals": "evening"},
                "drawDate": {"field": "draw_date", "dateFormat": "yyyy-MM-dd", "timeZoneIdentifier": "America/Chicago",
                             "anchorHourBySession": {"evening": 21, "midday": 12}, "sessionField": "session"}}
        entries = [{"draw_date": "2026-11-18", "session": "evening", "number": "10"},
                   {"draw_date": "2026-11-18", "session": "midday", "number": 4},
                   {"draw_date": "not a date", "session": "evening", "number": 3}]
        drawings = make_drawings(entries, rule)
        self.assertEqual(len(drawings), 1)
        self.assertEqual(drawings[0]["mainNumbers"], [10])
        self.assertEqual(drawings[0]["drawDate"].hour, 21)

    def test_team_pick_parenthetical_winner_count(self):
        rule = {"shape": "teamPick", "winningTeamsField": "teams",
                "drawDate": {"field": "d", "dateFormat": "yyyy-MM-dd", "timeZoneIdentifier": "America/New_York", "anchorHour": 22},
                "winnersByTier": {"mode": "dictionaryByTierName", "field": "w", "countMode": "parenthetical"}}
        [d] = make_drawings([{"d": "2026-11-08", "teams": ["ATL", "CAR"], "w": {"8+1": {"states": ["KS (2)", "KY"]}}}], rule)
        self.assertEqual(d["winningTeams"], ["ATL", "CAR"])
        self.assertEqual(d["winnersByTier"][0]["winnerCount"], 3)

    def test_money_formats(self):
        self.assertEqual(parse_money("$1 Million a Year for Life", "leadingNumber"), Decimal("1000000"))
        self.assertEqual(parse_money("$500,000", "compactWords"), Decimal("500000"))
        self.assertEqual(parse_money(4933544, "decimal"), Decimal("4933544"))
        self.assertIsNone(parse_money("TBD", "compactWords"))

    def test_display_formatting(self):
        self.assertEqual(format_money(Decimal("1500000000")), "$1.5 Billion")
        self.assertEqual(format_money(Decimal("47700000")), "$47.7 Million")
        self.assertEqual(format_money(Decimal("250000")), "$250,000")
        self.assertEqual(format_odds("292,201,338.00"), "1 in 292,201,338")


if __name__ == "__main__":
    unittest.main()
