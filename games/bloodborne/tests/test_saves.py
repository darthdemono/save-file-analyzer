import struct
import tempfile
import unittest
from pathlib import Path

from bloodborne import BloodborneError, summarize
from bloodborne.bb import _label
from bloodborne.combine import history, stamp
from bloodborne.container import MAGIC, SIZE

SNAPSHOTS = Path("/mnt/nobara-data/Backup/user/Bloodborne/snapshots")


USER = 40000


def slot(kind, id_, amount=1, handle=0x40):
    """One 16-byte inventory record, as the game writes it."""
    if kind == "goods":
        return struct.pack("<BxxxIII", handle, id_ | 0xB0000000, id_ | 0x40000000, amount)
    if kind == "armor":
        return struct.pack("<BxxxIII", handle, 0x90800000 | handle, id_ | 0x10000000, amount)
    return struct.pack("<BxxxIII", handle, 0x80800000 | handle, id_, amount)


def make_save(name="Joy", vig=16, end=13, st=15, skl=9, blt=6, arc=7, echoes=181, insight=1, play_ms=14181860, deaths=12,
              inventory=(), storage=(), keys=(), defeated=(), gems=(), blocks=(), worn_weapons=(), worn_armor=()) -> bytes:
    """A synthetic character file laid out by the same anchors the reader uses: FACE, the inventory 34028 bytes before it,
    the username 469 before that, the aob marker 68545 after the username."""
    d = bytearray(SIZE)
    d[:len(MAGIC)] = MAGIC
    struct.pack_into("<I", d, 8, play_ms)
    inv = USER + 469
    d[inv + 34028:inv + 34032] = b"FACE"
    aob = USER + 68545
    d[aob:aob + 8] = bytes.fromhex("0300000005000100")
    stats = [vig, end, st, skl, blt, arc]
    for off, v in zip((-103, -95, -79, -71, -63, -55), stats):
        struct.pack_into("<I", d, USER + off, v)
    struct.pack_into("<I", d, USER - 23, sum(stats) - 50)
    struct.pack_into("<I", d, USER - 19, echoes)
    struct.pack_into("<I", d, USER - 35, insight)
    for off, v in ((-147, 698), (-143, 698), (-139, 698), (-119, 97), (-115, 97), (-111, 97)):
        struct.pack_into("<I", d, USER + off, v)
    d[USER + 1:USER + 33] = name.encode("utf-16le").ljust(32, b"\0")
    struct.pack_into("<I", d, aob + 360, deaths)
    for region, items in ((inv, inventory), (inv + 34268, storage), (USER + 32201, keys)):
        for k in range(1984 if region != USER + 32201 else 128):
            struct.pack_into("<I", d, region + k * 16 + 8, 0xFFFFFFFF)   # every slot starts empty
        for k, rec in enumerate(items):
            d[region + k * 16:region + k * 16 + 16] = rec
    pos = 84
    for g in gems:                     # (handle, kind 1 gem / 2 rune, shape, effect ids)
        eff = list(g[3]) + [0xFFFFFFFF] * (6 - len(g[3]))
        struct.pack_into("<IIII6I", d, pos, g[0], 0x80010000 | (g[0] & 0xFFFF), g[1], g[2], *eff)
        pos += 40
    for key, ident, slots in blocks:   # slots: five (shape, gem handle)
        struct.pack_into("<IIIII", d, pos, key, ident, 0, 0, 1)
        for i, (shape, gem) in enumerate(list(slots) + [(0x80000000, 0)] * (5 - len(slots))):
            struct.pack_into("<II", d, pos + 20 + 8 * i, shape, gem)
        pos += 60
    for off, handles in ((389, worn_weapons), (421, worn_armor)):
        for i, h in enumerate(handles):
            struct.pack_into("<I", d, USER + off + 4 * i, h)
    from bloodborne.bosses import BOSSES
    for n, flags in BOSSES:
        if n in defeated:
            for off, mask in flags:
                d[aob + off] |= mask
    return bytes(d)


