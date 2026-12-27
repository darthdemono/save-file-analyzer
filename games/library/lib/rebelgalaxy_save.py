"""Whole-file parser for a decompressed Rebel Galaxy save (version 47).

Field order is taken from the game's own save routines (RebelGalaxy.exe). It reads
every byte; names are given only to numbers whose meaning is checked or evident."""
import struct

# By ship type: whether a piloted ship stores per-faction numbers and 31 modifiers.
HAS_STANDING = (1, 1, 1, 0, 1, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 0, 1, 0, 0, 0, 1, 0, 0, 0)
HAS_MODIFIERS = (0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 1, 0, 0, 0, 1, 1, 0, 0)
FACTIONS = ("Player", "Neutral", "Human Neutral", "Human Military", "Human Pirate", "Scrapgut Pirate",
            "Korian Pirate", "Smugglers", "Merchant Guild", "Mercenary Guild", "Harvester Guild",
            "Murath Scavenger", "Greel Syndicate", "Viriax", "AntiPlayer", "Lightborne", "Militia Deserters")


def f64(q):
    """A clock value the save writes as a double."""
    return struct.unpack("<d", struct.pack("<Q", q))[0]


class Stream:
    def __init__(self, data):
        self.d, self.p, self.seen = data, 0, {}

    def keep(self, name, *values):
        """A field with no named use yet; summarised for the appendix."""
        self.seen.setdefault(name, []).extend(values)

    def keeps(self, name, values):
        for i, v in enumerate(values):
            self.keep(f"{name}[{i:02}]", v)

    def summary(self):
        """{name: (records, distinct, lowest, highest, last)}"""
        out = {}
        for name, values in self.seen.items():
            real = [v for v in values if v == v] or values
            if real:
                out[name] = (len(values), len(set(real)), min(real), max(real), values[-1])
        return out

    def read(self, fmt):
        value = struct.unpack_from("<" + fmt, self.d, self.p)
        self.p += struct.calcsize("<" + fmt)
        return value[0] if len(value) == 1 else value

    def string(self):
        size = self.read("H")
        self.p += size
        return self.d[self.p - size : self.p].decode("utf-8", "replace")

    def count(self, limit=200_000, fmt="I"):
        n = self.read(fmt)
        if n > limit:
            raise ValueError(f"impossible count {n} at byte {self.p}")
        return range(n)

    def many(self, fmt, limit=200_000):
        return [self.read(fmt) for _ in self.count(limit)]


# Software multiplier names in the order of the game's table; the 31st has no name.
MODIFIERS = ("Fracture", "Weapon heat", "Deflector", "Booster", "Shield", "Engine", "Scanner", "Weapon AI",
             "Missile targeting", "Mine repulsion", "Missile lifetime", "Missile reload", "Missile speed", "Broadside range",
             "Broadside reload", "Broadside charge", "Broadside speed", "Pulse cargo", "Projectile range", "Projectile reload",
             "Projectile speed", "Maneuvering", "Scan time", "Deflector absorb", "Turret damage", "Nebula interference",
             "Nebula fuel", "Leech reduce", "Repair", "Hacking", "Unnamed")


