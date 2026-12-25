"""Civilization VI compressed game state: map, players, cities, units, research, history.

Every type is stored as the CRC-32 of its database name without the final complement (~crc32), so the
names in db/civ6.json resolve them. Layouts were learned from the MIT-licensed callanriggs/civ6-chronicle and
SamuelH91/Civ6EGRM (tiles, city register, diplomacy, wars, moments, statistics) and from the format notes of
bestander/civ6-savegame-parser (facts only: player tables, city header, unit record); re-implemented here."""
import json
import re
import struct
import zlib
from bisect import bisect
from pathlib import Path

from lib.common import SaveError

DB = json.loads((Path(__file__).resolve().parents[1] / "db" / "civ6.json").read_text(encoding="utf-8"))


def civ6hash(name):
    return (zlib.crc32(name.encode()) ^ 0xFFFFFFFF) & 0xFFFFFFFF


TYPES = {civ6hash(n): (kind, n) for kind, names in DB["kinds"].items() for n in names}
NONE = 0xFFFFFFFF
BARBARIANS, FREE_CITIES = 63, 62
_PREFIX = re.compile(r"^(LOC_)?(CONTINENT|TECH|CIVIC|UNIT|BUILDING|DISTRICT|TERRAIN|FEATURE|RESOURCE|IMPROVEMENT|POLICY|GOVERNMENT|MOMENT|CITY_NAME|"
                     r"GOVERNOR_PROMOTION(_(AMBASSADOR|CARDINAL|EDUCATOR|MERCHANT|RESOURCE_MANAGER))?|PROMOTION)_")


def name(token):
    """English name of a database type, falling back to the identifier made readable."""
    if not token:
        return "none"
    known = DB["names"].get(token) or DB["city_names"].get(token)
    return known or _PREFIX.sub("", token).replace("_", " ").title()


def u32(d, at):
    return struct.unpack_from("<I", d, at)[0]


def i32(d, at):
    return struct.unpack_from("<i", d, at)[0]


def _type(h, kind):
    found = TYPES.get(h)
    return found[1] if found and found[0] == kind else None


def occurrences(data, needle, start=0, end=None):
    end = len(data) if end is None else end
    at = data.find(needle, start, end)
    while at >= 0:
        yield at
        at = data.find(needle, at + 1, end)


def turn_table(s):
    at = s.find(struct.pack("<I", 0xF3E6941E), 0, 4096)
    if at < 0:
        raise SaveError("turn table not found")
    return list(struct.unpack_from("<64i", s, at + 12))


# --- map -------------------------------------------------------------------

_MARKERS = (b"\x0e\0\0\0\x0f\0\0\0\x06\0\0\0", b"\x16\0\0\0\x17\0\0\0\x06\0\0\0", b"\0\0\xff\xff\xff\xff\xff\xff\xff\xff\x06\0\0\0")
_TERRAINS = {civ6hash(n) for n in DB["kinds"]["TERRAIN"]}
_FEATURES = {civ6hash(n) for n in DB["kinds"]["FEATURE"]} | {NONE}
_LONG = {civ6hash(n) for n in ("IMPROVEMENT_SKI_RESORT", "IMPROVEMENT_MOUNTAIN_TUNNEL", "FEATURE_GALAPAGOS", "FEATURE_PAMUKKALE")} | {1765528555}


def _tile_at(s, at):
    return at + 55 <= len(s) and u32(s, at + 12) in _TERRAINS and u32(s, at + 16) in _FEATURES


