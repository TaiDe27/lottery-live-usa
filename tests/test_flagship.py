"""Citable data pages: the chi-square p-values against textbook values, and the report helpers on small inputs."""
import unittest

from lotto.flagship import _gammq, chi_square, verdict


class ChiSquareTest(unittest.TestCase):
    def test_p_values_match_tables(self):
        # Critical values from standard chi-square tables (p = 0.05 and 0.01).
        for df, stat, p in [(1, 3.841, 0.05), (9, 16.919, 0.05), (27, 40.113, 0.05), (68, 88.250, 0.05), (2, 9.210, 0.01)]:
            self.assertAlmostEqual(_gammq(df / 2, stat / 2), p, places=3)

    def test_fair_counts_are_random(self):
        t = chi_square([100] * 10, [100] * 10)
        self.assertEqual(t["stat"], 0)
        self.assertEqual(t["verdict"], "consistent with random")

    def test_lopsided_counts_are_flagged(self):
        self.assertEqual(chi_square([200] + [100] * 9, [110] * 10)["verdict"], "far from random")
        self.assertEqual(verdict(0.03), "a little unusual")


if __name__ == "__main__":
    unittest.main()
