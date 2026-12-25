"""Synthetic player record: amounts are differences from the starting inventory; values, spells, perks and skills are found."""
import struct, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib import skyrim_player as sp
from lib.common import Cur, SaveError
from readers import skyrim

SWORD, PERK, SPELL = 0x12EB7, 0xBABE4, 0x12FCD
pack = lambda fmt, *v: struct.pack("<" + fmt, *v)
form = lambda i: (0x400000 | i).to_bytes(3, "big")
ref = lambda c: int.from_bytes(c.raw(3), "big") & 0x3FFFFF


def size(value):
    kind = 0 if value < 64 else 1 if value < 16384 else 2
    return (value << 2 | kind).to_bytes((1, 2, 4)[kind], "little")


def record(odd=b""):
    """flags: inventory, animation, extra data. odd: extra data in front of the inventory."""
    items = [(0xF, 60, b""), (0xA, -10, b""), (0x5ACE4, 3, b""),
             (SWORD, 0, size(1) + size(2) + bytes([sp.WORN, sp.HEALTH]) + pack("f", 1.2))]
    now = b"".join(pack("IfB", i, v, 0) for i, v in ((24, 90), (25, 100), (26, 110)))
    base = b"".join(pack("If", i, 5 * i) for i in range(30))
    curve = b"".join(pack("fffI", 15, i, 100 + i, 0) for i in range(18))
    return b"".join((
        bytes(34), bytes(8), odd or size(0), size(len(items)), *(form(i) + pack("i", n) + (x or size(0)) for i, n, x in items),
        size(16588), bytes(16588), pack("fIB", 1, 0, 1), bytes(48), pack("I", 3), now, pack("I", 0), b"\xff" * 9,
        size(30), base, size(0), pack("I", 1), form(SPELL), b"\xff" * 9,
        size(1), form(PERK), b"\1", size(1), form(PERK), b"\xff" * 9,
        pack("ffI", 12.5, 200, 18), curve))


FLAGS = 0x02000000 | 0x20 | 0x10000000


class Skyrim(unittest.TestCase):
    def test_player(self):
        p = sp.player(record(), FLAGS, ref, 12.5, 200)
        self.assertEqual(p["unread"], [])
        bag = sp.carried(p["items"])
        self.assertEqual((bag[0xF][0], bag[0x5ACE4][0], bag[SWORD][0]), (200, 3, 1))
        self.assertNotIn(0xA, bag)  # all ten lockpicks gone
        self.assertAlmostEqual(bag[SWORD][1][0][sp.HEALTH][0], 1.2, 5)
        self.assertEqual((p["now"][24], p["base"][24], p["spells"], p["perks"]), (90, 120, [SPELL], [(PERK, 1)]))
        self.assertEqual(p["skills"][17], (17, 117))

    def test_unknown_extra_data(self):
        p = sp.player(record(size(1) + bytes([26]) + b"\xff" * 5), FLAGS, ref, 12.5, 200)
        self.assertEqual((p["unread"], sp.carried(p["items"])[0xF][0]), ([], 200))

    def test_damaged(self):
        p = sp.player(record()[:60], FLAGS, ref, 12.5, 200)
        self.assertEqual(len(p["unread"]), 4)
        with self.assertRaises(SaveError):
            sp.vsval(Cur(b"\2\0"))

    def test_names(self):
        self.assertEqual(skyrim.names()["skyrim.esm"][f"{SWORD:06X}"], "Iron Sword")


if __name__ == "__main__":
    unittest.main()
