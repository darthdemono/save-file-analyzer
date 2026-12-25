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


class Stream:
    def __init__(self, data):
        self.d, self.p = data, 0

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


def ship(s):
    """One saved object: ship, turret, rock, mine or crate."""
    piloted = s.read("B")
    if piloted > 1:
        raise ValueError(f"not an object at byte {s.p}")
    o = {"name": s.string(), "path": s.string()}
    o["type"] = s.read("4B")[0]
    s.read("IdQBd")
    o["position"] = s.read("3d")
    s.read("9f")
    o["hull"], _, _, o["credits"] = s.read("ffII")
    s.read("Hd")
    o["shields"] = [s.read("2f") for _ in range(4)]
    o["cargo"] = [s.read("3B") for _ in s.count(5000)]
    s.many("I", 5000)
    o["children"] = [ship(s) for _ in s.count(500)]
    if piloted:
        s.read("BI4d3d")
        factions = len(s.count(64))
        if HAS_STANDING[o["type"]]:
            s.read(f"{factions}f") if factions else None
        if HAS_MODIFIERS[o["type"]]:
            s.read("31f")
        s.read("BB")
    return o


def mission(s):
    m = {"id": s.read("I")}
    m["points"] = []
    for _ in s.count(255, "B"):
        _, position, _, _ = s.read("I"), s.read("3d"), s.read("B"), s.read("B")
        s.string()
        m["points"].append(position)
    m["title"], m["text"], m["client"], m["target"], m["station"] = (s.string() for _ in range(5))
    s.read("dIII")
    m["reward"] = s.read("I")
    s.read("BIII")
    m["units"] = s.read("I")
    s.read("dBdBBB")
    for _ in s.count(500):
        s.read("IQ")
    for _ in s.count(500):
        s.read("IIQ")
    s.many("I", 5000)
    return m


def location(s):
    place = {"name": s.string()}
    s.read("BB")
    place["position"] = s.read("3d")
    s.read("IQQIIIIIIIIQQIQQQI")
    s.string()
    place["missions"] = [mission(s) for _ in s.count(500)]
    goods, samples = len(s.count(100)), len(s.count(100))
    place["history"] = [s.read(f"{goods}I") for _ in range(samples)]
    place["reference"] = [s.read("IffI") for _ in range(goods)]
    return place


def equipment(s):
    item = s.read("I")
    s.read("IIIIBfI")
    return item, s.read("f")


def parse(data):
    s = Stream(data)
    out = {"version": s.read("H")}
    if out["version"] != 47:
        raise ValueError(f"save version {out['version']} is not supported")
    out["saved_at"], out["play_seconds"] = s.read("Q"), s.read("d")
    s.read("d")
    _, out["ship_name"], out["tracked"] = s.string(), s.string(), s.string()
    s.read("I")
    out["net_worth"] = s.read("I")
    s.read("III")
    s.many("I")
    s.read("IIQII")
    s.many("I")
    n = len(s.count(64))
    out["standing"] = [[s.read("Bf") for _ in range(n)] for _ in range(n)]
    out["player"] = ship(s)
    s.read("I")
    s.many("I")
    s.many("I")
    out["stored"] = [equipment(s) for _ in s.count(500)]
    out["fitted"] = [equipment(s) for _ in s.count(500)]
    out["objects"], out["places"] = [], []
    for _ in s.count(5000):
        s.read("II")
        out["objects"] += [ship(s) for _ in s.count()]
        out["places"] += [location(s) for _ in s.count(5000)]
        s.many("Q")
        mines = len(s.count(100_000))
        s.p += 84 * mines  # mines and similar, fixed size
    s.read("Q")
    out["missions"] = [mission(s) for _ in s.count(5000)]
    for _ in s.count(5000):
        s.read("I3d")
        s.string()
    if s.p != len(data):
        raise ValueError(f"{len(data) - s.p} bytes left over")
    return out
