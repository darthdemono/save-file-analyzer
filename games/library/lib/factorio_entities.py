"""Factorio 2.0 map data, the part after the totals: everything standing on the map (positions, ore left, enemies,
ghosts), chest, vehicle and character inventories, pollution, the history behind the game's graphs and the
achievements the map keeps count of. The engine does not document this. The layouts were worked out on thirteen
real 2.0.76 saves of one Nauvis map and checked against the game's own totals; whatever does not parse is counted
as unread, never guessed."""
import re, struct

from lib.common import SaveError
from lib.factorio_map import _count, id_tables

CHUNK = 8192  # a chunk is 32 tiles, positions are 1/256 tile
FAR = 2048  # an entity may lie this far outside the chunk that lists it
# ticks one graph sample covers, finest first; every graph keeps 300 samples (5 s, 1 min, 10 min, 1 h, 10 h, 50 h, 250 h, 1000 h)
WIDTHS = (1, 12, 120, 720, 7200, 36000, 180000, 720000)
# bodies whose length is not known are skipped to the next certain header, never shorter than this
SHORTEST = {
    "electric-pole": 19, "wall": 15, "solar-panel": 24, "inserter": 90, "roboport": 170, "pipe": 60, "pipe-to-ground": 60,
    "accumulator": 38, "underground-belt": 60, "splitter": 150, "mining-drill": 80, "furnace": 100, "generator": 100,
    "assembling-machine": 100, "boiler": 150, "turret": 75, "unit": 140, "unit-spawner": 45, "beacon": 30, "lamp": 43,
    "radar": 70, "storage-tank": 50, "corpse": 15, "construction-robot": 80, "lab": 60, "electric-turret": 80,
    "ammo-turret": 80, "character": 500, "car": 200, "container": 20, "logistic-container": 20,
    "constant-combinator": 20, "pump": 60}
# types without the owner, 1, unit number start that built things have
LOOSE = {"corpse", "item-entity", "character-corpse", "fire", "smoke", "smoke-with-trigger", "trivial-smoke", "explosion",
         "particle-source", "cliff", "item-request-proxy", "projectile", "stream", "beam", "sticker", "highlight-box",
         "plant", "logistic-robot", "construction-robot", "combat-robot"}
# extra bytes of an item stack that carries its own state, by prototype type; an armour with a filled grid is not read
STATE = {"ammo": 4, "tool": 8, "repair-tool": 8, "item": 0, "module": 0, "gun": 0, "capsule": 0, "rail-planner": 0}
PLAIN_VEHICLE = bytes.fromhex("00000001000000010000803f000000010100010001")
UNREADABLE = (ValueError, IndexError, struct.error)


def _u16(d, p):
    return d[p] | d[p + 1] << 8


# --- chunks -----------------------------------------------------------------------------------------------------

def frames(d):
    """[start, entity section, end] of every chunk that has tiles."""
    out, p = [], d.find(b"\x43\x3a")
    while p >= 0:
        n = _u16(d, p + 6) if p + 8 <= len(d) else 0
        q = p + 8 + n
        if n and d[q : q + 2] == b"\x2f\x54":
            out.append([p, q + 2, len(d)])
            p = q
        p = d.find(b"\x43\x3a", p + 1)
    for a, b in zip(out, out[1:]):
        a[2] = b[0]
    return out


def chunk_table(d, count):
    """Chunk coordinates, in the order of the frames. The table ends where the surface's name starts."""
    at = d.find(b"\x06nauvis\x00")
    while at >= 0:
        for n in range(count, count + 4000):
            p = at - 9 * n - 4
            if p < 0:
                break
            if int.from_bytes(d[p : p + 4], "little") == n:
                rows = list(struct.iter_unpack("<iiB", d[p + 4 : at]))
                if all(a[:2] < b[:2] for a, b in zip(rows, rows[1:])):
                    kept = [r[:2] for r in rows if r[2]]
                    if len(kept) == count:
                        return kept
        at = d.find(b"\x06nauvis\x00", at + 1)
    raise SaveError("the chunk table was not found")


def section_end(d, b, end):
    """Where the entity list of a chunk stops: a zero id, then the marker, two tick counts and the pollution."""
    k = d.find(b"\0\0\x2f\x45", b, end)
    while k >= 0 and (any(d[k + 8 : k + 12]) or any(d[k + 16 : k + 20])):
        k = d.find(b"\0\0\x2f\x45", k + 1, end)
    if k < 0:
        raise SaveError("a chunk's entity list has no end")
    return k