def ship(s, who="object"):
    """One saved object: ship, turret, rock, mine or crate."""
    piloted = s.read("B")
    if piloted > 1:
        raise ValueError(f"not an object at byte {s.p}")
    o = {"name": s.string(), "path": s.string()}
    o["type"], *hulls = s.read("4B")
    s.keep(f"{who}.class", o["type"])
    s.keeps(f"{who}.hull_bytes", hulls)
    f32, key, ref, small, o["id"] = s.read("IQQBQ")
    s.keep(f"{who}.f32", struct.unpack("<f", struct.pack("<I", f32))[0])
    s.keep(f"{who}.handle", key)
    s.keep(f"{who}.ref", ref)
    s.keep(f"{who}.small", small)
    s.keep(f"{who}.persistent_id", o["id"])
    o["position"] = s.read("3d")
    s.keeps(f"{who}.position", o["position"])
    s.keeps(f"{who}.rotation_matrix", s.read("9f"))
    o["hull"], size, o["faction"], o["credits"] = s.read("ffII")
    s.keep(f"{who}.radius (inferred)", size)
    s.keep(f"{who}.faction index", o["faction"])
    s.keep(f"{who}.credits", o["credits"])
    bits, squared = s.read("Hd")
    s.keep(f"{who}.bit_flags", bits)
    s.keep(f"{who}.cull_distance_squared", squared)
    o["shields"] = [s.read("2f") for _ in range(4)]
    o["cargo"] = [s.read("3B") for _ in s.count(5000)]
    s.keep(f"{who}.cargo_entries", len(o["cargo"]))
    for entry in o["cargo"]:
        s.keeps(f"{who}.cargo(good, mission, units)", entry)
    s.keep(f"{who}.component_ids", *s.many("I", 5000))
    o["children"] = [ship(s, "player child" if who.startswith("player") else "child") for _ in s.count(500)]
    s.keep(f"{who}.children", len(o["children"]))
    if piloted:
        mode, f32, k0, k1, ref_a, ref_b, *to = s.read("BI4Q3d")
        s.keep(f"{who}.pilot_mode", mode)
        s.keep(f"{who}.weapon_lead_speed (inferred)", struct.unpack("<f", struct.pack("<I", f32))[0])
        s.keep(f"{who}.target_handle_a", k0)
        s.keep(f"{who}.target_handle_b", k1)
        s.keep(f"{who}.object_ref_a", ref_a)
        s.keep(f"{who}.object_ref_b", ref_b)
        s.keeps(f"{who}.destination (inferred)", to)
        factions = len(s.count(64))
        s.keep(f"{who}.pilot_factions", factions)
        if HAS_STANDING[o["type"]] and factions:
            values = s.read(f"{factions}f")
            o["stance"] = values = values if factions > 1 else [values]
            if who != "player":  # the player's own are in the report body
                s.keeps(f"{who}.stance_to_faction", values)
        if HAS_MODIFIERS[o["type"]]:
            o["modifiers"] = s.read("31f")
            for name, value in zip(MODIFIERS, o["modifiers"]) if who != "player" else ():
                s.keep(f"{who}.modifier {name}", value)
        s.keeps(f"{who}.pilot_flags", s.read("BB"))
    return o


def mission(s):
    m = {"id": s.read("I")}
    s.keep("mission.id", m["id"])
    m["points"] = []
    for _ in s.count(255, "B"):
        index, position, a, b = s.read("I"), s.read("3d"), s.read("B"), s.read("B")
        s.keep("mission.point_index (inferred)", index)
        s.keep("mission.point_flag[0]", a)
        s.keep("mission.point_flag[1]", b)
        s.keep("mission.point_string", s.string())
        m["points"].append(position)
    m["title"], m["text"], m["client"], m["target"], m["station"] = (s.string() for _ in range(5))
    m["instance_key"], m["destination_system"], m["board_system"], spare = s.read("QIII")
    s.keep("mission.instance_key", m["instance_key"])
    s.keep("mission.field[03]", spare)
    m["reward"] = s.read("I")
    accepted, progress, other, m["cargo_units"] = s.read("BIII")
    s.keep("mission.accepted", accepted)
    s.keep("mission.progress (inferred)", progress)
    s.keep("mission.counts[02]", other)
    m["packages"] = s.read("I")
    m["target_station_id"], ref1, m["issuing_station_id"], *refs = s.read("QBQBBB")
    s.keeps("mission.refs[1,3,4,5]", [ref1, *refs])
    for _ in s.count(500):
        wave, handle = s.read("IQ")
        s.keep("mission.spawn_wave", wave)
        s.keep("mission.spawn_handle", handle)
    for _ in s.count(500):
        s.keeps("mission.list_b", s.read("IIQ"))
    s.keep("mission.list_c", *s.many("I", 5000))
    return m


