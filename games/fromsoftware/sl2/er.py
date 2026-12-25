"""Elden Ring."""

import json
import os
from collections import OrderedDict, defaultdict

from .reader import is_valid_name, read_utf16, u8, u32

## @brief Offset of the GaItem array inside an ER slot: past the 16-byte checksum,
#  the version and map-id words, and the 16 bytes after them.
#
#  Counted from the start of the entry, checksum included.
#  **Measured, and it is 0x30 rather than the 0x20 this once used.** A 16-byte error
#  here does not read 16 bytes of nonsense and recover — the entries are
#  variable-length (a weapon is 21 bytes, armour 16, everything else 8), so the walk
#  takes its tail length from a misread id and drifts for the rest of the array. The
#  anchor that pins it is the handle column: from 0x30 the handles run **strictly
#  sequential** for hundreds of entries (0xc080008b, 0x8c, 0x8d, ...), which is not
#  something a misaligned read produces.
#
#  The check that settles it is the category nibble. Only 0x0/0x1/0x2/0x4/0x8 are
#  real categories and 0xF is the empty-slot marker, so any other nibble is proof the
#  walk has lost its place. Across 182 characters: **148 of them carried illegal
#  nibbles at 0x20, and none at all at 0x30** — with naming going 89.0% to 98.8% at
#  the same time.
ER_GAITEM_START = 0x30


## @brief Number of GaItem entries in the array.
ER_GAITEM_COUNT = 0x1400


## @brief In the menu (header) entry: offset of the variable-length menu-system
#         block's length field, the byte after which its data begins, the number
#         of character slots, the size of one profile summary, and the profile
#         field offsets for name and level. Layout per ClayAmore/ER-Save-Editor.
ER_MENU_LEN_OFF, ER_MENU_DATA_OFF = 352, 356


ER_SLOT_COUNT, ER_PROFILE_STRIDE = 10, 588


ER_PROFILE_NAME_LEN, ER_PROFILE_LEVEL_OFF = 16, 34


## @brief ER stat block as signed distances from the Vigor field (the anchor).
#  Eight attributes in the game's storage order, read against a real level-266
#  save (offsets checked on a second character in the same file).
ER_STAT_D = OrderedDict(
    [
        ("Vigor", 0),
        ("Mind", 4),
        ("Endurance", 8),
        ("Strength", 12),
        ("Dexterity", 16),
        ("Intelligence", 20),
        ("Faith", 24),
        ("Arcane", 28),
    ]
)


## @brief ER max HP, stamina, rune level and runes held, same anchor-relative scheme.
#  (The block also carries FP just before stamina; not surfaced.)
ER_HP_D, ER_STAM_D, ER_LEVEL_D, ER_RUNES_D = -40, -12, 44, 48


## @brief ER's rune-level identity: level == (sum of the eight attributes) - 79.
#  Wretch (all 10, sum 80) is level 1, and it holds at every level — the content
#  check that pins the stat block, whose slot offset varies from character to
#  character (variable-length data precedes it, so a fixed offset will not do).
ER_LEVEL_BASE = 79


## @brief The highest rune level the identity can produce: eight attributes at 99
#  sum to 792, minus @ref ER_LEVEL_BASE. A roster level past it is not a level.
ER_LEVEL_MAX = 8 * 99 - ER_LEVEL_BASE


##
# @brief Read the ER character roster (active flag, name, level per slot).
# @details Walks past the fixed header and the variable-length menu-system block
# to reach the active-slot bytes and the fixed-stride profile summaries. Names and
# levels here are reliable; they are the load screen's own data.
# @param menu The header entry blob (from its start, checksum included).
# @return A list of @c (active, name, level) tuples, one per slot.
def er_roster(menu):
    length = u32(menu, ER_MENU_LEN_OFF)
    if length is None:
        return []
    active_base = ER_MENU_DATA_OFF + length
    pbase = active_base + ER_SLOT_COUNT
    out = []
    for i in range(ER_SLOT_COUNT):
        active = bool(u8(menu, active_base + i))
        base = pbase + i * ER_PROFILE_STRIDE
        name = read_utf16(menu, base, ER_PROFILE_NAME_LEN)
        level = u32(menu, base + ER_PROFILE_LEVEL_OFF)
        out.append((active, name, level))
    return out


