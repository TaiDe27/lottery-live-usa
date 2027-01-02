"""Day pages (lotto/draws.py): which draws get one, and the history facts each shows."""
import unittest
from datetime import datetime
from unittest import mock
from zoneinfo import ZoneInfo

from lotto import draws

CT = ZoneInfo("America/Chicago")


def draw(day: str, nums, special=()):
    return {"drawDate": datetime.strptime(day + " 22:12", "%Y-%m-%d %H:%M").replace(tzinfo=CT),
            "mainNumbers": list(nums), "specialNumbers": list(special)}


def game(**kw):
    g = {"id": "tx-pick3-night", "cls": "digits", "path": "/texas/pick-3-night/", "hub": None, "bet_main": None,
         "payout": [], "draw_prizes": None}
    g.update(kw)
    return g


class DayPageTests(unittest.TestCase):
    def pages(self, g, hist, today=None):
        g["drawings"] = list(reversed(hist))
        with mock.patch.object(draws, "_history", return_value=hist):
            return draws.game_day_pages(g, today)

    def test_old_days_redirect_to_the_year_page_then_go(self):
        from datetime import date
        g = game(x={"years": [{"year": 2026}]})
        hist = [draw("2026-12-01", (1, 2, 3)), draw("2026-12-02", (4, 5, 6)), draw("2027-12-03", (7, 8, 9))]
        ps = self.pages(g, hist, today=date(2027, 12, 2))  # keeps 2026-12-02 onward
        live = [p for p in ps if not p.get("retired")]
        old = [p for p in ps if p.get("retired")]
        self.assertEqual([p["day"].isoformat() for p in live], ["2026-12-02", "2027-12-03"])
        self.assertNotIn("prev", live[0])
        self.assertEqual([(p["path"], p["target"]) for p in old], [("/texas/pick-3-night/2026-12-01/", "/texas/pick-3-night/2026/")])
        ps = self.pages(g, hist, today=date(2028, 12, 1))  # (2028 is a leap year) a year after expiry the redirect is gone too
        self.assertEqual([p["path"] for p in ps if p.get("retired")], ["/texas/pick-3-night/2026-12-02/"])

    def test_only_draws_from_first_day_on_get_pages(self):
        hist = [draw("2026-11-30", (1, 2, 3)), draw("2026-12-01", (4, 5, 6)), draw("2026-12-02", (7, 8, 9))]
        ps = self.pages(game(), hist)
        self.assertEqual([p["path"] for p in ps], ["/texas/pick-3-night/2026-12-01/", "/texas/pick-3-night/2026-12-02/"])
        self.assertIs(ps[0]["next"], ps[1])
        self.assertIs(ps[1]["prev"], ps[0])
        self.assertNotIn("prev", ps[0])

    def test_digits_count_earlier_exact_and_box_matches(self):
        hist = [draw("2026-11-20", (1, 9, 7)), draw("2026-11-25", (7, 9, 1)), draw("2026-12-05", (1, 9, 7))]
        r = self.pages(game(), hist)[0]["draws"][0]
        self.assertEqual([d.isoformat() for d in r["straight_before"]], ["2026-11-20"])
        self.assertEqual([d.isoformat() for d in r["box_before"]], ["2026-11-20", "2026-11-25"])
        self.assertEqual(r["n_before"], 2)

    def test_lotto_gaps_count_draws_since_each_number(self):
        g = game(cls="lotto", path="/powerball/", pick={"mainRangeLower": 1, "mainRangeUpper": 69})
        hist = [draw("2026-11-28", (1, 2, 3, 4, 5), (10,)), draw("2026-11-30", (1, 6, 7, 8, 9), (11,)),
                draw("2026-12-02", (1, 2, 20, 30, 40), (10,))]
        with mock.patch.object(draws, "pool_range", return_value=(1, 69)), \
             mock.patch.object(draws, "draw_row_facts", return_value={}):
            r = self.pages(g, hist)[0]["draws"][0]
        gaps = {x["n"]: x for x in r["gaps"]}
        self.assertEqual(gaps[1]["ago"], 1)
        self.assertEqual(gaps[2]["ago"], 2)
        self.assertIsNone(gaps[20]["last"])
        self.assertEqual(r["special_gaps"][0]["ago"], 2)

    def test_games_drawn_many_times_a_day_get_none(self):
        hist = [draw("2026-12-03", (i,)) for i in range(3)]
        for i, d in enumerate(hist):
            d["drawDate"] = d["drawDate"].replace(hour=10 + i)
        self.assertEqual(self.pages(game(cls="pop"), hist), [])

    def test_hub_sessions_and_bet_copies_get_none(self):
        hist = [draw("2026-12-03", (1, 2, 3))]
        self.assertEqual(self.pages(game(hub={"path": "/x/"}), hist), [])
        self.assertEqual(self.pages(game(bet_main={"path": "/x/"}), hist), [])


if __name__ == "__main__":
    unittest.main()
