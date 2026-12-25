"""The DS2 equip slots: a word is named only when the same item is in the inventory."""

import struct
import unittest

from sl2.ds2 import DS2_INV_RANGE, ds2_equipped


class Ds2Equipped(unittest.TestCase):
    def test_owned_items_are_named_and_others_are_not(self):
        db = {
            100: ("Dagger", "weapons"),
            21000100: ("Hat", "armors"),
            7: ("Lifegem", "consumables"),
        }
        buf = bytearray(DS2_INV_RANGE[0] + 64)
        for n, iid in enumerate((100, 21000100)):
            struct.pack_into("<I", buf, DS2_INV_RANGE[0] + 16 * n, iid)
        buf[DS2_INV_RANGE[0] + 12] = 3  # the Dagger's upgrade level
        struct.pack_into("<I", buf, 0x190, 100)
        struct.pack_into("<I", buf, 0x1A4, 11000100)  # armour words are id - 10000000
        struct.pack_into("<I", buf, 0x1DC, 7)  # not owned
        self.assertEqual(
            ds2_equipped(bytes(buf), db),
            {
                "equipped_weapons": {"Right Hand": "Dagger +3"},
                "equipped_armor": {"Head": "Hat"},
            },
        )
