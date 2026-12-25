"""Civilization VI compressed game state, second half: what each city is making and storing, its religions and
loyalty, unit experience, great person points, faith, favour, governors and founded religions.

Layouts were checked field by field against runs of consecutive autosaves (facts first read in the format notes of
bestander/civ6-savegame-parser; re-implemented here). Amounts are fixed point, 256 to the unit.
Not in the file: a city's yields per turn, housing, amenities and the cost of units and buildings. The game works them out."""
import re
import struct
from bisect import bisect

from lib.civ6_state import (
    DB,
    NONE,
    TYPES,
    _type,
    civ6hash,
    i32,
    occurrences,
    tables,
    u32,
)

_ITEMS = {0: "UNIT", 1: "BUILDING", 2: "DISTRICT", 3: "PROJECT"}
_QUEUED = re.compile(rb"(?=(.{4})\x02\0\0\0\1([\0-\3])\0{3}\0{4}(.{4})\0{4}(.{8}))", re.S)
_RELIGIONS = re.compile(rb"(?=(.{4})([\x01-\x1e])\0{3}\x05\0{3}\xff{4})", re.S)
_LOYALTY = re.compile(rb"(?=\x0e\0{3}(.{4})(.{4})\0{4}.{28}\0\0\0\x80.{12}(.{4}))", re.S)
_LEVELS = {NONE} | {civ6hash(f"LOYALTY_LEVEL_{n}") for n in range(4)}
_BORDER = re.compile(rb"\0\x11\0{3}(.{4})([\0-\x7f])\0{3}\0{4}\xff{4}", re.S)
_FOOD = struct.pack("<i", 23)


def _any(kind):
    return b"(?:" + b"|".join(re.escape(struct.pack("<I", civ6hash(n))) for n in DB["kinds"][kind]) + b")"


def _hash(name):
    return re.escape(struct.pack("<I", civ6hash(name)))


# --- cities ----------------------------------------------------------------

def _production(s, at, end):
    """The build queue, first item in production: `u32 length, then per item tag, 2, tag, u8-kind, 0, type, 0, x, y`,
    and the production banked per item (a city keeps it when it switches)."""
    queue, first = [], None
    for m in _QUEUED.finditer(s, at, end):
        kind = _type(struct.unpack("<I", m[3])[0], _ITEMS[m[2][0]])
        if not kind:
            continue
        if first is None:
            first = m.start()
        x, y = struct.unpack("<ii", m[4])
        queue.append({"type": kind, "plot": (x, y) if m[2][0] in (1, 2) and x >= 0 and y >= 0 else None})
    if first is None or i32(s, first - 4) != len(queue):
        return [], {}
    banked = {}
    for kind in _ITEMS.values():  # the first table of each kind after the queue; later ones are weights
        for _, table in tables(s, kind, 8, start=first, end=end)[:1]:
            banked.update({t: v / 256 for t, v in table.items() if v > 0 and t[0] != "?"})
    return queue, banked


def _religions(s, at, end, population):
    """`majority | -1, u32 n, n x (5, religion | -1, followers, pressure, u8)`; the followers add up to the citizens.
    Returns (offset, majority, [(religion or None, followers, pressure)])."""
    for m in _RELIGIONS.finditer(s, at, end):
        out, p = [], m.start() + 8
        for _ in range(m[2][0]):
            five, h, followers, pressure = struct.unpack_from("<iIii", s, p)
            faith = None if h == NONE else _type(h, "RELIGION")
            if five != 5 or (h != NONE and not faith):
                break
            out.append((faith, followers, pressure / 256))
            p += 17
        else:
            if sum(f for _, f, _ in out) == population:
                return m.start(), _type(u32(s, m.start()), "RELIGION"), out
    return None, None, []


def _loyalty(s, at, end):
    for m in _LOYALTY.finditer(s, at, end):
        value, change = struct.unpack("<ii", m[1] + m[2])
        if 0 <= value <= 25600 and struct.unpack("<I", m[3])[0] in _LEVELS:
            return value / 256, change / 256
    return None


