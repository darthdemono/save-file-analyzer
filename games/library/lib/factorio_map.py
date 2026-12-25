"""Factorio 2.0 map data (the level.datN chunks joined): prototype id tables, play time, research and the
production, kill and build statistics. The engine does not document this format. Every layout here was
worked out by comparing real 2.0.76 saves of one map; other versions may not parse, and then say so."""
import re, struct

from lib.common import SaveError

# technologies unlocked by crafting something: their progress record is six bytes, other triggers use two
CRAFT_TRIGGERS = frozenset((
    "agricultural-science-pack", "artificial-soil", "automation-science-pack", "bacteria-cultivation",
    "big-mining-drill", "biochamber", "bioflux", "bioflux-processing", "cryogenic-plant", "cryogenic-science-pack",
    "electromagnetic-plant", "electromagnetic-science-pack", "electronics", "foundry", "holmium-processing",
    "metallurgic-science-pack", "steam-power", "steel-axe", "tungsten-steel",
))


def _count(d, p, width=1):
    """Factorio's space optimised count: one byte, or 255 and then four."""
    if width == 1 and d[p] != 255:
        return d[p], p + 1
    if width == 1:
        p += 1
        width = 4
    return int.from_bytes(d[p : p + width], "little"), p + width


def _name(d, p):
    n, p = _count(d, p)
    b = d[p : p + n]
    if n > 200 or len(b) < n or not all(32 <= c < 127 for c in b):
        raise ValueError("not a name")
    return b.decode(), p + n


def _category(d, p, width):
    """One block of the id table: {prototype type: {id: name}}, counts and ids `width` bytes wide."""
    number = lambda at: (int.from_bytes(d[at : at + width], "little"), at + width)
    kinds, p = number(p)
    if not 0 < kinds < 256:
        raise ValueError("not a category")
    out = {}
    for _ in range(kinds):
        kind, p = _name(d, p)
        if not re.fullmatch(r"[a-z0-9-]+", kind):
            raise ValueError("not a prototype type")
        total, p = number(p)
        ids = out[kind] = {}
        for _ in range(total):
            name, p = _name(d, p)
            i, p = number(p)
            ids[i] = name
    return out, p


def id_tables(d):
    """The blocks the map starts with, mapping every numeric id to a prototype name."""
    p = d.find(b"\x01\x00\x0ccustom-input")
    out = []
    while p >= 0:
        for width in (2, 1, 4):
            try:
                category, p = _category(d, p, width)
                out.append(category)
                break
            except (ValueError, IndexError):
                continue
        else:
            break
    return out


def ticks_played(d):
    """The tick count is written three times in a row, before the map generator settings."""
    head, triple = d[:0x10000], re.compile(rb"(?s)(.{4}\x00{4})\1\1")
    m = triple.search(head)
    while m:
        # a zero byte before the field also matches, one byte early: move on while the next byte matches too
        later = triple.match(head, m.start() + 1)
        if later:
            m = later
            continue
        value = int.from_bytes(m.group(1), "little")
        if value >= 600:
            return value
        m = triple.search(head, m.start() + 1)
    return None


def map_seed(d):
    """The seed sits before the default map width and height (2,000,000 tiles each)."""
    m = re.search(rb"(?s)(.{4})\x80\x84\x1e\x00\x80\x84\x1e\x00", d[:0x10000])
    return int.from_bytes(m.group(1), "little") if m else None


def force(d, index, name):
    """(start of the force record, {surface index: six evolution figures}) or None."""
    key = bytes([index, len(name)]) + name + b"\x00"
    p = d.find(key)
    if p < 0:
        return None
    q = p + len(key)
    surfaces = int.from_bytes(d[q : q + 2], "little")
    q += 2
    out = {}
    for _ in range(surfaces if surfaces < 64 else 0):
        out[int.from_bytes(d[q : q + 2], "little")] = struct.unpack_from("<6d", d, q + 2)
        q += 50
    return p, out


def _technologies(d, p, names):
    """One record per technology in id order: 1, 0, levels researched, has trigger progress, [progress]."""
    valid = lambda at: d[at] == 1 and d[at + 1] == 0 and d[at + 3] < 2
    out = {}
    for i in range(1, len(names) + 1):
        if not valid(p):
            raise ValueError("not a technology record")
        name, done, trigger = names[i], d[p + 2], d[p + 3]
        p += 4
        count = None
        if trigger:
            # craft-item progress is six bytes (two unused, then the items crafted), other triggers two
            first = 6 if name in CRAFT_TRIGGERS else 2
            size = next((n for n in (first, 8 - first) if i == len(names) or valid(p + n)), None)
            if size is None:
                raise ValueError("unknown trigger record")
            if size == 6:
                count = int.from_bytes(d[p + 2 : p + 6], "little")
            p += size
        out[name] = {"levels": done, "crafted": count}
    return out, p


