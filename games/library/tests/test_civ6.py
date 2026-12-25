"""Run from games/library: python3 -m unittest discover -s tests. Builds its own input."""
import struct
import sys
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib import civ6_detail as cd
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


def u(*values):
    """Little-endian 32-bit fields; a string stands for the hash of that type."""
    return b"".join(struct.pack("<I", cs.civ6hash(v) if isinstance(v, str) else v & 0xFFFFFFFF) for v in values)


def flags(names, on):
    return u(len(names)) + b"".join(entry(t, t in on, "B") for t in names)


class Civ6Detail(unittest.TestCase):
    def city(self, followers=(1, 4)):
        banked = u(len(cs.DB["rows"]["BUILDING"])) + b"".join(entry(t, 300 * (t == "BUILDING_GRANARY"), "i") for t in cs.DB["rows"]["BUILDING"])
        faiths = b"".join(u(5, r, n, n * 512) + b"\1" for r, n in zip((-1, "RELIGION_ISLAM"), followers))
        return (b"\0" * 9 + u(5) + b"\0" + u(17, 1280, 12, 0, -1) + u(23, 20 * 256) + b"\0" * 129 + u("RELIGION_ISLAM", 2) + faiths
                + u(2, 99, 2, 99) + u(1, 0, "BUILDING_GRANARY", 0, -9999, -9999) + u(99, 2, 99) + u(2, 0, "DISTRICT_CAMPUS", 0, 7, 9) + banked
                + u(14, 72 * 256, -3 * 256, 0) + b"\0" * 28 + u(-0x80000000, -1, 0, 0, "LOYALTY_LEVEL_2"))

    def test_city_work_stores_religions_and_loyalty(self):
        body = self.city()
        got = cd.city(body, 0, len(body), 5)
        self.assertEqual([q["type"] for q in got["queue"]], ["BUILDING_GRANARY", "DISTRICT_CAMPUS"])
        self.assertEqual([q["plot"] for q in got["queue"]], [None, (7, 9)])
        self.assertEqual(got["banked"], {"BUILDING_GRANARY": 300 / 256})
        self.assertEqual((got["border"], got["food"], got["loyalty"]), (5.0, 20.0, (72.0, -3.0)))
        self.assertEqual((got["majority"], got["religions"]), ("RELIGION_ISLAM", [(None, 1, 2.0), ("RELIGION_ISLAM", 4, 8.0)]))

    def test_religions_must_add_up_to_the_citizens(self):
        body = self.city()
        self.assertEqual(cd.city(body, 0, len(body), 6)["religions"], [])

    def test_experience_and_promotions(self):
        kinds = cs.DB["kinds"]["PROMOTION"][:140]
        unit = b"\0" * 100 + u(33, 2, 0, 0, 0) + flags(kinds, {kinds[3]})
        body = unit + unit
        tables = cd.flag_tables(body, "PROMOTION")
        self.assertEqual(cd.experience(body, 0, len(unit), tables), (33, 2, [kinds[3]]))
        self.assertIsNone(cd.experience(body, 0, 50, tables))

    def test_great_person_points_need_three_tables(self):
        classes = ["GREAT_PERSON_CLASS_GENERAL"] + [c for c in cs.DB["kinds"]["GREAT_PERSON_CLASS"] if not c.endswith("CLASS_GENERAL")]
        rows = lambda v: u(len(classes)) + b"".join(u(c, v) for c in classes)
        body = b"\0" * 8 + rows(0) + rows(0) + b"\0" * 8 + rows(2560) + rows(256) + rows(0)
        self.assertEqual(cd.great_person_points(body, 0, len(body))["GREAT_PERSON_CLASS_GENERAL"], (10.0, 1.0))

    def test_player_objects_are_ordered_by_the_units_they_hold(self):
        turns = [5] * 12 + [-1] * 50 + [5, 5]
        starts = list(range(100, 1500, 100))
        self.assertEqual(cs.player_order(turns)[-2:], [62, 63])
        self.assertEqual(cs.player_order(turns, starts, [{"at": 1450, "owner": 11}])[10:12], [62, 63])


if __name__ == "__main__":
    unittest.main()
