"""Factorio map decoding on bytes built here, so it runs without the game or a save."""
import struct, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib import factorio_entities as fe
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

    def test_inventory(self):
        items = {1: ("item", "coal"), 2: ("ammo", "firearm-magazine"), 3: ("blueprint", "blueprint")}
        coal = struct.pack("<HBBB", 1, 1, 0, 50)
        big = struct.pack("<HBBBI", 1, 1, 0, 255, 600)
        ammo = struct.pack("<HBBQfBfB", 2, 1, 1, 77, 1.0, 0, 6.0, 20)
        chest = struct.pack("<H", 4) + coal + b"\0\0" + big + ammo + b"\xff\xff"
        self.assertEqual(fe.inventory(chest, 0, items), (4, 4, {"coal": 650, "firearm-magazine": 20}, len(chest)))
        plan = struct.pack("<HBB", 3, 1, 1) + b"\x07" * 30
        bag = struct.pack("<H", 2) + coal + plan
        self.assertEqual(fe.inventory(bag, 0, items, partial=True)[:3], (2, 1, {"coal": 50}))
        with self.assertRaises(ValueError):
            fe.inventory(bag, 0, items)

    def test_chunk_walk(self):
        kinds = {5: "tree", 6: "wall", 7: "resource"}
        head = lambda i, x, y: struct.pack("<HhhH", i, x, y, 0)
        wall = lambda unit: struct.pack("<BBQB", 1, 1, unit, 1) + b"\x09" * 9
        far = struct.pack("<HhiiH", 6, 0x7FFF, 2 * 8192 + 640, -8192 + 128, 0)
        body = (b"\0" * 4 + head(5, 256, 256) + b"\1\2\xff" + head(6, 128, 0) + wall(9) + far + wall(10)
                + head(7, 128, 128) + struct.pack("<IBB", 900, 0, 1))
        data = body + b"\0\0"
        found = [(i, x, y) for i, x, y, *_ in fe.Walker(data, kinds).chunk((2, -1), 0, len(body))]
        self.assertEqual(found, [(5, 16640, -7936), (6, 16768, -7936), (6, 17024, -8064), (7, 17152, -7936)])

    def test_graph_adds_up_to_its_total(self):
        def samples(values, running):
            one = struct.pack("<HBH", 1, 1, len(values)) + struct.pack(f"<{len(values)}fd", *values, running)
            return struct.pack("<I", 1) + one + bytes(8)
        ticks = 7200 * 3 + 10
        coarse = samples([5.0, 6.0, 7.0], 2.0) + samples([], 20.0) * 3
        total = bytes([1]) + struct.pack("<HBQ", 1, 1, 20) + b"\0\0"
        fe_ticks = 7200 * 299
        width, got = fe.history(b"\x55" * 9 + coarse + total, 9 + len(coarse), 3, "Q", fe_ticks)
        self.assertEqual((width, fe._named(got, {1: "coal"})), (7200, {"coal": [5, 6, 7, 2]}))
        wrong = bytes([1]) + struct.pack("<HBQ", 1, 1, 99) + b"\0\0"
        with self.assertRaises(fe.SaveError):
            fe.history(b"\x55" * 9 + coarse + wrong, 9 + len(coarse), 3, "Q", ticks * 90)

    def test_timeline(self):
        graph = {"width": 7200, "graph": {"iron-plate": [1] * 30 + [5]}}
        m = {"map": {"ticks": 7200 * 30 + 60, "items": []}, "live": {"graphs": {"items": graph}}}
        rows = [r for r in factorio._timeline_md(m) if r.startswith("| 0") or r.startswith("| 1 ")]
        self.assertEqual([r.split("|")[2].strip() for r in rows], ["15", "15", "5"])

    def test_achievement_counters(self):
        data = b"xx" + name("construct-with-robots-achievement") + name("you-are-doing-it-right") + struct.pack("<II", 12, 11)
        self.assertEqual(fe.achievements(data, 0), {"byRobots": 12, "byHand": 11})

    def test_names(self):
        self.assertEqual(factorio._names(["made-up-1", "made-up-2", "made-up-3", "other"], "technology"),
                         "Made up 1-3, Other")


if __name__ == "__main__":
    unittest.main()
