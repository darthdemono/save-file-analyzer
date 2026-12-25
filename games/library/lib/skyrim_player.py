"""The player's placed record (change form 00000014) of a Skyrim save: inventory, values, spells, perks, skill experience.

Documentation used: UESP "Skyrim Mod:Save File Format" (ACHR change form, extra data, global data) and the format notes of
richardthe3rd/skyrim-save-explorer (MIT). The skill experience block and the created-object use were measured on real saves.
"""
import math

from lib.common import Cur, SaveError

PLAYER = 0x14
VALUES = {6 + i: s for i, s in enumerate((
    "One-Handed", "Two-Handed", "Archery", "Block", "Smithing", "Heavy Armor", "Light Armor", "Pickpocket", "Lockpicking",
    "Sneak", "Alchemy", "Speech", "Alteration", "Conjuration", "Destruction", "Illusion", "Restoration", "Enchanting"))}
VALUES |= {24: "Health", 25: "Magicka", 26: "Stamina", 32: "Carry Weight"}
# experience needed for the next level = mult * level ** 1.95 + offset (skill records of the base game)
CURVE = [(2, 0)] * 4 + [(.25, 300)] + [(2, 0)] * 2 + [(.25, 250), (.25, 300), (.5, 120), (1.6, 65)] + [(2, 0)] * 6 + [(1, 170)]

# Extra data by type. R form reference, s string, (..) counted list, the rest are struct letters.
EXTRA = {22: "", 23: "", 24: "Rffff", 25: "RRIBBB", 27: "(RB)", 28: "R", 29: "", 30: "I", 31: "B", 33: "R", 34: "R", 35: "R",
         36: "H", 37: "f", 39: "I", 40: "f", 42: "BBRII", 43: "ffffffBR", 44: "B", 46: "IB", 47: "f", 49: "IRIIRfRR", 50: "R(RB(B))",
         52: "(II)", 56: "R", 61: "", 62: "RI", 68: "(f)", 69: "R", 72: "R", 73: "B", 77: "B", 79: "BB", 83: "I", 84: "B", 85: "f",
         88: "RI", 89: "I", 91: "(Rb)Rb", 92: "HIIBR(BBBB(R))", 93: "I", 101: "R", 104: "R", 106: "RI", 111: "(RII)", 112: "R",
         120: "(RIB)", 133: "R", 135: "fffRI(fffRfffRB)", 136: "(RI)", 140: "(R)", 142: "R", 146: "R", 149: "RI", 150: "B",
         155: "RH", 156: "B", 157: "R", 159: "IH", 160: "I", 161: "f" * 18 + "IIII", 164: "R", 169: "IRRB", 176: "ff"}
WORN, WORN_LEFT, COUNT, HEALTH, CHARGE, POISON, HOTKEY, ARROWS, NAME, ENCHANTMENT, SOUL = 22, 23, 36, 37, 40, 62, 73, 152, 153, 155, 156
# What the Player base record already holds in the unmodified game. The save stores differences from it: the first save of a
# new game holds exactly these amounts as negative numbers, and gold plus 140 equals "Most Gold Carried" at every new peak.
BASE_ITEMS = {0xA: 10, 0xF: 140, 0x12EB6: 1, 0x12EB7: 1, 0x13790: 1, 0x1397D: 23, 0x1397E: 1, 0x1D4EC: 2, 0x39B4A: 2, 0x3B562: 1,
              0x3EADD: 5, 0x3EAE0: 5, 0x3EAE5: 5, 0x3EB2A: 1, 0x3EB33: 1, 0xF86FE: 1}
HAS_EXTRA = 0x02000000 | 0x04000000 | 0x20000000 | 0x40000000 | 0x80000000 | 0x40 | 0x800 | 0x1000 | 0x20000 | 0x40000


def vsval(c):
    first = c.u8()
    value = first
    for k in range(1, {0: 1, 1: 2}.get(first & 3, 4)):
        value |= c.u8() << (8 * k)
    return value >> 2


def fields(c, spec, ref):
    out, i = [], 0
    while i < len(spec):
        if spec[i] == "(":
            depth, j = 1, i + 1
            while depth:
                depth += {"(": 1, ")": -1}.get(spec[j], 0)
                j += 1
            out.append([fields(c, spec[i + 1 : j - 1], ref) for _ in range(vsval(c))])
            i = j
            continue
        out.append(ref(c) if spec[i] == "R" else c.u(spec[i]))
        i += 1
    return out


def extra_list(c, ref):
    out = {}
    for _ in range(vsval(c)):
        kind = c.u8()
        if kind == NAME:
            a, b, how = ref(c), ref(c), c.i32()
            out[kind] = [c.wstr() if how == -2 and not a and not b else None]
        elif kind == ARROWS:
            for _ in range(vsval(c)):
                if ref(c) and c.u16() != 0xFFFF:
                    c.raw(36)
            c.raw(4)
            out[kind] = []
        elif kind in EXTRA:
            out[kind] = fields(c, EXTRA[kind], ref)
        else:
            raise SaveError(f"extra data type {kind} has no known layout")
    return out


def inventory(c, flags, ref):
    """Reads from the start of the record up to the end of the inventory: [(form id, count, [extra data, ..])]."""
    if flags & 0x02000008:
        c.raw(34)
    elif flags & 0x6:
        c.raw(27)
    if flags & 0x4:
        c.raw(vsval(c))
    c.raw(8)
    if flags & 0x1:
        c.raw(6)
    if flags & 0x80:
        ref(c)
    if flags & 0x10:
        c.f32()
    if flags & HAS_EXTRA:
        extra_list(c, ref)
    return _items(c, ref) if flags & 0x08000020 else []