def location(s):
    place = {"name": s.string()}
    s.keeps("location.flags", s.read("BB"))
    place["position"] = s.read("3d")
    v = s.read("IQQIIIIIIIIQQIQQQI")
    real = lambda x: struct.unpack("<f", struct.pack("<I", x))[0]
    place["faction"], place["station_id"] = v[0], v[1]
    # doubles on the save's clock: last market update, last visit
    place["updated"], place["visited"] = f64(v[11]), f64(v[12])
    place["government"], place["economy"], place["population"], place["event"] = v[7], v[9], v[10], v[13]
    for i, name in ((2, "location_key"), (3, "field[03]"), (8, "station_type_code (inferred)"), (14, "event_ref_a (inferred)"),
                    (15, "event_station_id"), (16, "event_ref_b (inferred)")):
        s.keep(f"location.{name}", v[i])
    for i, name in ((4, "radius_inner (inferred)"), (5, "radius_outer (inferred)"), (6, "range_squared (inferred)"),
                    (17, "timer (inferred)")):
        s.keep(f"location.{name}", real(v[i]))
    place["event_target"] = s.string()
    place["missions"] = [mission(s) for _ in s.count(500)]
    goods, samples = len(s.count(100)), len(s.count(100))
    place["history"] = [s.read(f"{goods}I") for _ in range(samples)]
    place["reference"] = [s.read("IffI") for _ in range(goods)]
    # The game copies the price list into the first number when you visit; before that it is uninitialised memory.
    for price, a, b, c in place["reference"] if place["visited"] else []:
        s.keep("price.at_last_visit", price)
        s.keep("price.snapshot_float_a", a)
        s.keep("price.snapshot_float_b", b)
        s.keep("price.float_d4", struct.unpack("<f", struct.pack("<I", c))[0])
    return place


def equipment(s, who="equipment"):
    """(component id, secondary?, hardpoint, ammunition, multiplier)."""
    item = s.read("I")
    zero, secondary, hardpoint, bank, byte, real, ammo = s.read("IIIIBfI")
    s.keeps(f"{who}.field[00,04,05]", [zero, byte, real])
    s.keep(f"{who}.hardpoint_bank (inferred)", bank)
    return item, bool(secondary), hardpoint, ammo, s.read("f")


def parse(data):
    s = Stream(data)
    out = {"version": s.read("H")}
    if out["version"] != 47:
        raise ValueError(f"save version {out['version']} is not supported")
    out["saved_at"], out["play_seconds"] = s.read("Q"), s.read("d")
    s.keep("header.f64", s.read("d"))
    first, out["ship_name"], out["tracked"] = s.string(), s.string(), s.string()
    s.keep("header.string", first)
    # Written from the field the game fills with its net worth function (ship, components, cargo and credits).
    out["net_worth"] = s.read("I")
    s.keep("header.content_version (inferred)", s.read("I"))
    data_version, out["story_flags"], spare = s.read("III")
    s.keep("header.data_version (inferred)", data_version)
    s.keep("header.iii[02]", spare)
    out["stats"] = s.many("I")
    const, small, clock, a, b = s.read("IIQII")
    out["clock"] = f64(clock)
    s.keep("header.universe_id", const)
    out["current_system"] = small
    out["difficulty_rank"], out["target_difficulty_rank"] = (struct.unpack("<f", struct.pack("<I", v))[0] for v in (a, b))
    s.keep("header.tutorials_shown", " ".join(map(str, s.many("I"))))
    n = len(s.count(64))
    out["standing"] = [[s.read("Bf") for _ in range(n)] for _ in range(n)]
    out["player"] = ship(s, "player")
    s.keep("header.ship_item_id", s.read("I"))
    s.keep("header.turret_target_masks (inferred)", " ".join(map(str, s.many("I"))))
    s.keep("header.targeting_ai_ids (inferred)", " ".join(map(str, s.many("I"))))
    out["stored"] = [equipment(s, "stored") for _ in s.count(500)]
    out["fitted"] = [equipment(s, "fitted") for _ in s.count(500)]
    out["objects"], out["places"] = [], []
    regions = s.count(5000)
    for r in regions:
        slot, system = s.read("II")
        s.keep("region.system_slot", slot)
        s.keep("region.system_def_id (inferred)", system)
        out["objects"] += [ship(s) for _ in s.count()]
        out["places"] += [location(s) for _ in s.count(5000)]
        s.keep("region.ids", *s.many("Q"))
        records = len(s.count(100_000))
        s.keep(f"region[{r:02}].spawn_regions", records)
        for _ in range(records):  # 84 bytes each
            s.keeps("spawn_region", s.read("5dfIfffifffII"))
    s.keep("header.tracked_key", s.read("Q"))
    out["missions"] = [mission(s) for _ in s.count(5000)]
    for _ in s.count(5000):
        s.keeps("map_marker (inferred)", s.read("I3d"))
        s.keep("map_marker.name (inferred)", s.string())
    if s.p != len(data):
        raise ValueError(f"{len(data) - s.p} bytes left over")
    out["unknown"] = s.summary()
    return out