# --- entities ---------------------------------------------------------------------------------------------------

class Walker:
    """Steps through the entity list of one chunk after another."""

    def __init__(self, d, types):
        self.d, self.types, self.cx, self.cy = d, types, 0, 0

    def header(self, p, x, y):
        """id, position (relative to the last entity, or absolute after 0x7fff), flags."""
        d = self.d
        i = _u16(d, p)
        if i not in self.types:
            return None
        dx, dy = struct.unpack_from("<hh", d, p + 2)
        if dx == 0x7FFF:
            x, y = struct.unpack_from("<ii", d, p + 4)
            x, y, q = x - self.cx * CHUNK, y - self.cy * CHUNK, p + 12
        else:
            x, y, q = x + dx, y + dy, p + 6
        if not (-FAR <= x <= CHUNK + FAR and -FAR <= y <= CHUNK + FAR):
            return None
        return i, x, y, _u16(d, q), q + 2

    def known(self, kind, q):
        """End of a body whose length is known, None when it is not or does not look right."""
        d = self.d
        if kind == "tree":
            return q + 3 if d[q + 2] in (0, 255) else None
        if kind == "resource":
            return q + 6 if d[q + 4] == 0 and d[q + 5] < 8 else None
        if kind == "simple-entity":
            return q + 1
        if kind == "fish":
            return q + 19 if d[q + 7 : q + 15] == b"\0\0\0\0\0\0\xf0\x3f" else None
        if kind == "tile-ghost":
            return q + 12 if d[q + 9 : q + 12] == b"\0\1\1" and d[q + 8] and not any(d[q + 4 : q + 8]) else None
        if kind == "transport-belt" and not any(d[q + 7 : q + 10]):
            return next((q + n for n in (41, 42, 43) if d[q + n - 1] == 0 == d[q + n - 2] and d[q + n - 3] in (0, 4, 8, 12)), None)

    def built(self, q):
        d = self.d
        return (d[q] in (1, 2, 3) and d[q + 1] == 1 and any(d[q + 2 : q + 6]) and d[q + 5] < 16
                and not any(d[q + 7 : q + 10]) and d[q + 10] < 4)

    def ghost(self, q):
        d = self.d
        return (any(d[q : q + 3]) and not any(d[q + 4 : q + 9]) and _u16(d, q + 9) in self.types and not any(d[q + 11 : q + 15]))

    def certain(self, p, x, y, end, depth=2):
        """Is there a header at p beyond doubt? Short bodies are followed two entities further."""
        if p == end:
            return True
        h = self.header(p, x, y) if p + 10 <= end else None
        if not h:
            return False
        i, x, y, flags, q = h
        kind = self.types[i]
        if kind in ("tree", "resource", "simple-entity", "fish", "tile-ghost"):
            n = None if flags & 0xFF else self.known(kind, q)
            return n is not None and (depth == 0 or self.certain(n, x, y, end, depth - 1))
        if kind == "entity-ghost":
            return flags == 0 and self.ghost(q)
        return flags in (0, 8) and self.built(q)

    def plausible(self, p, x, y, end):
        if p == end:
            return True
        h = self.header(p, x, y) if p + 10 <= end else None
        if not h:
            return False
        kind = self.types[h[0]]
        if kind in ("tree", "resource", "simple-entity", "fish", "tile-ghost", "transport-belt", "entity-ghost"):
            return self.certain(p, x, y, end, 0)
        return not h[3] & 0xFF00 and (kind in LOOSE or self.built(h[4]))

    def chunk(self, at, b, end):
        """(id, x, y, body start, body end) for every entity; x and y in 1/256 tile from the map centre."""
        self.cx, self.cy = at
        d, p, x, y = self.d, b, 0, 0
        for lists in (True, True, False, False):  # two groups of lists per force, then two plain lists
            n, p = _count(d, p)
            for _ in range(n if lists else 0):
                n, p = _count(d, p)
                p += n
            p += 0 if lists else n
        while p != end:
            h = self.header(p, x, y)
            if not h:
                raise ValueError("not an entity")
            i, x, y, _, q = h
            kind = self.types[i]
            n = self.known(kind, q)
            if n is None or not self.plausible(n, x, y, end):
                n = next((z for z in range(q + SHORTEST.get(kind, 1), end + 1) if self.certain(z, x, y, end)), None)
                if n is None:
                    raise ValueError("an entity has no end")
            yield i, x + self.cx * CHUNK, y + self.cy * CHUNK, q, n
            p = n


