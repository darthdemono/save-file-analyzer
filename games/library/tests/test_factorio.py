"""Factorio map decoding on bytes built here, so it runs without the game or a save."""
import struct, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib import factorio_map as fm
from readers import factorio


def name(text):
    return bytes([len(text)]) + text.encode()


class Map(unittest.TestCase):
    def test_id_tables(self):
        block = struct.pack("<H", 1) + name("custom-input") + struct.pack("<H", 1) + name("jump") + struct.pack("<H", 7)
        self.assertEqual(fm.id_tables(b"xx" + block + b"\xff" * 9), [{"custom-input": {7: "jump"}}])

    def test_ticks_after_a_zero_byte(self):
        tick = struct.pack("<Q", 7187958)
        self.assertEqual(fm.ticks_played(b"png\x00" + tick * 3 + b"\x1c\x10aquilo"), 7187958)

    def test_technologies(self):
        names = {1: "automation", 2: "steel-axe", 3: "oil-processing", 4: "mining-productivity-3"}
        data = bytes([1, 0, 1, 0]) + bytes([1, 0, 0, 1]) + struct.pack("<HI", 0, 64) + bytes([1, 0, 0, 1, 1, 0]) + bytes([1, 0, 2, 0])
        techs, end = fm._technologies(data, 0, names)
        self.assertEqual([t["levels"] for t in techs.values()], [1, 0, 0, 2])
        self.assertEqual((techs["steel-axe"]["crafted"], end), (64, len(data)))

    def test_statistic_pair(self):
        flow = lambda *rows: bytes([len(rows)]) + b"".join(struct.pack("<HBQ", i, 1, v) for i, v in rows)
        data = b"history" + flow((1, 100), (2, 5)) + flow((2, 3)) + b"\x00\x01"
        found = fm._pairs(data, 0, len(data), {1: "iron-plate", 2: "coal"}, False)
        self.assertEqual([(g, s) for _, g, s in found], [({"iron-plate": 100, "coal": 5}, {"coal": 3})])

    def test_names(self):
        self.assertEqual(factorio._names(["made-up-1", "made-up-2", "made-up-3", "other"], "technology"),
                         "Made up 1-3, Other")


if __name__ == "__main__":
    unittest.main()
