"""tools/social_post.py: post text, length limits and the posted-pages record."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.social_post import LIMITS, digest_posts, major_post, render

ROOT = Path(__file__).resolve().parents[1]


def entry(i, where="texas", game="Pick 3 Night", **kw):
    e = {"url": f"https://lotteryliveusa.com/{where}/g{i}/2027-01-01/", "id": f"g{i}", "day": "2027-01-01",
         "drawn": f"2027-01-01T{10 + i % 12:02d}:00:00-06:00", "where": where, "where_label": where.title(),
         "state_url": f"https://lotteryliveusa.com/{where}/", "game": f"{game} {i}", "numbers": "1-2-3, Fireball 4",
         "jackpot": None, "next_jackpot": None}
    e.update(kw)
    return e


class SocialPostTests(unittest.TestCase):
    def test_digests_fit_each_platform_and_count_the_rest(self):
        es = [entry(i) for i in range(30)]
        for name, limit in LIMITS.items():
            (p,) = digest_posts(es, limit)
            self.assertLessEqual(len(render(p)), limit, name)
            self.assertRegex(p["text"], r"\+\d+ more$")
            self.assertEqual(len(p["key"]), 30)
            self.assertIn("18+", render(p))

    def test_major_post_links_the_day_page_with_the_next_jackpot(self):
        p = major_post(entry(1, where="multi", game="Powerball", id="powerball", next_jackpot="$160 Million"))
        self.assertIn("Next jackpot: $160 Million", p["text"])
        self.assertTrue(render(p).splitlines()[-2].endswith("/2027-01-01/"))

    def test_first_run_records_everything_and_posts_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            days, posted = Path(d) / "days.json", Path(d) / "posted.txt"
            days.write_text(json.dumps([entry(1), entry(2)]))
            out = subprocess.run([sys.executable, "tools/social_post.py", "--days", str(days), "--posted", str(posted)],
                                 cwd=ROOT, capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"})
            self.assertIn("sent nothing", out.stdout)
            self.assertEqual(len(posted.read_text().split()), 2)
            days.write_text(json.dumps([entry(1), entry(2), entry(3)]))  # no accounts set up: recorded, not sent
            subprocess.run([sys.executable, "tools/social_post.py", "--days", str(days), "--posted", str(posted)],
                           cwd=ROOT, capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"})
            self.assertEqual(len(posted.read_text().split()), 3)


if __name__ == "__main__":
    unittest.main()