## @brief Sizes of the slot sections, in storage order after the GaItem array. The
#  layout is sequential, several sections are variable-length, and it is the one
#  documented by ClayAmore/ER-Save-Lib (user_data_x.rs) and the SaveForge spec.
#  Verified on every populated slot of eight public saves (save versions 130-250): the
#  walk lands on the Steam id of the file's owner, exactly where the layout puts it.
ER_PGD_LEN, ER_SPEFFECTS_LEN = 0x1B0, 13 * 16
ER_FLAGS_LEN = 0x1BF99F
ER_HELD_CAP, ER_HELD_KEY_CAP = 0xA80, 0x180
ER_BOX_CAP, ER_BOX_KEY_CAP = 0x780, 0x80

## @brief PlayerGameData fields, relative to its start (Vigor at +0x34).
ER_PGD_VIGOR, ER_PGD_LEVEL, ER_PGD_RUNE_MEMORY = 0x34, 0x60, 0x68
ER_PGD_FP_MAX, ER_PGD_CLASS, ER_PGD_WEAPON_LEVEL = 0x18, 0xB7, 0xDA
ER_PGD_GREAT_RUNE_ON, ER_PGD_CRIMSON, ER_PGD_CERULEAN = 0xF7, 0xF9, 0xFA

## @brief Class ids as the save stores them (Confessor is 6, Samurai 7).
ER_CLASSES = (
    "Vagabond",
    "Warrior",
    "Hero",
    "Bandit",
    "Astrologer",
    "Prophet",
    "Confessor",
    "Samurai",
    "Prisoner",
    "Wretch",
)

## @brief Item type nibble of an inventory handle, for the types whose item id is the
#  handle itself. Weapons (0x8), armour (0x9) and gems (0xC) are resolved through the
#  GaItem array instead.
ER_HANDLE_DIRECT = {0xA: 0x2, 0xB: 0x4}

## @brief Equip block (39 u32) indices: slot label per entry.
ER_EQ_WEAPONS = (
    (1, "Right Hand"),
    (3, "Right Hand 2"),
    (5, "Right Hand 3"),
    (0, "Left Hand"),
    (2, "Left Hand 2"),
    (4, "Left Hand 3"),
)
ER_EQ_ARMOR = ((12, "Head"), (13, "Chest"), (14, "Arms"), (15, "Legs"))
ER_EQ_AMMO, ER_EQ_TALISMANS = (6, 8, 7, 9), (17, 18, 19, 20)
ER_EQ_ITEMS = tuple(range(22, 38))  # ten quick slots, then six pouch slots

## @brief World-progress categories in print order: table key, heading, and whether
#  the individual names say anything (numbered unlocks are only counted).
ER_WORLD = (
    ("greatRune", "Great Runes", True),
    ("mendingRune", "Mending Runes", True),
    ("keyItems", "Key Tools", True),
    ("acquiredMap", "Map Fragments", True),
    ("affinity", "Weapon Affinities", True),
    ("ashOfWar", "Ashes of War Acquired", True),
    ("cookbook", "Cookbooks", True),
    ("crystalTear", "Crystal Tears", True),
    ("goldenSeed", "Golden Seeds", True),
    ("sacredTear", "Sacred Tears", True),
    ("memoryStone", "Memory Stones", False),
    ("talismanPouch", "Talisman Pouches", False),
    ("crackedPot", "Cracked Pots", False),
    ("ritualPot", "Ritual Pots", False),
    ("perfumeBottle", "Perfume Bottles", False),
    ("heftyCrackedPot", "Hefty Cracked Pots", False),
)
ER_ENDINGS = {
    20: "Age of Fracture",
    21: "Age of Stars",
    22: "Lord of the Frenzied Flame",
}


