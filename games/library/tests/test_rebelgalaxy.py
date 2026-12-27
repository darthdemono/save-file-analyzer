"""Mission sorting, rewards and name tidying."""
import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from readers import rebelgalaxy as R


class RebelGalaxy(unittest.TestCase):
    def test_mission_kind_and_reward(self):
        self.assertEqual(R.kind("Red Devil Bounty"), "Bounty on a named pirate")
        self.assertEqual(R.kind("Guild Haul: Munitions"), "Cargo haul")
        self.assertEqual(R.kind("The Wrong Turn"), "Other named contract")
        self.assertEqual(R.reward("pays 14,972 credits, up to 30,000 credits"), 30000)
        self.assertIsNone(R.reward("no money here"))

    def test_current_career_follows_the_game_world(self):
        saves = {"old": ["x", "y", "z"], "before": ["a", "b", "c"], "now": ["a", "b", "c", "d"]}
        real, R.read = R.read, lambda f: {"stations": saves[f]}
        try:
            self.assertEqual(R.current(["old", "before", "now"]), ["before", "now"])
        finally:
            R.read = real

    def test_price_history_is_stitched_by_day(self):
        from lib.rebelgalaxy_stations import DAY, stitch
        old = [(n,) for n in range(1, 17)]
        new = old[3:] + [(17,), (18,), (19,)]
        days = stitch([(20 * DAY, old), (23 * DAY, new)])
        self.assertEqual((min(days), max(days)), (5, 23))
        self.assertEqual([days[d][0] for d in range(5, 24)], list(range(1, 20)))
        self.assertEqual(max(stitch([(40 * DAY, old), (10 * DAY, new)])), 10)  # an older save restored

    def test_parser_names_fields(self):
        import struct
        from lib import rebelgalaxy_save as P
        clock = struct.unpack("<Q", struct.pack("<d", 900.0))[0]
        text = lambda s: struct.pack("<H", len(s)) + s.encode()
        place = text("Here") + bytes(2) + struct.pack("<3d", 1, 2, 3)
        place += struct.pack("<IQQIIIIIIIIQQIQQQI", 8, 77, 0, 0, 0, 0, 0, 0, 0, 0, 0, clock, clock, 0, 0, 77, 0, 0)
        place += text("Ann") + bytes(12)
        s = P.Stream(place)
        got = P.location(s)
        self.assertEqual((got["faction"], got["station_id"], got["visited"], got["event_target"]), (8, 77, 900.0, "Ann"))
        self.assertEqual(s.p, len(place))
        thing = bytes(1) + text("Rock") + text("MEDIA/x") + bytes([10, 0, 0, 0]) + struct.pack("<IQQBQ", 0, 1, 2, 19, 55)
        thing += bytes(24 + 36) + struct.pack("<ffIIHd", 5, 100, 14, 0, 0, 0) + bytes(32 + 12)
        s = P.Stream(thing)
        got = P.ship(s)
        self.assertEqual((got["id"], got["faction"], got["hull"]), (55, 14, 5))
        self.assertEqual(s.p, len(thing))

    def test_days_come_from_the_save_clock(self):
        from lib.rebelgalaxy_stations import DAY, ago, day
        clock = 40 * DAY + 50
        self.assertEqual((day(clock), ago(clock, clock - 1), ago(clock, 38 * DAY)), (40, "today", "2 days ago"))

    def test_object_id_wins_over_station_name(self):
        from lib.rebelgalaxy_world import station_of
        names, ids = {"A Station": "by name"}, {7: ("Real", "by id")}
        self.assertEqual(station_of("A", names, 7, ids), ("Real", "by id"))
        self.assertEqual(station_of("A", names, 8, ids), ("A Station", "by name"))

    def test_stats_factions_texts_and_appendix(self):
        m = {"stats": [1] * 13, "clock": 81.0, "unknown": {"brand.new": (1, 1, 5, 5, 5)}}
        self.assertEqual([r[0] for r in R.stats(m, m)][-2:], ["Merchants rescued", "Blockades broken"])
        self.assertEqual((R.faction(8), R.faction(2**32 - 1)), ("Merchant's Guild", "none"))
        self.assertEqual(R.texts(["a", "b", "a", ""]), {"a": "T1", "b": "T2"})
        self.assertIn("brand.new", "\n".join(R.appendix([(m, 0)])))

    def test_equipment_fields(self):
        import struct
        from lib import rebelgalaxy_save as P
        data = struct.pack("<IIIIIBfIf", 9, 0, 1, 2, 0, 0, 0, 40, 1.0)
        self.assertEqual(P.equipment(P.Stream(data)), (9, True, 2, 40, 1.0))

    def test_guild_rank(self):
        self.assertEqual([R.rank(v) for v in (499, 500, 668, 711, 1000)], [0, 1, 4, 5, 10])

    def test_names(self):
        self.assertEqual(R.post("Asteroidstationneutral2"), "Neutral")
        self.assertEqual(R.post("Stationnmilitary"), "Military")
        self.assertEqual(R.post("Stationsmugglingoutpost"), "Smuggling outpost")
        self.assertEqual(R.weapon("Particlelaserturret"), "Particle laser turret")


if __name__ == "__main__":
    unittest.main()