def tiles(s, size_type):
    """(width, height, [(terrain, feature, resource, improvement, owner), ...]) in row order, or None."""
    for marker in _MARKERS:
        at = s.find(marker)
        if at >= 0 and _tile_at(s, at + len(marker) + 4):
            break
    else:
        return None
    count = i32(s, at + len(marker))
    width, height = DB["map_sizes"].get(size_type, (0, 0))
    if width * height != count:
        width, height = next(((w, h) for w, h in DB["map_sizes"].values() if w * h == count), (count, 1))
    at += len(marker) + 4
    out = []
    for i in range(count):
        if not _tile_at(s, at):
            return None
        flags = s[at + 49]
        length = 55 + {1: 24, 2: 44, 3: 64}.get(u32(s, at + 51), 0) + (17 if flags >= 64 else 0)
        if i + 1 < count:
            # Some tiles carry 20 unannounced bytes; keep the length that lands on the next tile.
            options = (length + 20, length) if u32(s, at + 33) in _LONG or u32(s, at + 16) in _LONG else (length, length + 20)
            length = next((c for c in options if _tile_at(s, at + c)), 0) or next(
                (c for c in range(55, 400) if _tile_at(s, at + c)), 0)
            if not length:
                return None
        owner = s[at + length - 5] if flags >= 64 else None
        row = []
        for off, kind in ((12, "TERRAIN"), (16, "FEATURE"), (27, "RESOURCE"), (33, "IMPROVEMENT")):
            h = u32(s, at + off)
            row.append(None if h == NONE else _type(h, kind))
        out.append((*row, None if owner == 255 else owner))
        at += length
    return width, height, out


# --- typed tables ----------------------------------------------------------

def tables(s, kind, stride, minimum=5, start=0, end=None):
    """Every `[u32 n][n x (type hash, value)]` table of one kind: [(offset, {type: value})].
    Stride 5 holds a byte flag, 6 a u16, 8 an i32. Tables are found by the kind's first database row.
    Types added by mods have no name; they keep their place as "?<hash>" keys."""
    first = struct.pack("<I", civ6hash(DB["rows"][kind][0]))
    out, last = [], 0
    for at in occurrences(s, first, start, end):
        n = u32(s, at - 4) if at >= 4 else 0
        if at < last or not minimum <= n <= 400 or at + n * stride > len(s):
            continue
        entries, unknown = {}, 0
        for p in range(at, at + n * stride, stride):
            h = u32(s, p)
            t = _type(h, "TECH" if kind == "TECHNOLOGY" else kind)
            if t is None:
                unknown += 1
                if h in TYPES or unknown > n // 5:  # a type of another kind, or too much noise: not a table
                    break
                t = f"?{h:08x}"
            entries[t] = s[p + 4] if stride == 5 else struct.unpack_from("<H" if stride == 6 else "<i", s, p + 4)[0]
        else:
            out.append((at, entries))
            last = at + n * stride
    return out


def player_order(turns, starts=(), units=()):
    """Player ids in the order their objects are written. Free cities and barbarians come last in some saves and after
    the first ten players in others; each object holds its owner's units, which tells the two apart."""
    used = [i for i, t in enumerate(turns) if t >= 0 and i < 62]
    extra = [i for i in (FREE_CITIES, BARBARIANS) if turns[i] >= 0]

    def agreement(order):
        return sum(order[k] == u["owner"] for u in units if 0 <= (k := bisect(starts, u["at"]) - 1) < len(order))
    return max(used + extra, [i for i in used if i < 10] + extra + [i for i in used if i >= 10], key=agreement)