def research(d, start, end, names):
    """Every technology of the force, then the research in progress and its queue."""
    key = struct.pack("<H", len(names) + 1) + b"\x01\x00"
    at = d.find(key, start, end)
    while at >= 0:
        try:
            techs, p = _technologies(d, at + 2, names)
            break
        except (ValueError, IndexError, KeyError):
            at = d.find(key, at + 1, end)
    else:
        raise SaveError("technology list not found")
    out = {"technologies": techs, "current": None, "progress": None, "queue": []}
    if d[p] == 1:
        progress = struct.unpack_from("<d", d, p + 9)[0]
        current, _previous, queued = struct.unpack_from("<HHI", d, p + 18)
        if 0 <= progress <= 1 and queued <= 16:
            out["current"] = names.get(current)
            out["progress"] = progress if current else None
            out["queue"] = [names.get(i, str(i)) for i in struct.unpack_from(f"<{queued}H", d, p + 26)]
    return out


def _flows(d, p, ids, fluid):
    """One counted map of a statistic: {name: total}. Items and entities also carry a quality byte."""
    n, p = _count(d, p)
    out, last = {}, 0
    for _ in range(n):
        if fluid:
            i, value = struct.unpack_from("<Hd", d, p)
            p, ok = p + 10, i > last and 0 <= value < 1e13
        else:
            i, quality, value = struct.unpack_from("<HBQ", d, p)
            p, ok = p + 11, i >= last and 1 <= quality <= 6 and value < 2**40
        if not ok or i not in ids:
            raise ValueError("not a statistic")
        out[ids[i]] = out.get(ids[i], 0) + (round(value) if fluid else value)
        last = i
    return out, p


def _pairs(d, start, end, ids, fluid):
    """(position, gained map, spent map) for every statistic between start and end."""
    record = rb"(?:[\x01-\xff]\x00.{7}[\x3f-\x43]){2}" if fluid else rb"(?:..[\x01-\x06].{5}\x00\x00\x00){2}"
    pattern, out, p = re.compile(rb"(?s)" + record), [], start
    while True:
        m = pattern.search(d, p, end)
        if not m:
            return out
        s = m.start()
        p = s + 1
        for head in (s - 1, s - 5):
            if (head == s - 5 and d[head] != 255) or _count(d, head)[0] < 2:
                continue
            try:
                gained, q = _flows(d, head, ids, fluid)
                spent, q = _flows(d, q, ids, fluid)
            except (ValueError, IndexError, struct.error):
                continue
            out.append((head, gained, spent))
            p = q
            break


def statistics(d, start, end, items, fluids, entities, killable):
    """The force's totals. They follow one another as items, fluids, kills, builds."""
    liquid = _pairs(d, start, end, fluids, True)
    solid = _pairs(d, start, end, items, False)
    things = _pairs(d, start, end, entities, False)
    cut = liquid[0][0] if liquid else (solid[0][0] + 1 if solid else start)
    made = [x for x in solid if x[0] < cut]
    after = [x for x in things if x[0] > cut]
    # nothing that can only be killed is ever built, so the gained map tells the two apart
    kills = [x for x in after if killable.intersection(x[1])]
    builds = [x for x in after if not killable.intersection(x[1])]
    pick = lambda found: {"gained": found[1], "spent": found[2]} if found else {"gained": {}, "spent": {}}
    # ponytail: worked out on Nauvis-only maps; a second surface's blocks are counted here but not read
    return {"items": pick(made[-1] if made else None), "fluids": pick(liquid[0] if liquid else None),
            "kills": pick(kills[0] if kills else None), "builds": pick(builds[0] if builds else None),
            "unread": max(0, len(kills) - 1) + max(0, len(builds) - 1) + max(0, len(liquid) - 1),
            "at": {k: found[0][0] for k, found in (("items", made[-1:]), ("fluids", liquid), ("kills", kills)) if found}}


def decode(d):
    """Everything read from the map. A part that does not parse is reported in "errors", not guessed."""
    out = {"ticks": ticks_played(d), "seed": map_seed(d), "errors": {}}
    tables = id_tables(d)

    def table(kind):
        return next((c for c in tables if kind in c), {})

    ids = lambda kind: {i: n for group in table(kind).values() for i, n in group.items()}
    items, fluids, entities, technologies = ids("item"), ids("fluid"), ids("transport-belt"), ids("technology")
    out["items"] = sorted(items.values())
    out["entityTypes"] = {n: kind for kind, group in table("transport-belt").items() for n in group.values()}
    player, enemy = force(d, 1, b"player"), force(d, 2, b"enemy")
    if not (player and technologies):
        out["errors"]["map"] = "the player force or the id tables were not found"
        return out
    end = enemy[0] if enemy else len(d)
    killable = {n for n, kind in out["entityTypes"].items() if kind in ("tree", "unit", "unit-spawner", "simple-entity")}
    out["evolution"] = {str(k): v for k, v in (enemy[1] if enemy else {}).items()}
    for key, call in (("research", lambda: research(d, player[0], end, technologies)),
                      ("statistics", lambda: statistics(d, player[0], end, items, fluids, entities, killable))):
        try:
            out[key] = call()
        except (SaveError, ValueError, IndexError, KeyError, struct.error) as e:
            out["errors"][key] = str(e)
    return out