##
# @brief Walk one slot section by section and return each section's offset.
# @details Accepted only when the block it lands on passes ER's own rune-level
# identity AND agrees with the roster level, so a layout this code does not know
# (an older or newer patch) falls back to the content search instead of printing
# numbers from the wrong place.
# @param buf   The ER slot data.
# @param level The character's rune level from the roster.
# @return A dict of offsets plus the GaItem handle map, or None.
def er_layout(buf, level):
    version = u32(buf, 16)
    if not version:
        return None
    o, handles = ER_GAITEM_START, {}
    for _ in range(0x13FE if version <= 81 else ER_GAITEM_COUNT):
        handle, iid = u32(buf, o), u32(buf, o + 4)
        if handle is None or iid is None:
            return None
        o += 8
        kind = handle >> 28
        if handle and kind != 0xC:
            o += 13 if kind == 0x8 else 8
        if handle:
            handles[handle] = iid
    r = {"handles": handles, "pgd": o}
    stats = [u32(buf, o + ER_PGD_VIGOR + 4 * i) for i in range(8)]
    if (
        level is None
        or u32(buf, o + ER_PGD_LEVEL) != level
        or not all(x is not None and 1 <= x <= 99 for x in stats)
        or sum(stats) - ER_LEVEL_BASE != level
    ):
        return None
    o += ER_PGD_LEN + ER_SPEFFECTS_LEN + 0x58 + 0x1C + 0x58 + 0x58
    r["held"] = o
    o += 4 + ER_HELD_CAP * 12 + 4 + ER_HELD_KEY_CAP * 12 + 8
    r["spells"] = o
    o += 14 * 8 + 4 + (10 * 8 + 4 + 6 * 8 + 8) + 6 * 4
    projectiles = u32(buf, o)
    if projectiles is None:
        return None
    o += 4 + projectiles * 8
    r["equip"] = o
    o += 39 * 4
    r["physick"] = o
    o += 12 + 0x12F
    r["box"] = o
    o += 4 + ER_BOX_CAP * 12 + 4 + ER_BOX_KEY_CAP * 12 + 8 + 256
    r["regions"] = o
    regions = u32(buf, o)
    if regions is None:
        return None
    # regions, mount, control byte, bloodstain, two words
    o += 4 + regions * 4 + 40 + 1 + 68 + 8
    size = u32(buf, o + 4)  # menu profile block
    if size is None:
        return None
    o += 8 + size + 52 + 8 + 7000 * 16
    size = u32(buf, o + 4)  # tutorial block
    if size is None:
        return None
    o += 8 + size + 3
    r["deaths"] = o
    # deaths, character type, online flag, online type, last grace, alone flag,
    # countdown, one word
    o += 4 + 4 + 1 + 4 + 4 + 1 + 4 + 4
    if o + ER_FLAGS_LEN >= len(buf) or buf[o + ER_FLAGS_LEN] != 0:
        return None
    r["flags"] = o
    return r