def city(s, at, end, population):
    """Everything about the city object whose header is at `at`."""
    queue, banked = _production(s, at, end)
    block, majority, faiths = _religions(s, at, end, population)
    food = None
    if block and s[block - 137 : block - 133] == _FOOD:  # `23, food` sits a fixed way before the religions
        food = i32(s, block - 133) / 256
    # `citizens, u8 0, 17, culture, tiles gained, 0, -1`: culture saved for the next border tile, spent when one is gained.
    border = _BORDER.search(s, at, min(at + 8000, end))
    return {"border": i32(border[1], 0) / 256 if border and 0 <= i32(border[1], 0) < 1 << 24 else None, "queue": queue, "banked": banked, "majority": majority, "religions": faiths, "food": food, "loyalty": _loyalty(s, at, end)}


def districts(s, width, height):
    """{(x, y): cost} of districts being built: `15, id, x, y, city, type, damage, walls, last hit, 1 | 0, cost, built`."""
    out = {}
    for m in re.finditer(rb"(?=\x0f\0{3}.{4}(.{4})(.{4}).{4}" + _any("DISTRICT") + rb".{12}.{4}(.{4})\0{4})", s, re.S):
        x, y, cost = (struct.unpack("<i", g)[0] for g in m.groups())
        if 0 <= x < width and 0 <= y < height and 0 < cost < 100000:
            out[(x, y)] = cost
    return out


# --- units -----------------------------------------------------------------

def flag_tables(s, kind):
    """(sorted offsets, names) of every `u32 n, n x (type, u8)` table of a kind; all of them share one row order."""
    first = re.compile(rb"[\x14-\xff]\0{3}" + _any(kind) + rb"[\0\1]" + _any(kind), re.S).search(s)
    if not first:
        return [], []
    at, n = first.start() + 4, s[first.start()]
    names = [_type(u32(s, at + 5 * k), kind) for k in range(n)]
    return [p + 4 for p in occurrences(s, s[at - 4 : at + 4])], names


def experience(s, at, end, promotions):
    """(experience, level, promotions) of the unit at `at`: two counters 24 and 20 bytes before its promotion flags."""
    offsets, names = promotions
    k = bisect(offsets, at)
    if k == len(offsets) or offsets[k] > min(end, at + 7000):
        return None
    p = offsets[k]
    xp, level = i32(s, p - 24), i32(s, p - 20)
    if not (0 <= xp < 100000 and 1 <= level < 30):
        return None
    return xp, level, [t for j, t in enumerate(names) if t and s[p + 5 * j + 4]]


_ROUTE = re.compile(_hash("UNITOPERATION_MAKE_TRADE_ROUTE") + rb"\x02\0{3}\xff{4}.{4}(.{4}).{16}(.{16})", re.S)
_SPREAD = re.compile(rb"\x64\0{3}(" + _any("RELIGION") + rb")([\0-\x14])\0{3}\0{4}", re.S)


def errand(s, at, end):
    """A trader's route (turn started, destination, origin) and a religious unit's (religion, spreads left)."""
    end = min(end, at + 7000)
    route, spread = _ROUTE.search(s, at, end), _SPREAD.search(s, at, end)
    return ((i32(route[1], 0), struct.unpack("<ii", route[2][:8]), struct.unpack("<ii", route[2][8:])) if route else None,
            (_type(u32(spread[1], 0), "RELIGION"), spread[2][0]) if spread else None)


# --- players ---------------------------------------------------------------

def great_person_points(s, start, end):
    """{class: (points, points per turn)}: the first three back-to-back class tables of a player's object."""
    for at in occurrences(s, struct.pack("<I", civ6hash("GREAT_PERSON_CLASS_GENERAL")), start, end):
        n, p = u32(s, at - 4), at - 4  # generals head the class table
        size = 4 + 8 * n
        if 8 <= n <= 12 and all(s[p + k * size : p + k * size + 8] == s[p : p + 8] for k in (1, 2)):
            rows = [[struct.unpack_from("<Ii", s, p + k * size + 4 + 8 * j) for j in range(n)] for k in (0, 1)]
            return {_type(h, "GREAT_PERSON_CLASS"): (v / 256, rate / 256) for (h, v), (_, rate) in zip(*rows)
                    if _type(h, "GREAT_PERSON_CLASS") and (v or rate)}
    return {}


