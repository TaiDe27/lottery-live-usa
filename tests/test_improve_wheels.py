import importlib.util
import io
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("improve_wheels", Path(__file__).resolve().parents[1] / "backend" / "scripts" / "improve_wheels.py")
iw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(iw)

# The layout of the La Jolla Covering Repository's covers.json (Zenodo, CC BY 4.0).
SAMPLE = """{
"C(4,3,2)": [
\t[1,2,3],
\t[1,2,4],
\t[1,3,4]
],
"C(7,3,2)": [
\t[1,2,3],
\t[1,4,5],
\t[1,6,7],
\t[2,4,6],
\t[2,5,7],
\t[3,4,7],
\t[3,5,6]
],
"C(8,3,2)": [
\t[1,2,3]
]
}
"""


class CoversStreamTests(unittest.TestCase):
    def test_reads_only_wanted_designs(self):
        found = iw.read_covers(io.StringIO(SAMPLE), {"C(7,3,2)"})
        self.assertEqual(list(found), ["C(7,3,2)"])
        self.assertEqual(len(found["C(7,3,2)"]), 7)
        self.assertEqual(found["C(7,3,2)"][0], [1, 2, 3])

    def test_reads_the_last_design_and_bytes(self):
        found = iw.read_covers(io.BytesIO(SAMPLE.encode()), {"C(4,3,2)", "C(8,3,2)"})
        self.assertEqual(len(found["C(4,3,2)"]), 3)
        self.assertEqual(found["C(8,3,2)"], [[1, 2, 3]])

    def test_round_trip_encoding(self):
        self.assertEqual(iw.decode(iw.encode([[2, 0, 1]])), [[0, 1, 2]])


if __name__ == "__main__":
    unittest.main()