def _items(c, ref):
    return [(ref(c), c.i32(), [extra_list(c, ref) for _ in range(vsval(c))]) for _ in range(vsval(c))]


def _state(c, flags):
    """What follows the inventory: animation block, then two lists of actor values; the first holds the current ones."""
    if flags & 0x10000000:
        c.raw(vsval(c))
    c.raw(8)
    if c.u8() != 1:
        raise SaveError("process data of another kind")
    c.raw(48)
    now = _values(c)
    _values(c)
    return now


def _items_and_state(c, flags, ref):
    items = _items(c, ref)
    now = _state(c, flags)
    if not items or 24 not in now:
        raise SaveError("no items or no health value")
    return items, now


def carried(changes):
    """Stored differences -> amounts carried: {form id: (count, [extra data, ..])}, nothing with an amount of zero."""
    out = {i: (n, []) for i, n in BASE_ITEMS.items()}
    for fid, count, extra in changes:
        out[fid] = (out.get(fid, (0,))[0] + count, extra)
    return {i: v for i, v in out.items() if v[0]}


def created(data, ref):
    """Global data 4: enchantments and potions made in play, {form id: [(effect, magnitude, seconds, area), ..]}."""
    c, out = Cur(data), {}
    for _ in range(4):  # weapon enchantments, armour enchantments, potions, poisons
        for _ in range(vsval(c)):
            fid, _uses = ref(c), c.u32()
            effects = []
            for _ in range(vsval(c)):
                effects.append((ref(c), c.f32(), c.u32(), c.u32()))
                c.f32()
            out[fid] = effects
    if not c.done():
        raise SaveError("created objects: bytes left over")
    return out


def global_variables(data, ref):
    c = Cur(data)
    return {ref(c): c.f32() for _ in range(vsval(c))}


def _values(c):
    out = {}
    for _ in range(c.u32()):
        av, value, _ = c.u32(), c.f32(), c.u8()
        if av > 255 or not math.isfinite(value):
            raise SaveError("not an actor value list")
        out[av] = value
    return out


def _base(c, ref):
    count, out, last = vsval(c), {}, -1
    if not 20 <= count <= 200:
        raise SaveError("count")
    for _ in range(count):
        av, value = c.u32(), c.f32()
        if not last < av < 256 or not math.isfinite(value) or (last < 0 and av > 5):
            raise SaveError("order")
        out[av] = value
        last = av
    for _ in range(vsval(c)):
        if not -128 <= c.i32() < 128:
            raise SaveError("modifier")
        c.raw(12)
    count = c.u32()
    if not 0 < count <= 2000:
        raise SaveError("spells")
    return out, [ref(c) for _ in range(count)]


def _perks(c, ref):
    count = vsval(c)
    if not 1 <= count <= 400:
        raise SaveError("count")
    out = []
    for _ in range(count):
        out.append((ref(c), c.u8()))
        if not out[-1][0] or not 1 <= out[-1][1] <= 5:
            raise SaveError("perk")
    more = vsval(c)
    if not 1 <= more <= count or not {ref(c) for _ in range(more)} <= {p for p, _ in out}:
        raise SaveError("second list")
    return out


def _skills(c, xp, xp_next):
    if (c.f32(), c.f32()) != (xp, xp_next):
        raise SaveError("character experience")
    if c.u32() != len(CURVE):
        raise SaveError("skill count")
    out = []
    for _ in CURVE:
        c.f32()  # the level reached by use alone; books and trainers raise the base value but not this
        have, need = c.f32(), c.f32()
        c.u32()
        if not 0 <= have < 1e7 or not 0 <= need < 1e7:
            raise SaveError("skill experience")
        out.append((have, need))
    return out


def locate(data, start, reader, *args):
    """The one place where reader accepts the bytes, or None when there is none or more than one."""
    hits = []
    for at in range(start, len(data)):
        c = Cur(data, at)
        try:
            hits.append((reader(c, *args), c.p))
        except SaveError:
            continue
        if len(hits) > 1:
            return None
    return hits[0] if hits else None


def player(data, flags, ref, xp, xp_next):
    """Every part that could be read; a part that could not is missing and named in "unread"."""
    out, unread, at = {}, [], 0
    c = Cur(data)
    try:
        out["items"] = inventory(c, flags, ref)
        at = c.p
        out["now"] = _state(c, flags)
        at = c.p
    except SaveError as e:
        # an entry of unknown length before the inventory: find the inventory by what has to follow it
        if "items" not in out and flags & 0x08000020 and (hit := locate(data, 0, _items_and_state, flags, ref)):
            (out["items"], out["now"]), at = hit
        else:
            unread.append(("inventory" if "items" not in out else "current values") + f" ({e})")
    if hit := locate(data, at, _base, ref):
        (out["base"], out["spells"]), at = hit
    else:
        unread.append("base values and spells")
    if hit := locate(data, at, _perks, ref):
        out["perks"] = hit[0]
    else:
        unread.append("perks (none taken yet, or not found)")
    if hit := locate(data, 0, _skills, xp, xp_next):
        out["skills"] = hit[0]
    else:
        unread.append("skill experience")
    out["unread"] = unread
    return out