class Synthetic(unittest.TestCase):
    def test_character_block(self):
        c = summarize(make_save(), "x")["character"]
        self.assertEqual((c["name"], c["level"], c["levelFromStats"], c["bloodEchoes"], c["insight"]), ("Joy", 16, 16, 181, 1))
        self.assertEqual(c["stats"], {"vigor": 16, "endurance": 13, "strength": 15, "skill": 9, "bloodtinge": 6, "arcane": 7})

    def test_empty_slot_is_valid(self):
        self.assertTrue(summarize(bytes(SIZE), "z")["empty"])

    def test_wrong_files_are_refused(self):
        with self.assertRaises(BloodborneError):
            summarize(b"x" * 100)
        with self.assertRaises(BloodborneError):
            summarize(bytes(0x40000))          # userdata0010, the settings file

    def test_history_folds_copies_and_flags_a_drop(self):
        with tempfile.TemporaryDirectory() as t:
            for name, kw in (("BB_2026-01-01_10-00-00", {}), ("BB_2026-01-02_10-00-00", {}), ("BB_2026-01-03_10-00-00", {"vig": 12})):
                p = Path(t, name, "SPRJ0005")
                p.mkdir(parents=True)
                (p / "userdata0000").write_bytes(make_save(**kw))
            h = history([t])
            self.assertEqual(len(h["snapshots"]), 2)           # the first two files are byte-identical
            self.assertEqual(h["snapshots"][0]["copies"], 2)
            self.assertTrue(any("vigor dropped" in n for n in h["notes"]))

    def test_stamp_reads_the_snapshot_folder_name(self):
        self.assertEqual(stamp(Path("BB_2026-11-24_12-45-04/SPRJ0005/userdata0000")).isoformat(), "2026-11-24T12:45:04")


class Gear(unittest.TestCase):
    def build(self):
        axe, pistol, cap = slot("weapon", 5000100, 1, 0x51), slot("weapon", 14000000, 1, 0x52), slot("armor", 60000, 1, 0x55)
        key = lambda r: struct.unpack_from("<I", r, 4)[0]
        return make_save(inventory=[axe, pistol, cap],
                         gems=[(0xC0800041, 1, 1, [126301]), (0xC0800042, 2, 1, [])],
                         blocks=[(key(axe), 5000100, [(1, 0xC0800041), (0x80000000, 0)]), (key(pistol), 14000000, [(0x80000000, 0)])],
                         worn_weapons=[key(pistol), key(axe)], worn_armor=[key(cap)])

    def test_gems_and_runes(self):
        g = summarize(self.build(), "x")["gems"]
        self.assertEqual([x["type"] for x in g], ["gem", "rune"])
        self.assertEqual((g[0]["shape"], g[0]["effects"][0]["id"]), ("Radial", 126301))

    def test_gem_slots_and_where_a_gem_is_fitted(self):
        s = summarize(self.build(), "x")
        axe = s["inventory"]["weapons"][0]
        self.assertEqual([x["shape"] for x in axe["gemSlots"]][:2], ["Radial", "Closed"])
        self.assertEqual(axe["gemSlots"][0]["gem"], 0xC0800041)
        self.assertEqual(s["gems"][0]["fittedTo"], _label(axe))      # the gem knows which weapon it sits in
        self.assertIsNone(s["gems"][1]["fittedTo"])                  # the rune is loose

    def test_worn_items_are_matched_to_the_inventory_by_handle(self):
        s = summarize(self.build(), "x")
        weapons, armor = {w["id"]: w for w in s["inventory"]["weapons"]}, s["inventory"]["armor"]
        eq = s["equipped"]
        self.assertEqual(eq["weapons"][:2], [_label(weapons[14000000]), _label(weapons[5000000])])   # pistol first, axe second
        self.assertEqual(eq["weapons"][2:], [None, None])                                            # unmatched handles stay empty
        self.assertEqual(eq["armor"][0], _label(armor[0]))
        self.assertEqual(eq["armor"][1:], [None, None, None])


