import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("improve_wheels", Path(__file__).resolve().parents[1] / "backend" / "scripts" / "improve_wheels.py")
iw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(iw)


class LjcrParserTests(unittest.TestCase):
    PAGE = "<html><body><h1>C(7,3,2) = 7</h1><pre>\n1 2 3\n1 4 5\n1 6 7\n2 4 6\n2 5 7\n3 4 7\n3 5 6\n</pre><p>7 3 2</p></body></html>"

    def test_parses_one_based_lines_to_pool_positions(self):
        lines = iw.parse_ljcr(self.PAGE, 7, 3)
        self.assertEqual(len(lines), 7)  # only the <pre> design, not the "7 3 2" footer
        self.assertIn([0, 1, 2], lines)

    def test_rejects_numbers_outside_the_pool(self):
        self.assertEqual(iw.parse_ljcr("<pre>1 2 30\n</pre>", 7, 3), [])

    def test_round_trip_encoding(self):
        self.assertEqual(iw.decode(iw.encode([[2, 0, 1]])), [[0, 1, 2]])


if __name__ == "__main__":
    unittest.main()