def great_person_offers(s):
    """The people nobody has recruited yet: `individual, class, era, cost, player | -1, turn | -1`."""
    out = {}
    for kind in DB["kinds"]["GREAT_PERSON_CLASS"]:
        for at in occurrences(s, struct.pack("<I", civ6hash(kind)), 4, len(s) - 20):
            person = _type(u32(s, at - 4), "GREAT_PERSON_INDIVIDUAL")
            if person and _type(u32(s, at + 4), "ERA") and s[at + 12 : at + 20] == b"\xff" * 8:
                out[kind] = (person, i32(s, at + 8))
    return out


def treasury(s, spans):
    """Faith, pantheon and diplomatic favour per player, from the records before each player's technology tables:
    `20, faith, 0, belief | -1, u32, x, y` and `12, favour, earned, spent, ...` ahead of the city-state bonuses."""
    faith = re.compile(rb"\x14\0{3}(.{4})\0{4}(" + _any("BELIEF") + rb"|\xff{4}).{4}(.{8})", re.S)
    favour = re.compile(rb"\x0c\0{3}(.{4})(.{4})(.{4}).{12}\x06\0{3}" + _hash("MINOR_CIV_BONUS_SCIENTIFIC"), re.S)
    out, previous = {}, 0
    for pid, at in spans:
        found = None
        for m in faith.finditer(s, max(previous, at - 40000), at):
            if m[3] == struct.pack("<ii", -9999, -9999) or min(struct.unpack("<ii", m[3])) >= 0:
                found = m
        m = favour.search(s, previous, at)
        out[pid] = {"faith": i32(found[1], 0) / 256 if found else None, "pantheon": _type(u32(found[2], 0), "BELIEF") if found else None,
                    "favour": tuple(i32(g, 0) for g in m.groups()) if m else None}
        previous = at
    return out


def religions(s, turn):
    """Founded religions: `7, religion, founder, turn, x, y, custom name, u32 n, n x belief`."""
    out = {}
    for m in re.finditer(rb"\x07\0{3}(" + _any("RELIGION") + rb")(.{16})", s, re.S):
        founder, when, x, y = struct.unpack("<4i", m[2])
        length = u32(s, m.end())
        if not (0 <= founder < 62 and 0 < when <= turn and x >= 0 and y >= 0 and length < 200):
            continue
        p = m.end() + 4 + length
        beliefs = [_type(u32(s, p + 4 + 4 * k), "BELIEF") for k in range(min(u32(s, p), 8))]
        if beliefs and all(beliefs):
            out.setdefault(_type(u32(m[1], 0), "RELIGION"), {
                "founder": founder, "turn": when, "holy": (x, y), "beliefs": beliefs,
                "name": s[m.end() + 4 : p].rstrip(b"\0").decode("utf-8", "replace")})
    return out


def governors(s):
    """`type, name, city owner, city id, owner, ...`, in post when the tenth number is 1:
    [(owner, governor, (city owner, city id) or None, in post, promotions)]."""
    out, (offsets, names) = [], flag_tables(s, "GOVERNOR_PROMOTION")
    for m in re.finditer(b"(" + _any("GOVERNOR") + rb")([\x10-\x60])\0{3}LOC_GOVERNOR_", s, re.S):
        p = m.start() + 8 + m[2][0]
        where, cid, owner = struct.unpack_from("<3i", s, p)
        if 0 <= owner < 64:
            k = bisect(offsets, p)
            q = offsets[k] if k < len(offsets) and offsets[k] < p + 2048 else None
            out.append((owner, TYPES[u32(m[1], 0)][1], None if cid == -1 else (where & 0xFFFF, cid), i32(s, p + 36) == 1,
                        [t for j, t in enumerate(names) if t and s[q + 5 * j + 4]] if q else []))
    return out