class Flags(unittest.TestCase):
    def test_the_store_formula_reproduces_known_boss_offsets(self):
        """Verified on the real saves: these three ids land exactly on the offsets the boss table was read from."""
        from bloodborne import flags
        self.assertEqual(flags.locate(12411700), (21714, 0x08))    # Cleric Beast
        self.assertEqual(flags.locate(12411800), (21727, 0x80))    # Father Gascoigne
        self.assertEqual(flags.locate(12401800), (21602, 0x80))    # Vicar Amelia
        self.assertEqual(flags.locate(2400), (1677, 0x80))         # a global flag, seen turning on in a real diff

    def test_chalice_and_unknown_ids_have_no_block(self):
        from bloodborne import flags
        self.assertIsNone(flags.locate(14100000))                  # area 41: a chalice instance, not in the pool

    def test_lamp_flags_read_lit_and_unlit(self):
        from bloodborne import flags, lanterns, layout
        d = bytearray(make_save())
        lay = layout.find(bytes(d))
        off, mask = flags.locate(72410203)
        d[lay.aob + off] |= mask
        lamps = [{"flag": 72410203, "name": "Tomb of Oedon"}, {"flag": 72410202, "name": "Great Bridge"}]
        r = lanterns.read(bytes(d), lay, lamps)
        self.assertEqual((r["known"], r["lit"]), (2, ["Tomb of Oedon"]))

    def test_the_lamp_table_is_generated_from_the_game_text(self):
        from bloodborne import lanterns
        if not lanterns.table():
            self.skipTest("db_bb/lamps.json not generated here")
        self.assertIn({"flag": 72410203, "name": "Tomb of Oedon"}, lanterns.table())

    def test_flagdiff_decodes_a_changed_bit_to_its_flag_id(self):
        import subprocess, sys, tempfile
        from bloodborne import flags, layout
        with tempfile.TemporaryDirectory() as t:
            a, b = Path(t, "a"), Path(t, "b")
            d = bytearray(make_save())
            lay = layout.find(bytes(d))
            a.write_bytes(bytes(d))
            off, mask = flags.locate(72410203)
            d[lay.aob + off] |= mask
            b.write_bytes(bytes(d))
            r = subprocess.run([sys.executable, "tools/flagdiff.py", str(a), str(b)], capture_output=True, text=True, cwd=Path(__file__).resolve().parent.parent)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("72410203", r.stdout)
            self.assertIn("1 flag bits changed", r.stdout)