def row_order(s):
    """Each database table's row order under this save's rules (DLC shifts it), read from the save's own
    per-type state tables; falls back to the order in db/civ6.json."""
    out = dict(DB["rows"])
    for kind, rows in DB["rows"].items():
        for _, table in tables(s, kind, 8, minimum=len(rows) // 2 or 5):
            out[kind] = list(table)
            break
    return out


def _between(found, start, end):
    return [table for off, table in found if start < off < end]


def players(s, turns, units=()):
    """Research, government, policies and treasury of every player object."""
    done_tech, progress_tech = tables(s, "TECHNOLOGY", 5), tables(s, "TECHNOLOGY", 8)
    done_civic, progress_civic = tables(s, "CIVIC", 5), tables(s, "CIVIC", 8)
    n = sum(t >= 0 for t in turns)
    if not n or len(progress_tech) != n or len(done_tech) != 3 * n or len(progress_civic) != n or len(done_civic) != 2 * n:
        return {}
    order = player_order(turns, [done_tech[3 * i][0] for i in range(n)], units)
    governments = tables(s, "GOVERNMENT", 8)
    units = tables(s, "UNIT", 8, minimum=100)
    policy_tables = _policy_tables(s)
    out, previous = {}, 0
    for i, pid in enumerate(order):
        at = done_tech[3 * i][0]
        object_end = done_tech[3 * i + 3][0] if i + 1 < n else len(s)
        policies = _between(policy_tables, previous, at)
        gov = [t for t in _between(governments, previous, at) if t and set(t.values()) <= {0, 1}]
        trained = _between(units, previous, at)
        out[pid] = {
            "span": (at, object_end),
            "techs": [t for t, v in done_tech[3 * i][1].items() if v],
            "boosted_techs": [t for t, v in done_tech[3 * i + 1][1].items() if v],
            "tech_progress": {t: v / 256 for t, v in progress_tech[i][1].items() if v > 0 and not done_tech[3 * i][1].get(t)},
            "civics": [t for t, v in done_civic[2 * i][1].items() if v],
            "boosted_civics": [t for t, v in done_civic[2 * i + 1][1].items() if v],
            "civic_progress": {t: v / 256 for t, v in progress_civic[i][1].items() if v > 0 and not done_civic[2 * i][1].get(t)},
            "governments": [t for t, v in gov[0].items() if v] if gov else [],
            "policies_ever": [t for t, v in policies[2].items() if v] if len(policies) == 5 else [],
            "policies": [t for t, v in policies[3].items() if v] if len(policies) == 5 else [],
            "units_trained": {t: v for t, v in trained[-1].items() if v > 0} if trained else {},
            "gold": i32(s, at + 1410) / 256, "gold_per_turn": i32(s, at + 1418) / 256,
        }
        previous = at
    return out


def _policy_tables(s):
    """Every 100-200 entry policy flag table. Policies have no fixed first row in db/civ6.json, so the first
    table found anywhere supplies it."""
    anchor = re.compile(b"|".join(re.escape(struct.pack("<I", civ6hash(p))) for p in DB["kinds"]["POLICY"]))
    first = next((m.group() for m in anchor.finditer(s) if 100 <= u32(s, m.start() - 4) <= 200), None)
    out = []
    for p in occurrences(s, first) if first else ():
        n = u32(s, p - 4)
        if not 100 <= n <= 200 or p + n * 5 > len(s):
            continue
        entries = {}
        for q in range(p, p + n * 5, 5):
            t = _type(u32(s, q), "POLICY")
            if t is None:
                break
            entries[t] = s[q + 4]
        else:
            out.append((p, entries))
    return out


# --- cities and units ------------------------------------------------------

_CITY_HEAD = re.compile(rb"(?=(?:[\x00-\x3f]\0\0\0){3}\xff\xff\xff\xff)")
_WONDERS = set(DB["wonders"])


def _register(s):
    """Tile index -> city name, from the "City" records (they keep names players typed)."""
    out = {}
    for at in occurrences(s, b"\x04\0\0\0City"):
        length = u32(s, at + 8)
        if 0 < length < 200:
            fields = at + 12 + length
            out[struct.unpack_from("<H", s, fields + 8)[0]] = s[at + 12 : fields].rstrip(b"\0").decode("utf-8", "replace")
    return out


def cities(s, width, height, grid):
    """City objects, found by their header `id, x, y, owner, founder, founder, -1, id, population`."""
    register, found = _register(s), {}
    for m in _CITY_HEAD.finditer(s):
        at = m.start() - 12  # the header's id field
        if at < 0:
            continue
        cid, x, y, owner, _, founder, _, again, population = struct.unpack_from("<9i", s, at)
        if cid != again or not (0 <= x < width and 0 <= y < height and 0 < population < 200 and 0 <= (cid & 0xFFFF) < 512
                                and (cid >> 16) > (cid & 0xFFFF) and grid[y * width + x][4] == owner):
            continue
        found[(x, y)] = {"id": cid, "owner": owner, "founder": founder, "x": x, "y": y, "population": population, "at": at}
    out = sorted(found.values(), key=lambda c: c["at"])
    for i, city in enumerate(out):
        at = city["at"]
        end = min(out[i + 1]["at"] if i + 1 < len(out) else len(s), at + 30000)
        label = re.compile(rb"(.)\0\0\0(LOC_CITY_NAME_[A-Z0-9_]+)", re.S).search(s, at, min(at + 2500, end))
        city["end"] = end
        city["name"] = name(label.group(2)[: label.group(1)[0]].decode()) if label else None
        city["name"] = city["name"] or name(register.get(city["y"] * width + city["x"]))
        from_name = label.start() if label else at
        built = tables(s, "BUILDING", 6, minimum=40, start=from_name, end=end)
        # The first table is the plot of whatever is in production; the later ones are what stands.
        stands = {}
        for _, table in built[1:]:
            stands.update({b: plot for b, plot in table.items() if b[0] != "?" and plot != 0xFFFF and plot < width * height
                           and grid[plot][4] == city["owner"]})
        # Checked over consecutive autosaves: whatever leaves this set is standing in the next save.
        city["unfinished"] = sorted(b for b, plot in built[0][1].items() if b[0] != "?" and b not in stands and plot != 0xFFFF
                                    and plot < width * height and grid[plot][4] == city["owner"]) if built else []
        city["buildings"] = sorted(stands)
        city["wonders"] = sorted(b for b in stands if b in _WONDERS)
    return out


_UNIT_MARK = struct.pack("<ii", -9999, -9999)


def units(s, width, height):
    """Live units: `type, class, ?, -9999, -9999, x, y, -1, owner`, damage in the second byte at +56."""
    out = []
    for p in occurrences(s, _UNIT_MARK):
        at = p - 12
        if at < 0 or at + 84 > len(s):
            continue
        h, klass, _, _, _, x, y, sep, owner = struct.unpack_from("<Iiiiiiiii", s, at)
        kind = _type(h, "UNIT")
        if not kind or sep != -1 or not (-1 <= klass <= 4 and 0 <= x < width and 0 <= y < height and 0 <= owner < 64):
            continue
        out.append({"type": kind, "owner": owner, "x": x, "y": y, "at": at, "class": klass, "damage": min(s[at + 57], 100),
                    "formation": max(0, struct.unpack_from("<b", s, at + 45)[0])})
    return out


# --- history ---------------------------------------------------------------

def statistics(s, turn):
    """The game's own per-turn graphs and event counters since turn 1: {dataset: [(player, turn, value)]}."""
    at = s.find(b"\x0c\0\0\0GAME_SUMMARY")
    if at < 0:
        return {}
    at += 16
    count = u32(s, at + 4)
    at += 8
    out = {}

    def string():
        nonlocal at
        length = u32(s, at)
        if length > 200:
            raise SaveError("implausible string in the statistics block")
        value = s[at + 4 : at + 4 + length].decode("utf-8", "replace")
        at += 4 + length
        return value

    for _ in range(min(count, 100)):
        key = string()
        string()
        rows = u32(s, at + 9)
        at += 13
        if not key.startswith("REPLAYDATASET_") or rows > 2_000_000 or at + 12 * rows > len(s):
            break
        out[key.removeprefix("REPLAYDATASET_")] = [(p, t, v / 256) for p, t, v in struct.iter_unpack("<iii", s[at : at + 12 * rows]) if t <= turn + 1]
        at += 12 * rows
    return out


def moments(s, turn, width, height, rows_of, start=0):
    """The game's historic moments: `hash, turn, x, y, player, id, era, ?, count, (MOMENT_DATA hash, value)*`.
    Values are row numbers in the game's tables; they are trusted only when wonders and natural wonders decode as such."""
    hashes = [struct.pack("<I", civ6hash(n)) for n in DB["kinds"]["MOMENT"]]
    out, sane, gp_ok = {}, True, True
    for m in re.compile(b"|".join(map(re.escape, hashes))).finditer(s, start):
        at = m.start()
        if at + 33 > len(s):
            continue
        t, x, y, player, mid = struct.unpack_from("<5i", s, at + 4)
        located = 0 <= x < width and 0 <= y < height
        if not (0 <= t <= turn and 0 <= player < 64 and 0 <= mid < 1_000_000 and (located or x == y == -9999)) or mid in out:
            continue
        data, count = {}, u32(s, at + 29)
        if count <= 16 and at + 33 + 8 * count <= len(s):
            for i in range(count):
                key, value = struct.unpack_from("<Ii", s, at + 33 + 8 * i)
                label = _type(key, "MOMENT_DATA")
                if not label:
                    data = {}
                    break
                data[label.removeprefix("MOMENT_DATA_")] = value
        city, end = None, at + 33 + 8 * count  # a length-prefixed city tag follows the pairs, when there is one
        if count <= 16 and 0 < u32(s, end) < 64 and s.startswith(b"LOC_CITY_NAME_", end + 4):
            city = s[end + 4 : end + 4 + u32(s, end)].rstrip(b"\0").decode("ascii", "replace")
        kind = TYPES[u32(s, at)][1]
        subjects = {}
        for key, value in data.items():
            rows = rows_of.get("RELIGION" if key == "OLD_RELIGION" else key)
            if rows and 0 <= value < len(rows) and rows[value][0] != "?":
                subjects[key] = rows[value]
        if kind.endswith("_WONDER") and "BUILDING" in subjects and subjects["BUILDING"] not in _WONDERS:
            sane = False
        if "NATURAL_WONDER" in kind and "FEATURE" in subjects and subjects["FEATURE"] not in DB["natural_wonders"]:
            sane = False
        if kind.startswith("MOMENT_RELIGION_FOUNDED") and "GREAT_PERSON_INDIVIDUAL" in data:
            if DB["great_person_classes"].get(subjects.get("GREAT_PERSON_INDIVIDUAL")) != "GREAT_PERSON_CLASS_PROPHET":
                subjects.pop("GREAT_PERSON_INDIVIDUAL", None)  # great people rows differ from the lookup: name none
                gp_ok = False
        out[mid] = {"type": kind, "turn": t, "player": player, "city": city, "subjects": subjects,
                    "players": [data[k] for k in ("CITY_STATE_PLAYER", "TARGET_PLAYER") if k in data]}
    found = sorted(out.values(), key=lambda v: v["turn"])
    for v in found:
        if not sane:
            v["subjects"] = {}
        elif not gp_ok:
            v["subjects"].pop("GREAT_PERSON_INDIVIDUAL", None)
    return found, sane and gp_ok


def diplomacy(s, start, end):
    """One player's relations, from the state machines in their object (between two offsets): per other player
    in id order `u32 other, u32 length, "DIPLO_STATE_current", blob`, then the reachable states.
    Returns ({other: state}, {other: envoys}); the envoy counts sit 1583 bytes before the first block."""
    out, expected, first = {}, 0, None
    for at in occurrences(s, b"DIPLO_STATE_", start, end):
        length, head = u32(s, at - 4), 0
        if expected >= 64 or not 12 < length < 48 or at + length + 4 > len(s):
            continue
        head = u32(s, at + length)
        # The current state is followed by a flag blob whose first byte is zero; a reachable one by its index.
        if i32(s, at - 8) == expected and head & 0xFF == 0 and head:
            out[expected] = s[at + 12 : at + length].decode("ascii", "replace")
            first = at if first is None else first
            expected += 1
    envoys = {}
    at = (first or 0) - 1583
    if at >= 8 and u32(s, at - 8) == 0x40000000 and u32(s, at + 63 * 4) == 0x05000000:
        counts = struct.unpack_from("<63i", s, at)
        if all(0 <= c <= 200 for c in counts):
            envoys = {i: c for i, c in enumerate(counts) if c}
    return out, envoys


def wars(s, turn):
    """War declarations as (turn, attacker, defender)."""
    tag = bytes.fromhex("ac1edfebac1edfeb")
    out = set()
    for at in occurrences(s, tag):
        t, attacker, _, defender = struct.unpack_from("<4I", s, at + 8)
        if t <= turn and attacker < 64 and defender < 64:
            out.add((t, attacker, defender))
    return sorted(out)
