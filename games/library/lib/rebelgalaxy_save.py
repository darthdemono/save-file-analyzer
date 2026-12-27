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
    s.keep(f"{who}.key", key)
    s.keep(f"{who}.ref", ref)
    s.keep(f"{who}.small", small)
    s.keep(f"{who}.id", o["id"])
    o["position"] = s.read("3d")
    s.keeps(f"{who}.position", o["position"])
    s.keeps(f"{who}.rotation (inferred)", s.read("9f"))
    o["hull"], size, o["faction"], o["credits"] = s.read("ffII")
    s.keep(f"{who}.size", size)
    s.keep(f"{who}.faction index", o["faction"])
    s.keep(f"{who}.credits", o["credits"])
    bits, squared = s.read("Hd")
    s.keep(f"{who}.bit_flags", bits)
    s.keep(f"{who}.range_squared (inferred)", squared)
    o["shields"] = [s.read("2f") for _ in range(4)]
    o["cargo"] = [s.read("3B") for _ in s.count(5000)]
    s.keep(f"{who}.cargo_entries", len(o["cargo"]))
    for entry in o["cargo"]:
        s.keeps(f"{who}.cargo(good, mission, units)", entry)
    s.keep(f"{who}.item_ids (inferred)", *s.many("I", 5000))
    o["children"] = [ship(s, "player child" if who.startswith("player") else "child") for _ in s.count(500)]
    s.keep(f"{who}.children", len(o["children"]))
    if piloted:
        mode, f32, k0, k1, ref_a, ref_b, *to = s.read("BI4Q3d")
        s.keep(f"{who}.pilot_mode", mode)
        s.keep(f"{who}.pilot_f32", struct.unpack("<f", struct.pack("<I", f32))[0])
        s.keep(f"{who}.pilot_key[0]", k0)
        s.keep(f"{who}.pilot_key[1]", k1)
        s.keep(f"{who}.object_ref_a", ref_a)
        s.keep(f"{who}.object_ref_b", ref_b)
        s.keeps(f"{who}.destination (inferred)", to)
        factions = len(s.count(64))
        s.keep(f"{who}.pilot_factions", factions)
        if HAS_STANDING[o["type"]] and factions:
            values = s.read(f"{factions}f")
            s.keeps(f"{who}.per_faction", values if factions > 1 else [values])
        if HAS_MODIFIERS[o["type"]]:
            s.keeps(f"{who}.modifiers (inferred)", s.read("31f"))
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
    s.keeps("mission.key_factions(inferred [1],[2])", s.read("QIII"))
    m["reward"] = s.read("I")
    s.keeps("mission.counts", s.read("BIII"))
    m["units"] = s.read("I")
    s.keeps("mission.refs([0] origin inferred, [2] station)", s.read("QBQBBB"))
    for _ in s.count(500):
        s.keeps("mission.list_a", s.read("IQ"))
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
    # doubles on the save's clock: last market update, last visit (inferred)
    place["updated"], place["visited"] = f64(v[11]), f64(v[12])
    for i in (2, 3, 7, 8, 9, 10, 13, 14, 15, 16):
        s.keep(f"location.field[{i:02}]", v[i])
    for i, name in ((4, "radius_a (inferred)"), (5, "radius_b (inferred)"), (6, "radius_sq (inferred)"), (17, "field[17]")):
        s.keep(f"location.{name}", real(v[i]))
    place["person"] = s.string()
    place["missions"] = [mission(s) for _ in s.count(500)]
    goods, samples = len(s.count(100)), len(s.count(100))
    place["history"] = [s.read(f"{goods}I") for _ in range(samples)]
    place["reference"] = [s.read("IffI") for _ in range(goods)]
    for price, a, b, c in place["reference"]:
        s.keep("price.reference", price)
        s.keep("price.factor_a", a)
        s.keep("price.factor_b", b)
        s.keep("price.adjust", struct.unpack("<f", struct.pack("<I", c))[0])
    return place


def equipment(s, who="equipment"):
    item = s.read("I")
    s.keeps(f"{who}.field", s.read("IIIIBfI"))
    return item, s.read("f")


def parse(data):
    s = Stream(data)
    out = {"version": s.read("H")}
    if out["version"] != 47:
        raise ValueError(f"save version {out['version']} is not supported")
    out["saved_at"], out["play_seconds"] = s.read("Q"), s.read("d")
    s.keep("header.f64", s.read("d"))
    first, out["ship_name"], out["tracked"] = s.string(), s.string(), s.string()
    s.keep("header.string", first)
    out["earned"] = s.read("I")
    s.keep("header.constant_84", s.read("I"))
    s.keeps("header.iii", s.read("III"))
    out["stats"] = s.many("I")
    const, small, clock, a, b = s.read("IIQII")
    out["clock"] = f64(clock)
    s.keep("header.const", const)
    s.keep("header.small", small)
    for name, v in (("rank_a", a), ("rank_b", b)):
        s.keep(f"header.{name}", struct.unpack("<f", struct.pack("<I", v))[0])
    s.keep("header.id_list", " ".join(map(str, s.many("I"))))
    n = len(s.count(64))
    out["standing"] = [[s.read("Bf") for _ in range(n)] for _ in range(n)]
    out["player"] = ship(s, "player")
    s.keep("header.code", s.read("I"))
    s.keep("header.list_72", " ".join(map(str, s.many("I"))))
    s.keep("header.flags", " ".join(map(str, s.many("I"))))
    out["stored"] = [equipment(s, "stored") for _ in s.count(500)]
    out["fitted"] = [equipment(s, "fitted") for _ in s.count(500)]
    out["objects"], out["places"] = [], []
    regions = s.count(5000)
    for r in regions:
        s.keeps("region.index_and_unknown", s.read("II"))
        out["objects"] += [ship(s) for _ in s.count()]
        out["places"] += [location(s) for _ in s.count(5000)]
        s.keep("region.ids", *s.many("Q"))
        records = len(s.count(100_000))
        s.keep(f"region[{r:02}].spawn_records", records)
        for _ in range(records):  # 84 bytes each
            s.keeps("spawn_record", s.read("5dfIfffifffII"))
    s.keep("header.tracked_key", s.read("Q"))
    out["missions"] = [mission(s) for _ in s.count(5000)]
    for _ in s.count(5000):
        s.keeps("last_list", s.read("I3d"))
        s.keep("last_list.string", s.string())
    if s.p != len(data):
        raise ValueError(f"{len(data) - s.p} bytes left over")
    out["unknown"] = s.summary()
    return out