class Chalice(unittest.TestCase):
    def test_chalice_slot_flags_are_counted_and_a_blank_save_has_none(self):
        from bloodborne import chalice, flags, layout
        d = bytearray(make_save())
        lay = layout.find(bytes(d))
        self.assertEqual(chalice.read(bytes(d), lay), {"slots": [], "flagsSet": 0})
        key = 1 * 115 + 50 + 23 * flags.MAP_TYPES.index(1) + len(flags.MAPS)
        at = lay.aob + flags.POOL_AFTER_AOB + key * flags.BLOCK
        d[at] |= 0x80
        d[at + 3] |= 0x05
        r = chalice.read(bytes(d), lay)
        self.assertEqual((r["flagsSet"], r["slots"][0]["area"], r["slots"][0]["byType"]["type1"]), (3, 41, 3))
        self.assertEqual(chalice.delta(chalice.read(make_save(), layout.find(make_save())), r), 3)

    def test_dungeon_lamps_are_named_from_the_slot_type7_block(self):
        from bloodborne import chalice, flags, layout
        d = bytearray(make_save())
        lay = layout.find(bytes(d))
        key = 50 + 23 * flags.MAP_TYPES.index(7) + len(flags.MAPS)
        at = lay.aob + flags.POOL_AFTER_AOB + key * flags.BLOCK
        for bit in (200, 201, 202):
            d[at + (bit >> 3)] |= 0x80 >> (bit & 7)
        lamps = [{"flag": 72900200 + i, "name": n} for i, n in enumerate(("Chamber of the Seal", "Layer One", "Layer One: Heart", "Layer Two"))]
        r = chalice.read(bytes(d), lay, lamps)
        self.assertEqual(r["slots"][0]["layers"], ["Chamber of the Seal", "Layer One", "Layer One: Heart"])

    def test_a_fixed_dungeon_names_what_was_taken_what_is_left_and_which_bosses_are_dead(self):
        from bloodborne import chalice, flags, layout
        d = bytearray(make_save())
        lay = layout.find(bytes(d))
        block = lambda t, zone: lay.aob + flags.POOL_AFTER_AOB + (zone * 115 + 50 + 23 * flags.MAP_TYPES.index(t) + len(flags.MAPS)) * flags.BLOCK
        d[block(9, 0) + 12:block(9, 0) + 16] = bytes.fromhex("1d145a00")
        for t, flag in ((5, 1201), (1, 1800)):
            d[block(t, 1) + (flag % 1000 >> 3)] |= 0x80 >> (flag % 1000 & 7)
        table = {"1d145a00": {"chalice": "Central Pthumeru Chalice", "bosses": ["A", "B"], "treasures": [
            {"layer": 1, "flag": 1201, "slot": True, "items": "Ritual Blood (2) x2"}, {"layer": 2, "flag": 1202, "slot": True, "items": "Sage's Wrist"}]}}
        r = chalice.read(bytes(d), lay, [], table)
        got = r["slots"][0]["dungeon"]
        self.assertEqual([t["items"] for t in got["taken"]], ["Ritual Blood (2) x2"])
        self.assertEqual([t["items"] for t in got["left"]], ["Sage's Wrist"])
        self.assertEqual([b["defeated"] for b in got["bosses"]], [True, False])
        self.assertIn("1 of 2", "\n".join(chalice.lines(r["slots"][0])))
        self.assertEqual(chalice.taken(None, r), ["Ritual Blood (2) x2"])
        self.assertEqual(chalice.taken(r, r), [])
        self.assertIsNone(chalice.read(bytes(d), lay, [], {})["slots"][0]["dungeon"])

    def test_the_shipped_dungeon_table_numbers_each_treasure_once(self):
        from bloodborne import chalice
        maps = chalice.fixed()
        self.assertEqual(len(maps), 10)
        for m in maps.values():
            bits = [t["flag"] for t in m["treasures"] if t["slot"]]
            self.assertEqual(len(bits), len(set(bits)), m["chalice"])
            self.assertTrue(all(0 <= t["layer"] <= len(m["bosses"]) for t in m["treasures"]), m["chalice"])

    def test_only_the_slot_a_chalice_was_loaded_into_counts_on_real_saves(self):
        from bloodborne import chalice, layout
        if not SNAPSHOTS.exists():
            self.skipTest("the real snapshots are not here")
        files = sorted(SNAPSHOTS.glob("BB_*/SPRJ0005/userdata0000"))
        if not files:
            self.skipTest("no snapshots")
        first = next((f.read_bytes() for f in files if layout.find(f.read_bytes())), None)
        if first is None:
            self.skipTest("no snapshot holds a character")
        self.assertEqual(chalice.read(first, layout.find(first))["flagsSet"], 0)


class Bosses(unittest.TestCase):
    def test_a_defeated_boss_never_comes_back_across_real_snapshots(self):
        if not SNAPSHOTS.exists():
            self.skipTest("no snapshot folder")
        seen: set = set()
        for f in sorted(SNAPSHOTS.glob("BB_*/SPRJ0005/userdata0000")):
            s = summarize(f)
            if "bosses" not in s:
                continue
            dead = set(s["bosses"]["defeated"])
            self.assertTrue(seen <= dead, f"{f.parent.parent.name} lost {sorted(seen - dead)}")
            seen = dead


