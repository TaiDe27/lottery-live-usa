"""Last-night labels, draw times from published schedules, per-draw prize rows and claim-deadline data."""
import json
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from lotto.content import CLAIM_DATA, claim_rows, draw_prize_rows, draw_winners_total, last_night, when_label
from lotto.model import schedule_time, snap_to_schedule, with_schedule_time

ET = ZoneInfo("America/New_York")
PT = ZoneInfo("America/Los_Angeles")
PHX = ZoneInfo("America/Phoenix")
ROOT = Path(__file__).resolve().parents[1]


class ScheduleTimeTests(unittest.TestCase):
    def test_parses_12_and_24_hour_times_with_zone(self):
        self.assertEqual(schedule_time("Daily 13:58 ET"), (13, 58, "America/New_York"))
        self.assertEqual(schedule_time("Daily ~9:50 PM ET"), (21, 50, "America/New_York"))
        self.assertEqual(schedule_time("Nightly at 11:15 PM Eastern Time."), (23, 15, "America/New_York"))
        self.assertEqual(schedule_time("Mon-Sat 12:59 CT"), (12, 59, "America/Chicago"))
        self.assertEqual(schedule_time("Daily 6:30 PM"), (18, 30, None))

    def test_several_times_or_none_gives_up(self):
        self.assertIsNone(schedule_time("Monday, Wednesday and Saturday at 10:59 PM Eastern Time (9:59 PM Central Time)"))
        self.assertIsNone(schedule_time("Twice daily"))
        self.assertIsNone(schedule_time(None))

    def test_keeps_date_and_converts_zone(self):
        # Arizona Triple Twist: "~21:00 CT" is 8:00 PM in Phoenix, on the same date.
        d = {"drawDate": datetime(2026, 12, 23, 19, 0, tzinfo=PHX)}
        with_schedule_time([d], "Daily ~21:00 CT", "America/Phoenix")
        self.assertEqual(d["drawDate"], datetime(2026, 12, 23, 20, 0, tzinfo=PHX))

    def test_moves_anchor_to_real_time(self):
        # Delaware Play 3 Day was anchored at 7 PM; it is drawn at 1:58 PM.
        d = {"drawDate": datetime(2026, 12, 23, 19, 0, tzinfo=ET)}
        with_schedule_time([d], "Daily 13:58 ET", "America/New_York")
        self.assertEqual((d["drawDate"].hour, d["drawDate"].minute), (13, 58))
        self.assertEqual(d["drawDate"].date().isoformat(), "2026-12-23")


class SnapTests(unittest.TestCase):
    def test_multi_session_game_snaps_each_draw(self):
        ds = [{"drawDate": datetime(2026, 12, 23, 13, 0, tzinfo=ET)}, {"drawDate": datetime(2026, 12, 23, 19, 0, tzinfo=ET)}]
        snap_to_schedule(ds, "Daily 12:59 PM (Midday) / 7:29 PM (Evening) ET", "America/New_York")
        self.assertEqual([(d["drawDate"].hour, d["drawDate"].minute) for d in ds], [(12, 59), (19, 29)])

    def test_far_times_are_left_alone(self):
        ds = [{"drawDate": datetime(2026, 12, 23, 9, 0, tzinfo=ET)}]
        snap_to_schedule(ds, "Daily 7:29 PM ET", "America/New_York")
        self.assertEqual(ds[0]["drawDate"].hour, 9)


class WhenLabelTests(unittest.TestCase):
    now = datetime(2026, 12, 24, 2, 30, tzinfo=ET)  # 11:30 PM Dec 23 in California

    def test_labels_in_the_draws_own_zone(self):
        self.assertEqual(when_label(datetime(2026, 12, 23, 18, 30, tzinfo=PT), self.now), "Tonight's")
        self.assertEqual(when_label(datetime(2026, 12, 23, 13, 0, tzinfo=PT), self.now), "Today's")
        self.assertEqual(when_label(datetime(2026, 12, 22, 18, 30, tzinfo=PT), self.now), "Last night's")
        self.assertEqual(when_label(datetime(2026, 12, 23, 23, 0, tzinfo=ET), self.now), "Last night's")
        self.assertEqual(when_label(datetime(2026, 12, 23, 12, 29, tzinfo=ET), self.now), "Yesterday's")
        self.assertIsNone(when_label(datetime(2026, 12, 21, 18, 30, tzinfo=PT), self.now))


