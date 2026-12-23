"""Run from games/library: python3 -m unittest discover -s tests. Builds its own input."""
import struct
import sys
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib import civ6_state as cs


def entry(name, value, fmt):
    return struct.pack("<I" + fmt, cs.civ6hash(name), value)


class Civ6State(unittest.TestCase):
    def test_type_hash_is_crc32_without_the_final_complement(self):
        self.assertEqual(cs.civ6hash("TERRAIN_GRASS") ^ 0xFFFFFFFF, zlib.crc32(b"TERRAIN_GRASS"))
        self.assertEqual(cs.TYPES[cs.civ6hash("TECH_POTTERY")], ("TECH", "TECH_POTTERY"))

    def test_typed_table_keeps_mod_types_and_rejects_foreign_ones(self):
        rows = cs.DB["rows"]["TECHNOLOGY"][:6]
        body = struct.pack("<I", 7) + b"".join(entry(t, 1, "B") for t in rows) + entry("TECH_ADDED_BY_A_MOD", 1, "B")
        (_, table), = cs.tables(body, "TECHNOLOGY", 5)
        self.assertEqual(list(table)[:6], rows)
        self.assertTrue(list(table)[6].startswith("?"))
        foreign = struct.pack("<I", 6) + entry(rows[0], 1, "B") + b"".join(entry("UNIT_BUILDER", 1, "B") for _ in range(5))
        self.assertEqual(cs.tables(foreign, "TECHNOLOGY", 5), [])

    def test_diplomacy_takes_the_current_state_not_a_reachable_one(self):
        def block(other, state, blob):
            name = b"DIPLO_STATE_" + state
            return struct.pack("<iI", other, len(name)) + name + blob

        reachable = struct.pack("<I", 8) + block(1, b"ALLIED", struct.pack("<I", 2))
        body = block(0, b"NEUTRAL", b"\0\0\1\0") + reachable + block(1, b"WAR", b"\0\1\0\0")
        self.assertEqual(cs.diplomacy(body, 0, len(body))[0], {0: "NEUTRAL", 1: "WAR"})

    def test_turn_table_is_required(self):
        with self.assertRaises(cs.SaveError):
            cs.turn_table(b"\0" * 64)


if __name__ == "__main__":
    unittest.main()