# --- item stacks ------------------------------------------------------------------------------------------------

def stack(d, p, items):
    """((name, count) or None, end) of one inventory slot. items: id -> (prototype type, name)."""
    i = _u16(d, p)
    if not i:
        return None, p + 2
    if i not in items or not 1 <= d[p + 2] <= 6 or d[p + 3] > 1:
        raise ValueError("not an item stack")
    (kind, name), own = items[i], d[p + 3]
    p += 4
    if own:  # its own number, health, whether it spoils and when, then what the type needs
        health, spoils = struct.unpack_from("<fB", d, p + 8)
        if not 0 < health <= 1 or spoils > 1:
            raise ValueError("not an item's state")
        p += 21 if spoils else 13
        if kind == "armor" and d[p : p + 9] == b"\0\0\0\0\0\0\xf0\x3f\0":  # nothing in its grid
            p += 9
        elif kind == "item-with-entity-data" and d[p : p + 21] == PLAIN_VEHICLE:
            p += 21
        elif kind in STATE:
            p += STATE[kind]
        else:
            raise ValueError(f"a {kind} with contents of its own")
    count, p = _count(d, p)
    if not 1 <= count <= 1000000:
        raise ValueError("not a stack size")
    return (name, count), p


def inventory(d, p, items, partial=False):
    """(slots, slots read, {name: count}, end). It closes with the red bar: 0xffff, or the slot it stands at."""
    slots, out = _u16(d, p), {}
    p += 2

    def slots_from(p, count):
        found = {}
        for i in range(count):
            try:
                got, p = stack(d, p, items)
            except UNREADABLE:
                return found, i, p
            if got:
                found[got[0]] = found.get(got[0], 0) + got[1]
        return found, count, p

    out, done, p = slots_from(p, slots)
    if done < slots and not partial:
        raise ValueError("an item with contents of its own")
    if done < slots:
        # a blueprint or planner: its length is unknown, so go on where all the slots after it fit up to the bar
        for z in range(p + 12, min(len(d) - 4, p + 50000)):
            if _u16(d, z) not in items:
                continue
            for skipped in range(1, 11):  # as many of them as stand in a row
                need = slots - done - skipped
                rest, more, stop = slots_from(z, need)
                if more < need - 1 or len(rest) < 5:
                    continue
                if more < need or d[stop : stop + 2] == b"\xff\xff":  # the last slot may hold another one
                    return slots, slots - skipped - (need - more), {n: out.get(n, 0) + rest.get(n, 0) for n in {**out, **rest}}, stop + 2
        return slots, done, out, p
    bar = _u16(d, p)
    if bar != 0xFFFF and bar > slots:
        raise ValueError("an inventory has no end")
    return slots, slots, out, p + 2


def worn(d, q, end, items, equipment):
    """The armour slot, and the equipment in its grid when the count before the grid's list agrees."""
    for m in re.compile(rb"(?s)\x01\0(..)[\x01-\x06][\0\x01]").finditer(d, q, end):
        kind, name = items.get(_u16(m.group(1), 0), (None, None))
        if kind != "armor":
            continue
        entry = re.compile(rb"(?s)(..)[\x01-\x06][\0-\x1f]\0\0\0[\0-\x1f]\0\0\0\x01\x01\x02\0\0\0")
        found = [e for e in entry.finditer(d, m.end(), end) if _u16(e.group(1), 0) in equipment]
        grid = {}
        if found and int.from_bytes(d[found[0].start() - 4 : found[0].start()], "little") == len(found):
            for e in found:
                name_of = equipment[_u16(e.group(1), 0)]
                grid[name_of] = grid.get(name_of, 0) + 1
        return {"armor": name, "grid": grid}
    return {}