class Derived(unittest.TestCase):
    def test_base_health_follows_vigor_and_base_stamina_follows_endurance_on_real_saves(self):
        if not SNAPSHOTS.exists():
            self.skipTest("no snapshot folder")
        hp: dict = {}
        sta: dict = {}
        for f in sorted(SNAPSHOTS.glob("BB_*/SPRJ0005/userdata0000")):
            c = summarize(f).get("character")
            if not c:
                continue
            hp.setdefault(c["stats"]["vigor"], set()).add(c["health"]["base"])
            sta.setdefault(c["stats"]["endurance"], set()).add(c["stamina"]["base"])
        self.assertTrue(all(len(v) == 1 for v in hp.values()), hp)
        self.assertTrue(all(len(v) == 1 for v in sta.values()), sta)
        base = [next(iter(hp[k])) for k in sorted(hp)]
        self.assertEqual(base, sorted(base))
        base = [next(iter(sta[k])) for k in sorted(sta)]
        self.assertEqual(base, sorted(base))


class About(unittest.TestCase):
    def test_the_about_block_appears_only_when_metadata_is_given(self):
        from bloodborne.about import parse_meta
        from bloodborne.render import render
        s = summarize(make_save())
        self.assertNotIn("About this file", render(s))
        meta = parse_meta(["dlc=A", "dlc=B", "OS=Nobara"])
        self.assertEqual(meta["dlc"], ["A", "B"])
        text = render(s, meta)
        self.assertIn("About this file", text)
        self.assertIn("**DLC:** A · B", text)
        self.assertIn("**OS:** Nobara", text)


class World(unittest.TestCase):
    def test_gate_npc_and_cutscene_flags_are_read_by_id(self):
        from bloodborne import flags, layout, world
        d = bytearray(make_save())
        lay = layout.find(bytes(d))
        w = {"areas": {"24_1": "Central Yharnam"}, "gates": [{"flag": 12410116, "area": "24_1", "event": 12410110, "jp": "x", "en": "Door opened"}, {"flag": 12410117, "area": "24_1", "event": 12410110, "jp": "x", "en": "Door opened"}],
             "npcBlocks": [{"name": "Eileen the Crow", "first": 1360, "last": 1379, "meaning": {"1367": "Henryk killed together"}}], "npcFlags": [{"flag": 1500, "area": "", "event": 0, "jp": "", "en": ""}],
             "cutscenes": [{"flag": 12410000, "area": "24_1", "event": 12410000, "jp": "c", "en": "Cutscene after character creation"}], "keyEvents": []}
        for f in (12410116, 1367, 12410000):
            off, mask = flags.locate(f)
            d[lay.aob + off] |= mask
        r = world.read(bytes(d), lay, w)
        self.assertEqual((r["gates"]["open"], r["gates"]["byArea"][0]["label"], r["gates"]["byArea"][0]["events"]), (1, "Central Yharnam", ["Door opened"]))
        self.assertEqual(r["npc"]["blocks"][0]["states"], ["Henryk killed together"])
        self.assertEqual(r["cutscenes"]["seen"], ["Cutscene after character creation"])
        self.assertEqual(world.delta(world.read(make_save(), layout.find(make_save()), w), r)["gates"], {"Central Yharnam": 1})

    def test_the_world_table_is_generated_and_progress_only_grows(self):
        from bloodborne import world
        if not world.table() or not SNAPSHOTS.exists():
            self.skipTest("db_bb/world.json or the real snapshots are not here")
        snaps = sorted(SNAPSHOTS.glob("BB_*/SPRJ0005/userdata0000"))
        full = [s for s in (summarize(str(p), "x") for p in (snaps[0], snaps[1], snaps[-1])) if not s["empty"]]   # the first snapshot can be an empty slot
        first, last = full[0], full[-1]
        self.assertGreater(len(world.table()["gates"]), 300)
        self.assertLessEqual(first["world"]["gates"]["open"], last["world"]["gates"]["open"])
        self.assertLessEqual(first["world"]["npc"]["flagsSet"], last["world"]["npc"]["flagsSet"])