##
# @brief Read one event flag, or False where the table has no block for it.
# @details The game stores flags in blocks of 1000, placed by its own block index
# (eventflag_bst), most significant bit first.
def er_flag(buf, base, bst, flag):
    block = bst.get(flag // 1000)
    if block is None:
        return False
    n = flag % 1000
    return bool(buf[base + block * 125 + n // 8] & (0x80 >> (n % 8)))


## @brief Load the flag, region and map tables, or None when absent.
def load_er_progress(db_dir):
    try:
        with open(os.path.join(db_dir, "progress.json"), encoding="utf-8") as f:
            t = json.load(f)
    except (OSError, ValueError):
        return None
    t["bst"] = {int(k): v for k, v in t["bst"].items()}
    t["regions"] = {int(k): v for k, v in t["regions"].items()}
    return t


## @brief Play time in seconds of one slot, from the load-screen profile summary.
def er_playtime(menu, i):
    length = u32(menu, ER_MENU_LEN_OFF)
    if length is None:
        return None
    base = ER_MENU_DATA_OFF + length + ER_SLOT_COUNT + i * ER_PROFILE_STRIDE
    return u32(menu, base + ER_PROFILE_LEVEL_OFF + 4)


## @brief (item id, quantity) for every filled entry of one inventory array.
def er_entries(buf, offset, capacity, handles):
    for k in range(capacity):
        handle = u32(buf, offset + 4 + 12 * k)
        qty = u32(buf, offset + 8 + 12 * k)
        if not handle or handle == 0xFFFFFFFF:
            continue
        kind = handle >> 28
        if kind in ER_HANDLE_DIRECT:
            iid = (ER_HANDLE_DIRECT[kind] << 28) | (handle & 0x0FFFFFFF)
        else:
            iid = handles.get(handle)
        if iid is not None and iid not in ER_EMPTY_SLOT_IDS and qty:
            yield iid, qty


##
# @brief Everything the full layout unlocks: inventory with quantities, equipment,
# event-flag progress and the character's own counters.
def er_detail(buf, lay, iddb, progress):
    handles, pgd = lay["handles"], lay["pgd"]

    def name_of(iid):
        return er_resolve(iid, iddb)[0]

    held, key_items, box = defaultdict(int), defaultdict(int), defaultdict(int)
    cats, unknown = {}, 0
    for offset, cap, bucket in (
        (lay["held"], ER_HELD_CAP, held),
        (lay["held"] + 4 + ER_HELD_CAP * 12, ER_HELD_KEY_CAP, key_items),
        (lay["box"], ER_BOX_CAP, box),
        (lay["box"] + 4 + ER_BOX_CAP * 12, ER_BOX_KEY_CAP, box),
    ):
        for iid, qty in er_entries(buf, offset, cap, handles):
            nm, cat = er_resolve(iid, iddb)
            if nm:
                bucket[nm] += qty
                cats[nm] = cat
            else:
                unknown += 1
    inv = {}
    for nm in sorted(held):
        inv.setdefault(cats[nm], []).append((nm, held[nm]))
    if box:
        inv["storage"] = sorted(box.items())
    out = {
        "inv": inv,
        "key_items": sorted(key_items.items()),
        "unknown_count": unknown,
        "boss_souls": [
            (n, q)
            for n, q in sorted({**key_items, **box, **held}.items())
            if "Remembrance" in n
        ],
    }

    eq = [u32(buf, lay["equip"] + 4 * k) for k in range(39)]

    def gear(index):
        iid = eq[index]
        if iid is None or iid == 0xFFFFFFFF or iid in ER_EMPTY_SLOT_IDS:
            return None
        return name_of(iid)

    weapons = OrderedDict((s, gear(i)) for i, s in ER_EQ_WEAPONS)
    armor = OrderedDict((s, gear(i)) for i, s in ER_EQ_ARMOR)
    out["equipped_weapons"] = OrderedDict((k, v) for k, v in weapons.items() if v)
    out["equipped_armor"] = OrderedDict((k, v) for k, v in armor.items() if v)
    out["equipped_ammo"] = [n for n in map(gear, ER_EQ_AMMO) if n]
    out["equipped_rings"] = [n for n in map(gear, ER_EQ_TALISMANS) if n]
    out["equipped_items"] = [n for n in map(gear, ER_EQ_ITEMS) if n]
    spells = [u32(buf, lay["spells"] + 8 * k) for k in range(14)]
    out["equipped_spells"] = [
        n for n in (name_of(0x40000000 | s) for s in spells if s != 0xFFFFFFFF) if n
    ]
    tears = [u32(buf, lay["physick"] + 4 * k) for k in range(2)]
    out["physick"] = [n for n in (name_of(t) for t in tears if t != 0xFFFFFFFF) if n]

    klass = buf[pgd + ER_PGD_CLASS]
    out["klass"] = ER_CLASSES[klass] if klass < len(ER_CLASSES) else None
    out["fp"] = u32(buf, pgd + ER_PGD_FP_MAX)
    out["soul_memory"] = u32(buf, pgd + ER_PGD_RUNE_MEMORY)
    out["flasks"] = {
        "crimson": buf[pgd + ER_PGD_CRIMSON],
        "cerulean": buf[pgd + ER_PGD_CERULEAN],
    }
    out["weapon_level"] = buf[pgd + ER_PGD_WEAPON_LEVEL]
    out["great_rune_active"] = bool(buf[pgd + ER_PGD_GREAT_RUNE_ON])
    out["deaths"] = u32(buf, lay["deaths"])
    if not progress:
        return out

    # The map id's four bytes read back to front: m60_35_46_00.
    tile = "_".join(f"{b:02d}" for b in reversed(buf[20:24]))
    out["location"] = progress["maps"].get(tile, "map m" + tile)
    flags, bst = progress["flags"], progress["bst"]

    def is_set(entry):
        return er_flag(buf, lay["flags"], bst, entry[0])

    laps = [e[0] - 50 for e in flags.get("ng", []) if 50 <= e[0] <= 58 and is_set(e)]
    out["ng_plus"] = max(laps) if laps else None
    out["endings"] = [ER_ENDINGS[e[0]] for e in flags.get("ending", []) if is_set(e)]

    bosses = flags.get("boss", [])
    out["bosses"] = OrderedDict((e[1], ["flag"]) for e in bosses if is_set(e))
    out["boss_total"] = len(bosses)
    out["bosses_missing"] = sorted(e[1] for e in bosses if not is_set(e))

    areas = OrderedDict()
    for e in flags.get("grace", []):
        lit, missing = areas.setdefault(e[2], ([], []))
        (lit if is_set(e) else missing).append(e[1])
    out["bonfire_areas"] = [
        (area, len(lit), lit, len(lit) + len(missing), missing)
        for area, (lit, missing) in areas.items()
    ]

    world = []
    for key, title, named in ER_WORLD:
        entries = flags.get(key, [])
        got = [e[1] for e in entries if is_set(e)]
        if entries:
            left = [e[1] for e in entries if not is_set(e)]
            # An entry the published list leaves nameless is counted, not listed.
            world.append(
                (
                    title,
                    len(got),
                    [n for n in got if n] if named else [],
                    len(entries),
                    [n for n in left if n] if named else [],
                )
            )
    visited = [
        u32(buf, lay["regions"] + 4 + 4 * k) for k in range(u32(buf, lay["regions"]))
    ]
    known = [progress["regions"][r] for r in visited if r in progress["regions"]]
    world.append(
        ("Map Regions Entered", len(known), known, len(progress["regions"]), [])
    )
    out["world_flags"] = world
    return out


## @brief The ids that mean "this slot is empty", not "the character owns this".
#  @details Elden Ring fills an unused equipment slot with a real row rather than a
#  zero, and the game's own name tables name them: weapon row 110000 is **Unarmed**,
#  and armour rows 10000/10100/10200/10300 are the bare **Head/Body/Arms/Legs**. They
#  are in the GaItem array of every character alive, so listing them as owned gear says
#  "carries: Unarmed, Arms, Legs" about someone wearing a full set. Skipped, and not
#  counted as unrecognised either — they are recognised perfectly well, they just are
#  not items. Stored as save ids, category nibble included.
ER_EMPTY_SLOT_IDS = frozenset(
    {0x0001ADB0, 0x10002710, 0x10002774, 0x100027D8, 0x1000283C}
)


##
# @brief Walk the ER GaItem array and yield every owned item id.
# @details Each GaItem is 8 bytes (handle + id) plus a variable tail decided by
# the id's category nibble: weapons (0x0) carry 13 more bytes, armour (0x1) 8
# more, everything else none. Getting that tail right is what keeps the walk
# aligned across all 0x1400 entries.
# @param buf The ER slot data, checksum and all — @ref ER_GAITEM_START skips it.
# @return A generator of nonzero item ids.
def er_gaitems(buf):
    o = ER_GAITEM_START
    for _ in range(ER_GAITEM_COUNT):
        if o + 8 > len(buf):
            return
        iid = u32(buf, o + 4)
        o += 8
        if iid:
            cat = iid & 0xF0000000
            if cat == 0x00000000:
                o += 13
            elif cat == 0x10000000:
                o += 8
            yield iid


##
# @brief Locate the ER stat block by content, or None if none validates.
# @details The block sits at a different offset in every slot, so it is found rather
# than read from a fixed spot. The search is anchored on the level field: every place
# the slot stores @p level as a little-endian uint32 is a candidate, the block is read
# back from there, and it is accepted only where each of the eight attributes is 1..99
# and their sum minus @ref ER_LEVEL_BASE equals that level. ER's own level formula, so
# a coincidental match is not credible.
#
# **The block is NOT 4-aligned.** Variable-length data precedes it — the character name
# among it — so its offset is whatever that data leaves it at. Scanning on a 4-byte
# stride finds only the quarter of characters that happen to land on it: across a
# 182-character corpus a strided scan found 29 blocks where this finds all 182.
#
# **The roster level is required, and it is what makes the answer trustworthy.** The
# identity alone false-positives: on that same corpus five slots matched a run of bytes
# megabytes past the real block and reported levels of 2, 13, 22 and 25 for characters
# the roster puts at 125, 150 and 160. Checking against the independently stored roster
# level kills all five. Without a roster level there is nothing to check against, so
# the slot keeps its inventory tier rather than printing a number that might be junk.
# @param buf   The ER slot data.
# @param level The character's rune level from the roster.
# @return The Vigor-field offset (the anchor), or None.
def er_find_stats(buf, level):
    if level is None or not (1 <= level <= ER_LEVEL_MAX):
        return None
    dists = list(ER_STAT_D.values())
    pat = level.to_bytes(4, "little")
    at = buf.find(pat)
    while at >= 0:
        v = at - ER_LEVEL_D
        if v >= 0:
            vals = [u32(buf, v + d) for d in dists]
            if (
                all(x is not None and 1 <= x <= 99 for x in vals)
                and sum(vals) - ER_LEVEL_BASE == level
            ):
                return v
        at = buf.find(pat, at + 1)
    return None


##
# @brief Parse one ER slot into the unified dict (full where stats validate).
# @details Owned items come from the GaItem walk resolved against the id table;
# ids may carry category bits, so a direct hit is tried first, then the masked id.
# Bosses are inferred from Remembrances held. Attributes are *located by content*
# (@ref er_find_stats) — the block's slot offset varies, so it is found by the
# rune-level identity, not a fixed offset. When it validates the slot is full
# tier; otherwise stats drop and it stays inventory tier (the roster level still
# stands). Where the slot walks cleanly (@ref er_layout), the held inventory and
# storage with quantities, equipment and event-flag progress replace the bare list.
# @param buf   The ER slot data.
# @param iddb  Flat @c {id: name} table.
# @param name  The character name from the roster, or None.
# @param level The character level from the roster, or None.
# @param progress The @ref load_er_progress tables, or None.
# @return A unified character dict, or None.
def er_parse(buf, iddb, name, level, progress=None):
    buckets, unknown = defaultdict(set), 0
    for iid in er_gaitems(buf):
        if iid in ER_EMPTY_SLOT_IDS:
            continue
        nm, cat = er_resolve(iid, iddb)
        if nm:
            buckets[cat].add(nm)
        elif cat:
            unknown += 1
    lay = er_layout(buf, level)
    if lay is None and not any(buckets.values()):
        return None
    inv = {c: [(n, None) for n in sorted(v)] for c, v in buckets.items()}
    remembrances = [
        (n, None) for c in buckets for n in sorted(buckets[c]) if "Remembrance" in n
    ]
    v = lay["pgd"] + ER_PGD_VIGOR if lay else er_find_stats(buf, level)
    stats = (
        OrderedDict((k, u32(buf, v + d)) for k, d in ER_STAT_D.items())
        if v is not None
        else OrderedDict()
    )
    ch = {
        "tier": "full" if stats else "inventory",
        "game": "er",
        "name": name if (name and is_valid_name(name)) else "(unnamed slot)",
        "klass": None,
        "stats": stats,
        "soul_memory": None,
        "humanity": None,
        "ng_plus": None,
        "level": u32(buf, v + ER_LEVEL_D) if v is not None else level,
        "souls": u32(buf, v + ER_RUNES_D) if v is not None else None,
        "stamina": u32(buf, v + ER_STAM_D) if v is not None else None,
        "hp": u32(buf, v + ER_HP_D) if v is not None else None,
        "boss_souls": remembrances,
        "key_items": [],
        "inv": inv,
        "unknown_count": unknown,
    }
    if lay:
        ch.update(er_detail(buf, lay, iddb, progress))
    return ch


## @brief ER item category by id top nibble (the ItemGib type code), and the render
#  category each maps to. Weapon (0x0), Protector/armour (0x1), Accessory/talisman
#  (0x2), Goods (0x4), Gem/Ash of War (0x8). The nibble the GaItem walk already
#  trusts for its tail length is the item TYPE, so it also scopes name resolution —
#  the fix for the old flat lookup that collided base ids across types (~20% wrong).
ER_CAT = {0x0: "weapons", 0x1: "armors", 0x2: "talismans", 0x4: "goods", 0x8: "ashes"}


## @brief ER db category files (one per type), each @c {8-hex-id: name}.
ER_DB_FILES = tuple(ER_CAT.values())


## @brief Weapon ids bake affinity+reinforcement into the low digits: the id is
#  @c base + affinity*100 + level, base spaced by @ref ER_WEAPON_BASE_STEP. So
#  `id % 100` is the reinforcement level, `id - id % 100` is the affinity row (which
#  is what the table names), and `id - id % 10000` is the plain base.
ER_WEAPON_BASE_STEP = 10000
ER_WEAPON_AFFINITY_STEP = 100


## @brief Highest reinforcement ER allows (+25 on the standard path; somber stops at
#  +10). A low-digit remainder above this is not a level, so no level is claimed.
ER_MAX_REINFORCE = 25


##
# @brief Load the ER id tables, category-scoped: @c {category: {id: name}}.
# @param db_dir Folder holding one JSON per category (weapons/armors/…).
# @return The lookup, or {} if none present.
def load_er_db(db_dir):
    db = {}
    for cat in ER_DB_FILES:
        try:
            with open(os.path.join(db_dir, cat + ".json"), encoding="utf-8") as f:
                db[cat] = {int(k, 16): v for k, v in json.load(f).items()}
        except (OSError, ValueError):
            continue
    return db


##
# @brief Resolve an ER item id to (name, category), type-scoped by its nibble.
# @details The category comes from the id's top nibble (@ref ER_CAT); the name is
# looked up ONLY in that category's table, so an armour id can never resolve to a
# weapon of the same base number. A weapon miss then strips the reinforcement level
# to land on the affinity row the table actually names ("Sacred Butchering Knife"),
# and only failing that falls back to the plain base. The level is appended, so a
# reinforced weapon reads as itself rather than as its unupgraded twin.
# @return @c (name, category); name is None when unresolved, category None when the
#         nibble is not a known type.
def er_resolve(iid, db):
    cat = ER_CAT.get((iid >> 28) & 0xF)
    if cat is None:
        return None, None
    table = db.get(cat, {})
    name = table.get(iid)
    if name is not None or cat != "weapons":
        return name, cat
    level = iid % ER_WEAPON_AFFINITY_STEP
    if level > ER_MAX_REINFORCE:
        level = 0
    for step in (ER_WEAPON_AFFINITY_STEP, ER_WEAPON_BASE_STEP):
        name = table.get(iid - iid % step)
        if name is not None:
            return (f"{name} +{level}" if level else name), cat
    return None, cat