def carried(d, q, end, items, equipment):
    """A character's armour, main inventory, weapons and ammunition, found by their shape inside its record."""
    kinds = {name: kind for kind, name in items.values()}
    out = {}
    z = d.find(b"\xff\xff", q, end)
    while z >= 0 and "main" not in out:
        try:
            if 80 <= _u16(d, z + 2) <= 1000:
                slots, done, held, _ = inventory(d, z + 2, items, partial=True)
                if done == slots or done >= 20:
                    out["main"] = {"slots": slots, "read": done, "items": held}
                    out.update(worn(d, q, z, items, equipment))
                    break
        except UNREADABLE:
            pass
        z = d.find(b"\xff\xff", z + 1, end)
    for m in re.compile(rb"(?s)(?=[\x03-\x08]\0)").finditer(d, max(z, q), end):
        try:
            slots, _, guns, p = inventory(d, m.start(), items)
            if not guns or any(kinds[n] != "gun" for n in guns) or _u16(d, p) != slots:
                continue
            _, _, ammo, p = inventory(d, p + 4 + 2 * slots, items)  # behind the weapon slots' filters
            if all(kinds[n] == "ammo" for n in ammo):
                out.update(guns=guns, ammo=ammo)
                break
        except UNREADABLE:
            continue
    return out


# --- graphs -----------------------------------------------------------------------------------------------------

def _totals(d, p, width, unit):
    """Three counted maps: in, out, stored. Keys are ids, with a quality byte when width is 3."""
    out = []
    for _ in range(3):
        n, p = _count(d, p)
        part, last = {}, b""
        for _ in range(n):
            key, value = bytes(d[p : p + width]), struct.unpack_from("<" + unit, d, p + width)[0]
            if not 0 <= value < 1e18 or (last and key[1::-1] < last[1::-1]):
                raise ValueError("not totals")
            part[key], last = value, key
            p += width + 8
        out.append(part)
    return out, p


def _samples(d, p, width):
    """One time scale of a graph: three maps of (samples oldest first, what the running sample holds)."""
    out = []
    for _ in range(3):
        n = int.from_bytes(d[p : p + 4], "little")
        if n > 2000:
            raise ValueError("not samples")
        p, part = p + 4, {}
        for _ in range(n):
            key, count = bytes(d[p : p + width]), _u16(d, p + width)
            if count > 300:
                raise ValueError("not samples")
            p += width + 2
            values = struct.unpack_from(f"<{count}f", d, p)
            part[key] = values, struct.unpack_from("<d", d, p + 4 * count)[0]
            p += 4 * count + 8
        out.append(part)
    return out, p


def history(d, at, width, unit, ticks):
    """(ticks per sample, samples) at the finest scale that still reaches back to the start of the map.
    The eight scales are stored right before the totals, so they are found from the back."""
    totals = _totals(d, at, width, unit)[0]
    level = next((i for i, w in enumerate(WIDTHS) if ticks <= 300 * w), len(WIDTHS) - 1)
    limit = (len(totals[0]) + len(totals[1]) + len(totals[2])) * (1210 + width) + 12
    end = at
    for _ in range(len(WIDTHS) - level):
        z, found = end - 8, None
        while found is None:
            z = d.rfind(b"\0\0", max(0, end - limit), z + 1)
            if z < 2:
                raise SaveError("the graph behind a total was not found")
            if bytes(d[z + 2 : z + 2 + width]) not in totals[0] or not 0 < _u16(d, z - 2) <= len(totals[0]):
                continue
            try:
                got, stop = _samples(d, z - 2, width)
            except UNREADABLE:
                continue
            if stop == end and got[0].keys() <= totals[0].keys() and got[1].keys() <= totals[1].keys():
                found = got
        end = z - 2
    # at this scale nothing has dropped out yet, so samples and total must agree
    for part, total in zip(found[:2], totals):
        for key, (values, running) in part.items():
            if abs(sum(values) + running - total[key]) > 0.001 * max(1, total[key]):
                raise SaveError("a graph does not add up to its total")
    return WIDTHS[level], found


def _named(samples, names):
    """What came in as {name: samples}, qualities joined, the running sample last."""
    out = {}
    for key, (values, running) in samples[0].items():
        name, line = names[_u16(key, 0)], [round(v) for v in (*values, running)]
        old = out.get(name, [])
        size = max(len(old), len(line))
        out[name] = [a + b for a, b in zip([0] * (size - len(old)) + old, [0] * (size - len(line)) + line)]
    return out


def _sums(totals, names):
    out = []
    for part in totals[:2]:
        joined = {}
        for key, value in part.items():
            joined[names[_u16(key, 0)]] = joined.get(names[_u16(key, 0)], 0) + value
        out.append(joined)
    return out


