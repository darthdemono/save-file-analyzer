"""Fixed-point scale, head counts and the population breakdown."""
import struct, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import paradox as P
from readers import victoria3 as V


class Victoria3(unittest.TestCase):
    def test_head_count_survives_the_decimal_scale(self):
        data = struct.pack("<HHHq", 0x2FD5, P.EQ, 0x0167, 1473)
        doc = P.Binary(data, scale=V.SCALE)
        self.assertEqual(V.heads(V.fields(doc, doc.root)[0x2FD5]), 1473)
        self.assertEqual(V.fields(P.Binary(data), P.Block((0, len(data))))[0x2FD5], round(1473 / 32768, 5))

    def test_breakdown_weights_by_pop_size(self):
        # size, workforce, literate, wealth, job
        rows = V.breakdown([(300, 100, 50, 10, "a"), (100, 100, 100, 30, "a"), (0, 0, 0, 0, "b")], 4)
        self.assertEqual(rows, [("a", 400, 100.0, 15.0, 75.0)])


if __name__ == "__main__":
    unittest.main()
