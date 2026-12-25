"""The sequential slot walk, on a built slot: no real ER save lives in the repo."""

import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sl2 import er  # noqa: E402

DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "db_er")
STATS = (15, 10, 11, 14, 13, 9, 9, 7)  # a fresh Vagabond, level 9


def built_slot():
    s = bytearray(0x280010)
    struct.pack_into("<I", s, 16, 151)
    pgd = er.ER_GAITEM_START + er.ER_GAITEM_COUNT * 8
    struct.pack_into("<8I", s, pgd + er.ER_PGD_VIGOR, *STATS)
    struct.pack_into("<I", s, pgd + er.ER_PGD_LEVEL, 9)
    lay = er.er_layout(s, 9)
    # One stack of 7 goods (Stonesword Key, goods 8000) in the held inventory.
    struct.pack_into("<II", s, lay["held"] + 4, 0xB0000000 | 8000, 7)
    return s, lay


class ErLayout(unittest.TestCase):
    def test_inventory_quantity_and_flags(self):
        s, lay = built_slot()
        progress = er.load_er_progress(DB)
        flag = next(e for e in progress["flags"]["grace"] if e[0] == 76101)
        n = flag[0] % 1000
        at = lay["flags"] + progress["bst"][flag[0] // 1000] * 125 + n // 8
        s[at] |= 0x80 >> (n % 8)
        ch = er.er_parse(bytes(s), er.load_er_db(DB), "T", 9, progress)
        self.assertEqual(ch["klass"], "Vagabond")
        self.assertEqual(ch["inv"]["goods"], [("Stonesword Key", 7)])
        lit = [name for area in ch["bonfire_areas"] for name in area[2]]
        self.assertEqual(lit, [flag[1]])
        self.assertEqual(ch["bosses"], {})

    def test_a_block_that_disagrees_with_the_roster_is_refused(self):
        s, _ = built_slot()
        self.assertIsNone(er.er_layout(bytes(s), 10))


if __name__ == "__main__":
    unittest.main()