def power(d, end, names, ticks):
    """Every electric network older than five seconds: joules used and made by type, with the graph."""
    out, z = [], d.find(b"\x2c\x01", 0, end)  # 300 samples, the finest scale of the first consumer
    while z >= 0:
        p = z - 7
        step = z + 1
        if p >= 0 and d[p + 2 : p + 4] == b"\0\0" and 0 < _u16(d, p) < 400 and _u16(d, p + 4) in names and 1 <= d[p + 6] <= 6:
            try:
                for _ in WIDTHS:
                    last, p = _samples(d, p, 3)
                totals, q = _totals(d, p, 3, "d")
                if last[0].keys() == totals[0].keys() and last[1].keys() == totals[1].keys() and totals[1]:
                    width, samples = history(d, p, 3, "d", ticks)
                    used, made = _sums(totals, names)
                    made_first = [samples[1], samples[0]]  # a network lists its consumers as what comes in
                    out.append({"used": used, "made": made, "width": width, "graph": _named(made_first, names)})
                    step = q
            except (*UNREADABLE, KeyError, SaveError):
                pass
        z = d.find(b"\x2c\x01", step, end)
    return out


def pollution(d, start, names, ticks):
    """Pollution made by source and absorbed by what, kept after the last chunk; found by the ground's own entry."""
    for i in (i for i, n in names.items() if n in ("tile-proxy", "tree-proxy")):
        key = struct.pack("<H", i)
        z = d.find(key, start)
        while z >= 0:
            for p in range(z - 1, max(start, z - 1200), -1):
                if not 0 < d[p] < 100 or any(_u16(d, p + 1 + 10 * k) not in names for k in range(d[p])):
                    continue
                try:
                    totals = _totals(d, p, 2, "d")[0]
                    if totals[0] and key in totals[1]:
                        width, samples = history(d, p, 2, "d", ticks)
                        made, absorbed = _sums(totals, names)
                        return {"made": made, "absorbed": absorbed, "width": width, "graph": _named(samples, names)}
                except (*UNREADABLE, KeyError, SaveError):
                    continue
            z = d.find(key, z + 1)
    raise SaveError("the pollution totals were not found")


# --- achievements -----------------------------------------------------------------------------------------------

def achievements(d, start):
    """The counters the map itself keeps. Whether an achievement was earned is Steam's to know, not the save's."""
    def after(kind, name):
        key = b"".join(bytes([len(t)]) + t for t in (kind + b"-achievement", name))
        at = d.find(key, start)
        return at + len(key) if at >= 0 else None

    out = {}
    p = after(b"construct-with-robots", b"you-are-doing-it-right")
    if p:
        out["byRobots"], out["byHand"] = struct.unpack_from("<II", d, p)
    p = after(b"dont-craft-manually", b"lazy-bastard")
    if p:
        out["handCrafted"] = struct.unpack_from("<I", d, p)[0]
    return out


# --- everything -------------------------------------------------------------------------------------------------

def _patches(tiles):
    """Ore tiles grouped into patches: [amount, tiles, x, y], tiles up to three apart belong together."""
    left, out = dict(tiles), []
    while left:
        (at, amount) = left.popitem()
        todo, total, n, sx, sy = [at], amount, 1, at[0], at[1]
        while todo:
            x, y = todo.pop()
            for near in [(x + i, y + j) for i in range(-3, 4) for j in range(-3, 4)]:
                if near in left:
                    total, n, sx, sy = total + left.pop(near), n + 1, sx + near[0], sy + near[1]
                    todo.append(near)
        out.append([total, n, round(sx / n), round(sy / n)])
    return sorted(out, reverse=True)