class Reader(unittest.TestCase):
    def test_header_and_character_extras(self):
        s = summarize(make_save(play_ms=14334210, deaths=12), "x")
        self.assertEqual(s["header"]["playtime"], "3:58:54")
        self.assertEqual((s["character"]["deaths"], s["character"]["health"]["base"], s["character"]["newGameCycle"]), (12, 698, 0))

    def test_inventory_slots_decode_by_type(self):
        inv = [slot("goods", 1000, 20, 0x41), slot("armor", 60000, 1, 0x42), slot("weapon", 5000100, 1, 0x43),
               slot("weapon", 5010200, 1, 0x44), slot("weapon", 5020000, 1, 0x45)]
        s = summarize(make_save(inventory=inv, storage=[slot("goods", 900, 58)], keys=[slot("goods", 4312)]), "x")
        self.assertEqual((s["inventory"]["goods"][0]["id"], s["inventory"]["goods"][0]["amount"]), (1000, 20))
        self.assertEqual(s["inventory"]["armor"][0]["id"], 60000)
        w = s["inventory"]["weapons"]
        self.assertEqual((w[0]["id"], w[0]["level"], w[0]["imprint"]), (5000000, 1, None))
        self.assertEqual((w[1]["id"], w[1]["level"], w[1]["imprint"]), (5000000, 2, "Uncanny"))
        self.assertEqual((w[2]["id"], w[2]["level"], w[2]["imprint"]), (5000000, 0, "Lost"))
        self.assertEqual(s["storage"]["goods"][0]["amount"], 58)
        self.assertEqual(s["keyItems"]["goods"][0]["id"], 4312)

    def test_empty_slots_are_not_items(self):
        s = summarize(make_save(), "x")
        self.assertEqual(sum(len(v) for g in ("inventory", "storage", "keyItems") for v in s[g].values()), 0)

    def test_boss_flags(self):
        self.assertEqual(summarize(make_save(), "x")["bosses"]["defeated"], [])
        self.assertEqual(summarize(make_save(defeated=("Cleric Beast", "Micolash")), "x")["bosses"]["defeated"], ["Cleric Beast", "Micolash"])

    def test_names_come_from_the_game_tables_when_generated(self):
        from bloodborne.bb import names
        if not names():
            self.skipTest("db_bb/names.json not generated here")
        s = summarize(make_save(inventory=[slot("goods", 1000, 20)]), "x")
        self.assertEqual(s["inventory"]["goods"][0]["name"], "Blood Vial")

    def test_history_reports_a_restore_and_new_gear_and_boss_kills(self):
        with tempfile.TemporaryDirectory() as t:
            saves = (("BB_2026-01-01_10-00-00", dict(play_ms=3_600_000, deaths=3)),
                     ("BB_2026-01-02_10-00-00", dict(play_ms=7_200_000, deaths=5, inventory=[slot("weapon", 5000000)], defeated=("Cleric Beast",))),
                     ("BB_2026-01-03_10-00-00", dict(play_ms=3_700_000, deaths=3)))
            for name, kw in saves:
                p = Path(t, name, "SPRJ0005")
                p.mkdir(parents=True)
                (p / "userdata0000").write_bytes(make_save(**kw))
            h = history([t])
            self.assertTrue(any("play time went back" in n for n in h["notes"]))
            self.assertTrue(any("no longer defeated" in n for n in h["notes"]))
            self.assertEqual(h["changes"][0]["bossesDefeated"], ["Cleric Beast"])
            self.assertEqual([(b["parent"], b["snapshots"]) for b in h["branches"]], [(None, 1), (0, 1), (0, 1)])   # the restore forks the run


@unittest.skipUnless(SNAPSHOTS.exists(), "no real snapshots on this machine")
class RealSaves(unittest.TestCase):
    def test_every_real_snapshot_reads_and_the_stats_add_up_to_the_level(self):
        n = 0
        for f in SNAPSHOTS.rglob("userdata0000"):
            s = summarize(f)
            if not s["empty"]:
                c = s["character"]
                self.assertEqual(c["level"], c["levelFromStats"], f)
                for grp in ("inventory", "storage", "keyItems"):
                    self.assertEqual(s[grp]["other"], [], f"{grp} holds a record the reader cannot classify in {f}")
                n += 1
        self.assertGreater(n, 0)


if __name__ == "__main__":
    unittest.main()