def _game():
    payout = [{"tierKey": "straight", "label": "Straight", "pariMutuel": True},
              {"tierKey": "box", "label": "Box", "pariMutuel": True}]
    drawings = [{"drawDate": datetime(2026, 12, 23, 18, 30, tzinfo=PT), "mainNumbers": [0, 5, 5], "specialNumbers": []},
                {"drawDate": datetime(2026, 12, 22, 18, 30, tzinfo=PT), "mainNumbers": [9, 5, 5], "specialNumbers": []},
                {"drawDate": datetime(2026, 12, 21, 18, 30, tzinfo=PT), "mainNumbers": [1, 2, 3], "specialNumbers": []}]
    prizes = {"2026-12-22": {"straight": {"prize": 555.0, "winners": 47}, "box": {"prize": 176.0, "winners": 44}},
              "2026-12-21": {"straight": {"prize": 0, "winners": 0}}}
    return {"payout": payout, "drawings": drawings, "draw_prizes": prizes, "shape": "numeric", "pick": None, "id": "x"}


class PrizeRowTests(unittest.TestCase):
    def test_rows_and_totals(self):
        g = _game()
        rows = draw_prize_rows(g, "2026-12-22")
        self.assertEqual([(r["label"], r["prize"], r["winners"]) for r in rows], [("Straight", "$555", "47"), ("Box", "$176", "44")])
        self.assertEqual(draw_winners_total(g, "2026-12-22"), 91)
        self.assertEqual(draw_prize_rows(g, "2026-12-23"), [])
        self.assertIsNone(draw_winners_total(g, "2026-12-23"))

    def test_pari_mutuel_tier_nobody_won(self):
        self.assertEqual(draw_prize_rows(_game(), "2026-12-21")[0]["prize"], "No winner")

    def test_last_night_stops_at_older_draws(self):
        ln = last_night(_game(), datetime(2026, 12, 24, 2, 30, tzinfo=ET))
        self.assertEqual([r["label"] for r in ln], ["Tonight's", "Last night's"])
        self.assertEqual(ln[1]["winners"], 91)


class ClaimDataTests(unittest.TestCase):
    def test_every_lottery_state_has_a_valid_period(self):
        states = json.loads((ROOT / "data" / "states.json").read_text())
        no_lottery = {"AK", "AL", "HI", "NV", "UT"}
        for s in states:
            if s["code"] in no_lottery:
                continue
            self.assertIn(s["code"], CLAIM_DATA["states"], s["name"])
        for code, c in CLAIM_DATA["states"].items():
            self.assertTrue(c["periods"], code)
            for p in c["periods"]:
                self.assertEqual(len([k for k in ("days", "months", "years") if k in p]), 1, code)
                if "days" in p:
                    self.assertTrue(30 <= p["days"] <= 400, code)

    def test_summary_text(self):
        rows = {r["state"]["code"]: r for r in claim_rows([{"code": "MD", "name": "Maryland"}, {"code": "NY", "name": "New York"},
                                                           {"code": "MT", "name": "Montana"}, {"code": "IA", "name": "Iowa"}])}
        self.assertEqual(rows["MD"]["summary"], "182 days")
        self.assertEqual(rows["NY"]["summary"], "1 year")
        self.assertEqual(rows["MT"]["summary"], "6 months")
        self.assertEqual(rows["IA"]["periods"][0]["text"], "90 days")


if __name__ == "__main__":
    unittest.main()