def world(d, entities, kinds, items, equipment):
    """Walks every chunk. entities: id -> name, kinds: id -> prototype type."""
    parts = frames(d)
    if not parts:
        raise SaveError("no chunks found")
    where = chunk_table(d, len(parts))
    walker = Walker(d, kinds)
    ore, wells = {}, {}
    out = {"chunks": len(parts), "badChunks": 0, "standing": {}, "enemies": {}, "nests": [], "ghosts": {},
           "chests": [], "chestsUnread": 0, "characters": [], "vehicles": [], "cloud": {"total": 0, "chunks": 0, "worst": [0, 0, 0]}, "end": parts[-1][1]}

    def add(group, name, by=1):
        out[group][name] = out[group].get(name, 0) + by

    for at, (_, b, stop) in zip(where, parts):
        end = section_end(d, b, stop)
        out["end"] = end
        cloud = struct.unpack_from("<d", d, end + 20)[0]
        if 0 < cloud < 1e9:
            out["cloud"]["total"] += cloud
            out["cloud"]["chunks"] += 1
            out["cloud"]["worst"] = max(out["cloud"]["worst"], [cloud, at[0] * 32 + 16, at[1] * 32 + 16])
        try:
            for i, x, y, q, stop in walker.chunk(at, b, end):
                name, kind = entities[i], kinds[i]
                x, y = x / 256, y / 256
                if kind == "resource":
                    amount = int.from_bytes(d[q : q + 4], "little")
                    (ore if stop == q + 6 else wells).setdefault(name, {})[int(x // 1), int(y // 1)] = amount
                elif kind == "entity-ghost":
                    add("ghosts", entities[_u16(d, q + 9)])
                elif kind == "tile-ghost":
                    add("ghosts", "tile-ghost")
                elif kind == "tree" or kind in LOOSE or not walker.built(q):
                    pass
                elif d[q] == 2:
                    if kind in ("unit", "unit-spawner", "turret"):
                        add("enemies", name)
                    if kind == "unit-spawner":
                        out["nests"].append([round(x), round(y)])
                    continue
                elif d[q] == 1:
                    add("standing", name)
                if kind in ("container", "logistic-container"):
                    try:
                        slots, _, held, _ = inventory(d, q + 13, items)
                        out["chests"].append([name, round(x), round(y), slots, held])
                    except UNREADABLE:
                        out["chestsUnread"] += 1
                elif kind == "character":
                    out["characters"].append({"x": round(x), "y": round(y), **carried(d, q, end, items, equipment)})
                elif kind == "car":
                    trunk = None
                    for z in range(q + 80, stop - 4):
                        if _u16(d, z) >= 40 and d[z + 1] == 0:
                            try:
                                trunk = inventory(d, z, items)
                                break
                            except UNREADABLE:
                                pass
                    out["vehicles"].append({"name": name, "x": round(x), "y": round(y), "trunk": trunk and trunk[2]})
        except (*UNREADABLE, KeyError):
            out["badChunks"] += 1
    for name in ore.keys() & wells.keys():  # an ore tile being mined has a longer record
        ore[name].update(wells.pop(name))
    out["ore"] = {name: _patches(tiles) for name, tiles in ore.items()}
    out["wells"] = {name: sorted(([v, 1, *k] for k, v in tiles.items()), reverse=True) for name, tiles in wells.items()}
    return out


def decode(d, base):
    """Everything of the map that factorio_map does not read; base is what factorio_map.decode returned."""
    tables, out = id_tables(d), {"errors": {}}
    table = lambda kind: next((c for c in tables if kind in c), {})
    entities = {i: n for group in table("transport-belt").values() for i, n in group.items()}
    kinds = {i: kind for kind, group in table("transport-belt").items() for i in group}
    items = {i: (kind, n) for kind, group in table("item").items() for i, n in group.items()}
    equipment = {i: n for kind, group in table("battery-equipment").items() for i, n in group.items()}
    fluids = {i: n for group in table("fluid").values() for i, n in group.items()}
    ticks, places = base.get("ticks"), base.get("statistics", {}).get("at", {})

    def part(key, call):
        try:
            return call()
        except (SaveError, *UNREADABLE, KeyError) as e:
            out["errors"][key] = str(e)

    def graph(kind, width, names):
        size, samples = history(d, places[kind], width, "d" if kind == "fluids" else "Q", ticks)
        return {"width": size, "graph": _named(samples, names)}

    out["world"] = part("map itself", lambda: world(d, entities, kinds, items, equipment))
    if ticks and out["world"]:
        end = out["world"].pop("end")
        out["power"] = part("power networks", lambda: power(d, end, entities, ticks))
        out["pollution"] = part("pollution totals", lambda: pollution(d, end, entities, ticks))
        out["counters"] = part("achievement counters", lambda: achievements(d, end))
        names = {"items": (3, {i: n for i, (_, n) in items.items()}), "fluids": (2, fluids), "kills": (3, entities)}
        out["graphs"] = {k: part(f"{k} graph", lambda: graph(k, *names[k])) for k in names if places.get(k) is not None}
    return out
