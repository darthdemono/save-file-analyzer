"""Terraria characters (.plr, .tplr) and worlds (.wld, .twld), release 230 and later.
Names come from db/terraria.json, built from the official wiki (CC BY-NC-SA 4.0) by tools/terraria_names.py."""
import datetime, json, os, re, zipfile
from collections import Counter
from pathlib import Path

from lib import nbt
from lib.common import Cur, SaveError, blob, bullets, duration, find as find_files, split, table

NAME = "Terraria"
ROOTS = ("~/Documents/My Games/Terraria", "/mnt/*/Documents/My Games/Terraria", "/mnt/*/Backup/Documents/My Games/Terraria",
         "~/.local/share/Terraria", "~/.local/share/Steam/userdata/*/105600/remote",
         "~/.local/share/Steam/userdata/*/1281930/remote")
_DB = None
DIFFICULTY = ("Softcore", "Mediumcore", "Hardcore", "Journey")
MODE = ("Classic", "Expert", "Master", "Journey")


def db():
    global _DB
    if _DB is None:
        _DB = json.loads((Path(__file__).resolve().parent.parent / "db" / "terraria.json").read_text())
    return _DB


def item(i):
    return db()["items"].get(str(i), f"item {i}")


def block(kind, i):
    """A tile or wall by its internal name; tModLoader ids past the vanilla list stay numbers."""
    name = db().get(kind, {}).get(str(i))
    return re.sub(r"(?<=[a-z])(?=[A-Z0-9])|(?<=[A-Z])(?=[A-Z][a-z])", " ", name) if name else f"{kind.removesuffix('es' if kind == 'prefixes' else 's')} {i}"


def prefix(i):
    return db().get("prefixes", {}).get(str(i), i) if i else ""


def npc(key):
    d = db()
    return d["npcs"].get(str(key)) or d["npcInternal"].get(str(key)) or str(key)


def find(roots):
    paths = find_files(roots, (".plr", ".wld", ".plr.bak", ".wld.bak", ".wld.bak2"))
    for z in find_files(roots, (".zip",)):
        if os.path.basename(os.path.dirname(z)) != "Backups":
            continue
        with zipfile.ZipFile(z) as archive:
            paths += [f"{z}!{m}" for m in archive.namelist() if m.endswith((".plr", ".wld"))]
    from lib.common import mtime
    return sorted(paths, key=mtime)


def latest(files):
    """The newest live file of every character and world (backups and copies left out)."""
    newest = {}
    for path in files:
        if path.endswith((".plr", ".wld")) and ".zip!" not in path and "Copy" not in path:
            newest[path] = path
    return list(newest)


class T(Cur):
    def boolean(self): return self.u8() != 0

    def string(self):
        size = shift = 0
        while True:
            byte = self.u8()
            size |= (byte & 0x7F) << shift
            shift += 7
            if byte < 0x80:
                return self.raw(size).decode("utf-8", "replace")


def ticks(t):
    t &= (1 << 62) - 1
    if not t:
        return None
    return (datetime.datetime(1, 1, 1) + datetime.timedelta(microseconds=t // 10)).strftime("%d-%m-%Y %H:%M")


def read(path):
    data = blob(path)
    name = split(path)[1] or os.path.basename(path)
    modded = None
    side = path.replace(".plr", ".tplr").replace(".wld", ".twld")
    try:
        if ".zip!" not in path and side != path and os.path.exists(side):
            modded = nbt.load(blob(side))
    except (SaveError, OSError):
        modded = None
    out = _player(data) if ".plr" in name else _world(data)
    out["file"] = os.path.basename(split(path)[0]) + ("!" + split(path)[1] if split(path)[1] else "")
    out["modded"] = _mods(modded) if modded else None
    out["tmodloader"] = "tModLoader" in path
    return out


def _mods(tag):
    """What the tModLoader side file adds: every mod item and every mod named anywhere in it."""
    items, mods = Counter(), Counter()

    def walk(v, where):
        if isinstance(v, dict):
            if v.get("mod"):
                mods[v["mod"]] += 1
                if "name" in v and v["mod"] != "Terraria":
                    items[(where, f"{v['mod']}: {v['name']}")] += v.get("stack", 1) or 1
            for k, x in v.items():
                walk(x, k if isinstance(x, (dict, list)) and not where else where or k)
        elif isinstance(v, list):
            for x in v:
                walk(x, where)

    walk(tag, "")
    return {"sections": sorted(tag), "mods": dict(mods),
            "items": sorted((w, name, c) for (w, name), c in items.items())}


def _player(raw):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    key = "h3y_gUyZ".encode("utf-16le")
    d = Cipher(algorithms.AES(key), modes.CBC(key)).decryptor()
    c = T(d.update(raw[: len(raw) // 16 * 16]) + d.finalize())
    release = c.i32()
    if c.raw(7) != b"relogic" or c.u8() != 3:
        raise SaveError("not a Terraria character")
    if release < 269:
        raise SaveError(f"character release {release} is older than this reader handles")
    revision = c.u32()
    c.u64()
    p = {"kind": "character", "release": release, "revision": revision, "name": c.string(),
         "difficulty": DIFFICULTY[c.u8()], "playSeconds": c.u64() / 1e7, "hair": c.i32()}
    c.raw(1 + 2 + 1)  # hair dye, hidden accessories, hidden misc
    p["skin"] = c.u8()
    p["life"], p["lifeMax"], p["mana"], p["manaMax"] = c.i32(), c.i32(), c.i32(), c.i32()
    flags = ["Extra accessory slot (Demon Heart)", "Torch God's Favor unlocked", "Using biome torches", "Artisan Loaf eaten",
             "Vital Crystal used", "Aegis Fruit used", "Arcane Crystal used", "Galaxy Pearl used", "Gummy Worm used",
             "Ambrosia used", "Old One's Army beaten"]
    p["upgrades"] = [label for label in flags if c.boolean()]
    p["taxMoney"], p["deathsPve"], p["deathsPvp"] = c.i32(), c.i32(), c.i32()
    c.raw(7 * 3)

    def slots(count, where, stack=True, fav=False, limit=None):
        out = []
        for i in range(count):
            iid = c.i32()
            amount = c.i32() if stack else 1
            prefix = c.u8()
            if fav:
                c.u8()
            if iid and amount:
                out.append({"where": where, "slot": i, "id": iid, "name": item(iid), "count": amount, "prefix": prefix})
        return out

    items = []
    armour = []
    for i in range(20):
        iid, prefix = c.i32(), c.u8()
        if iid:
            armour.append({"where": "Armour and accessories" if i < 10 else "Vanity", "slot": i, "id": iid, "name": item(iid), "count": 1, "prefix": prefix})
    items += armour
    for i in range(10):
        iid, prefix = c.i32(), c.u8()
        if iid:
            items.append({"where": "Dyes", "slot": i, "id": iid, "name": item(iid), "count": 1, "prefix": prefix})
    items += slots(58, "Inventory", fav=True)
    for i in range(5):
        for where in ("Misc equipment", "Misc dyes"):
            iid, prefix = c.i32(), c.u8()
            if iid:
                items.append({"where": where, "slot": i, "id": iid, "name": item(iid), "count": 1, "prefix": prefix})
    for label in ("Piggy Bank", "Safe", "Defender's Forge"):
        items += slots(40, label)
    items += slots(40, "Void Vault", fav=release >= 255)
    p["items"] = items
    c.u8()
    buffs = [(c.i32(), c.i32()) for _ in range(44)]
    p["buffs"] = [(b, t // 60) for b, t in buffs if b]
    spawns = []
    for _ in range(200):
        x = c.i32()
        if x == -1:
            break
        y, world_id = c.i32(), c.i32()
        spawns.append({"x": x, "y": y, "worldId": world_id, "world": c.string()})
    p["spawns"] = spawns
    c.u8()
    c.raw(13)
    p["anglerQuests"] = c.i32()
    c.raw(4 * 4 + 4 * 12)
    p["tavernkeepLog"] = c.i32()
    p["dead"] = c.boolean()
    if p["dead"]:
        c.i32()
    p["lastSaved"] = ticks(c.u64())
    p["golferScore"] = c.i32()
    research = []
    for _ in range(c.i32()):
        key_name, count = c.string(), c.i32()
        research.append((db()["internal"].get(key_name, key_name), count))
    p["research"] = research
    end = len(c.d) - c.d[-1]  # PKCS7 padding
    loadouts = end - 3 * (30 * 9 + 10)  # the three loadouts close the record
    p["bytesUnread"] = end - c.p
    if release >= 269 and loadouts >= c.p:
        start, c.p = c.p, loadouts
        for n in (1, 2, 3):
            for index in range(30):
                iid, amount, prefix = c.i32(), c.i32(), c.u8()
                if iid and amount:
                    where = "armour" if index < 10 else "vanity" if index < 20 else "dyes"
                    p["items"].append({"where": f"Loadout {n} {where}", "slot": index % 10, "id": iid, "name": item(iid), "count": amount, "prefix": prefix})
            c.raw(10)
        p["bytesUnread"] = loadouts - start
    p["bytes"] = end
    return p


def _world(data):
    c = T(data)
    release = c.i32()
    if c.raw(7) != b"relogic" or c.u8() != 2:
        raise SaveError("not a Terraria world")
    if release < 269:
        raise SaveError(f"world release {release} is older than this reader handles")
    revision = c.u32()
    c.u64()
    ptr = [c.i32() for _ in range(c.u16())]
    bits = c.u16()
    flags = c.raw((bits + 7) // 8)
    framed = [bool(flags[i // 8] >> (i % 8) & 1) for i in range(bits)]
    w = {"kind": "world", "release": release, "revision": revision, "bytes": len(data)}
    c.p = ptr[0]
    _header(c, w, ptr[1], release)
    sections = {"Header": ptr[1] - w.pop("headerRead")}
    for index, label, parse in ((1, "Tiles", lambda: _tiles(c, w, framed)), (2, "Chests", lambda: _chests(c, w)),
                                (3, "Signs", lambda: _signs(c, w)), (4, "NPCs", lambda: _npcs(c, w)),
                                (5, "Tile entities", lambda: _entities(c, w)), (6, "Pressure plates", lambda: _plates(c, w)),
                                (7, "Housing", lambda: _rooms(c, w)), (8, "Bestiary", lambda: _bestiary(c, w)),
                                (9, "Journey powers", lambda: _powers(c, w))):
        c.p = ptr[index]
        parse()
        sections[label] = ptr[index + 1] - c.p
        if c.p > ptr[index + 1]:
            raise SaveError(f"{label} section read past its end")
    w["unreadBySection"] = {k: v for k, v in sections.items() if v}
    return w


def _header(c, w, end, release):
    b, i = c.boolean, c.i32
    w["name"], w["seed"] = c.string(), c.string()
    c.u64()
    c.raw(16)
    w["worldId"] = i()
    c.raw(16)
    w["height"], w["width"] = i(), i()
    w["mode"] = MODE[i()]
    specials = ["Drunk world", "For the worthy", "Celebration", "The Constant", "Not the bees", "Remix", "No traps", "Zenith"]
    w["specialSeeds"] = [s for s in specials if b()]
    w["created"] = ticks(c.u64())
    c.raw(1 + 4 * (3 + 4 + 3 + 4) + 4 * 3)
    w["spawn"] = (i(), i())
    surface, rock = c.u("d"), c.u("d")
    w["surface"], w["rock"] = surface, rock
    c.u("d")
    b()
    c.i32()
    b()
    b()
    w["dungeon"] = (i(), i())
    w["evil"] = "Crimson" if b() else "Corruption"
    bosses = ["Eye of Cthulhu", "Eater of Worlds or Brain of Cthulhu", "Skeletron", "Queen Bee", "The Destroyer", "The Twins",
              "Skeletron Prime", "Any mechanical boss", "Plantera", "Golem", "King Slime"]
    down = {name: b() for name in bosses}
    w["saved"] = [n for n in ("Goblin Tinkerer", "Wizard", "Mechanic") if b()]
    for name in ("Goblin Army", "Clown", "Frost Legion", "Pirate Invasion"):
        down[name] = b()
    w["orbSmashed"], w["meteorPending"] = b(), b()
    w["orbCount"], w["altarsSmashed"] = c.u8(), i()
    w["hardmode"] = b()
    b()
    c.raw(4 * 3 + 8 + 8 + 1)
    w["raining"] = b()
    i()
    c.f32()
    w["oreTiers"] = [i(), i(), i()]
    c.raw(8 + 4 + 2)
    c.f32()
    w["anglerFinishedToday"] = [c.string() for _ in range(i())]
    if b():
        w["saved"].append("Angler")
    w["anglerQuest"] = i()
    for label in ("Stylist", "Tax Collector", "Golfer"):
        if b():
            w["saved"].append(label)
    i()
    i()
    kills = [i() for _ in range(c.u16())]
    w["bannerKills"] = {npc(k): v for k, v in enumerate(kills) if v}
    if release >= 289:
        c.raw(2 * c.u16())
    b()
    for name in ("Duke Fishron", "Martian Madness", "Lunatic Cultist", "Moon Lord", "Pumpking", "Mourning Wood",
                 "Ice Queen", "Santa-NK1", "Everscream", "Solar Pillar", "Vortex Pillar", "Nebula Pillar", "Stardust Pillar"):
        down[name] = b()
    c.raw(5)
    b()
    b()
    i()
    c.raw(4 * i())
    b()
    i()
    c.raw(8)
    if b():
        w["saved"].append("Tavernkeep")
    for name in ("Old One's Army tier 1", "Old One's Army tier 2", "Old One's Army tier 3"):
        down[name] = b()
    c.raw(1 + 1 + 3)
    b()
    i()
    c.raw(3)
    c.raw(4 * i())
    b()
    b()
    w["preHardmodeOres"] = [i(), i(), i(), i()]
    w["pets"] = [n for n in ("Cat", "Dog", "Bunny") if b()]
    for name in ("Empress of Light", "Queen Slime", "Deerclops"):
        down[name] = b()
    w["unlocked"] = [n for n in ("Nerdy Slime", "Merchant license", "Demolitionist license", "Party Girl license",
                                 "Dye Trader license", "Truffle", "Arms Dealer license", "Nurse license", "Princess license",
                                 "Combat Book: Volume Two", "Peddler's Satchel", "Cool Slime", "Elder Slime", "Clumsy Slime",
                                 "Diva Slime", "Surly Slime", "Mystic Slime", "Squire Slime") if b()]
    w["downed"] = [k for k, v in down.items() if v]
    w["notDowned"] = [k for k, v in down.items() if not v]
    w["headerRead"] = c.p
    if c.p > end:
        raise SaveError("world header read past its end")


def _tiles(c, w, framed):
    d, p = c.d, c.p
    blocks, walls, liquids = Counter(), Counter(), Counter()
    wired = 0
    for _ in range(w["width"]):
        y = 0
        while y < w["height"]:
            f1 = d[p]
            p += 1
            f2 = f3 = 0
            if f1 & 1:
                f2 = d[p]
                p += 1
                if f2 & 1:
                    f3 = d[p]
                    p += 1
                    if f3 & 1:
                        p += 1
            kind = wall = None
            if f1 & 2:
                kind = d[p]
                p += 1
                if f1 & 0x20:
                    kind |= d[p] << 8
                    p += 1
                if framed[kind]:
                    p += 4
                if f3 & 0x08:
                    p += 1
            if f1 & 4:
                wall = d[p]
                p += 1
                if f3 & 0x10:
                    p += 1
            liquid = f1 & 0x18
            if liquid:
                p += 1
            if f3 & 0x40:
                high = d[p]
                p += 1
                wall = (wall or 0) | high << 8
            run = 0
            if f1 & 0x40:
                run = d[p]
                p += 1
            elif f1 & 0x80:
                run = d[p] | d[p + 1] << 8
                p += 2
            count = run + 1
            if kind is not None:
                blocks[kind] += count
            if wall:
                walls[wall] += count
            if liquid:
                liquids["shimmer" if f3 & 0x80 else {8: "water", 16: "lava", 24: "honey"}[liquid]] += count
            if f2 & 0x0E:
                wired += count
            y += count
    c.p = p
    w["blockCounts"], w["wallCounts"], w["wallTiles"] = dict(blocks), dict(walls), sum(walls.values())
    w["liquids"], w["wiredTiles"] = dict(liquids), wired


def _chests(c, w):
    count = c.u16()
    per_section = c.u16() if w["release"] < 294 else None
    chests, totals = [], Counter()
    for _ in range(count):
        x, y, name = c.i32(), c.i32(), c.string()
        size = per_section or c.i32()
        content = []
        for _ in range(size):
            stack = c.u("h")
            if stack > 0:
                iid, prefix = c.i32(), c.u8()
                content.append((item(iid), stack))
                totals[item(iid)] += stack
        chests.append({"x": x, "y": y, "name": name, "items": content})
    w["chests"], w["chestTotals"] = chests, dict(totals)


def _signs(c, w):
    w["signs"] = [{"text": c.string(), "x": c.i32(), "y": c.i32()} for _ in range(c.u16())]


def _npcs(c, w):
    c.raw(4 * c.i32())
    town = []
    while c.boolean():
        kind = c.i32()
        given, x, y, homeless = c.string(), c.f32(), c.f32(), c.boolean()
        home = (c.i32(), c.i32())
        if c.u8() & 1:
            c.i32()
        town.append({"type": npc(kind), "name": given, "homeless": homeless, "home": home, "at": (int(x // 16), int(y // 16))})
    w["townNpcs"] = town
    while c.boolean():
        c.i32()
        c.raw(8)


def _entities(c, w):
    names = ["Training dummy", "Item frame", "Logic sensor", "Mannequin", "Weapon rack", "Hat rack", "Plate", "Pylon"]
    kinds, held = Counter(), Counter()

    def stored():
        iid, prefix, stack = c.u("h"), c.u8(), c.u("h")
        if iid:
            held[item(iid)] += stack

    for _ in range(c.i32()):
        kind = c.u8()
        c.raw(8)
        kinds[names[kind] if kind < len(names) else f"type {kind}"] += 1
        if kind == 0:
            c.u16()
        elif kind in (1, 4, 6):
            stored()
        elif kind == 2:
            c.raw(2)
        elif kind == 3:
            slots, dyes = c.u8(), c.u8()
            for bit in range(8):
                if slots >> bit & 1:
                    stored()
            for bit in range(8):
                if dyes >> bit & 1:
                    stored()
        elif kind == 5:
            mask = c.u8()
            for bit in range(4):
                if mask >> bit & 1:
                    stored()
    w["tileEntities"], w["displayed"] = dict(kinds), dict(held)


def _plates(c, w):
    w["pressedPlates"] = c.i32()
    c.raw(8 * w["pressedPlates"])


def _rooms(c, w):
    w["assignedRooms"] = [(npc(c.i32()), c.i32(), c.i32()) for _ in range(c.i32())]


def _bestiary(c, w):
    w["bestiaryKills"] = {npc(c.string()): c.i32() for _ in range(c.i32())}
    w["bestiarySeen"] = [npc(c.string()) for _ in range(c.i32())]
    w["bestiaryTalked"] = [npc(c.string()) for _ in range(c.i32())]


def _powers(c, w):
    powers = {0: ("Freeze time", "?"), 5: ("Godmode", "?"), 8: ("Time speed", "f"), 9: ("Freeze rain", "?"), 10: ("Freeze wind", "?"),
              11: ("Increased placement range", "?"), 12: ("Difficulty slider", "f"), 13: ("Freeze biome spread", "?"), 14: ("Spawn rate slider", "f")}
    out = []
    while c.boolean():
        pid = c.u16()
        if pid not in powers:
            break
        label, fmt = powers[pid]
        if pid in (5, 11):
            break
        out.append((label, c.u(fmt)))
    w["journeyPowers"] = out


def md(m):
    loader = " (tModLoader)" if m["tmodloader"] else ""
    if m["kind"] == "character":
        L = [f"# Terraria character: {m['name']}{loader}", "", f"_Source: `{m['file']}`_", "", "## At a glance", ""]
        worn = [i["name"] for i in m["items"] if i["where"].startswith("Armour")]
        L += bullets([("Worn", ", ".join(worn)), ("Items held", len(m["items"]))])
        L += bullets([("Difficulty", m["difficulty"]), ("Play time", duration(m["playSeconds"])),
                      ("Life", f"{m['life']} of {m['lifeMax']}"), ("Mana", f"{m['mana']} of {m['manaMax']}"),
                      ("Deaths (world / PvP)", f"{m['deathsPve']} / {m['deathsPvp']}"), ("Angler quests finished", m["anglerQuests"]),
                      ("Golfer score", m["golferScore"]), ("Tax money waiting", m["taxMoney"]), ("Last saved", m["lastSaved"]),
                      ("Permanent upgrades", ", ".join(m["upgrades"]) or "none")])
        for where in dict.fromkeys(i["where"] for i in m["items"]):
            rows = [i for i in m["items"] if i["where"] == where]
            L += [f"## {where} ({len(rows)})", ""] + table(["Slot", "Item", "Count", "Prefix"], [(i["slot"], i["name"], i["count"], prefix(i["prefix"])) for i in rows])
        L += ["## Active buffs", ""] + table(["Buff", "Seconds left"], [(block("buffs", b), s) for b, s in m["buffs"]])
        L += ["## Spawn points", ""] + table(["World", "World id", "X", "Y"], [(s["world"], str(s["worldId"]), s["x"], s["y"]) for s in m["spawns"]])
        if m["research"]:
            L += [f"## Journey research ({len(m['research'])})", ""] + table(["Item", "Sacrificed"], sorted(m["research"]))
        L += ["## Not decoded", "", f"{m['bytesUnread']} of {m['bytes']} bytes between the research list and the loadouts (temporary slots, journey powers, flags).", ""]
    else:
        L = [f"# Terraria world: {m['name']}{loader}", "", f"_Source: `{m['file']}`_", "", "## At a glance", ""]
        L += bullets([("Bosses and events beaten", f"{len(m['downed'])} of {len(m['downed']) + len(m['notDowned'])}"),
                      ("Creatures killed", f"{sum(m['bestiaryKills'].values()):,} of {len(m['bestiaryKills'])} kinds"),
                      ("Town residents", len(m["townNpcs"])), ("Chests", len(m["chests"])),
                      ("Items stored in chests", sum(m["chestTotals"].values()))])
        L += ["## World", ""]
        L += bullets([("Size", f"{m['width']} x {m['height']}"), ("Mode", m["mode"]), ("Seed", m["seed"]),
                      ("Special seeds", ", ".join(m["specialSeeds"]) or "none"), ("World evil", m["evil"]), ("Hardmode", m["hardmode"]),
                      ("Created", m["created"]), ("Times saved", m["revision"]), ("Demon or Crimson altars smashed", m["altarsSmashed"]),
                      ("Spawn", f"{m['spawn'][0]}, {m['spawn'][1]}"), ("Dungeon", f"{m['dungeon'][0]}, {m['dungeon'][1]}")])
        L += [f"## Bosses and events beaten ({len(m['downed'])})", "", ", ".join(m["downed"]) or "_none_", "",
              "## Not beaten", "", ", ".join(m["notDowned"]) or "_none_", "",
              "## Rescued and unlocked", "", ", ".join(m["saved"] + m["pets"] + m["unlocked"]) or "_none_", ""]
        L += ["## Town residents", ""] + table(["Type", "Name", "Homeless", "Home tile"], [(t["type"], t["name"], t["homeless"], f"{t['home'][0]}, {t['home'][1]}") for t in m["townNpcs"]])
        kills = m["bestiaryKills"]
        L += [f"## Bestiary: {len(kills)} kinds killed, {sum(kills.values()):,} kills, {len(m['bestiarySeen'])} seen, {len(m['bestiaryTalked'])} talked to", ""]
        L += table(["Creature", "Kills"], sorted(kills.items(), key=lambda kv: -kv[1]))
        L += ["## Banner kill counts", ""] + table(["Creature id or name", "Kills"], sorted(m["bannerKills"].items(), key=lambda kv: -kv[1]))
        L += [f"## Chests ({len(m['chests'])})", "", "### Everything stored in chests", ""]
        L += table(["Item", "Total"], sorted(m["chestTotals"].items(), key=lambda kv: (-kv[1], kv[0])))
        L += ["### Named chests", ""] + table(["Name", "Position", "Contents"], [(x["name"], f"{x['x']}, {x['y']}", ", ".join(f"{a} x{b}" for a, b in x["items"])) for x in m["chests"] if x["name"]])
        if m["signs"]:
            L += ["## Signs and tombstones", ""] + table(["Text", "Position"], [(s["text"], f"{s['x']}, {s['y']}") for s in m["signs"]])
        L += ["## Displays and tile entities", ""] + table(["Kind", "Count"], sorted(m["tileEntities"].items()))
        if m["displayed"]:
            L += table(["Displayed item", "Count"], sorted(m["displayed"].items()))
        L += ["## Terrain", ""] + bullets([("Wall tiles", m["wallTiles"]), ("Wired tiles", m["wiredTiles"]),
                                             *[(f"{k.title()} tiles", v) for k, v in sorted(m["liquids"].items())]])
        L += ["Names are the game's internal tile and wall names. Counts are tiles covered, so a multi-tile object counts each of its cells.", ""]
        for kind, counts, label in (("tiles", m["blockCounts"], "Blocks"), ("walls", m["wallCounts"], "Walls")):
            L += [f"### {label} by kind ({len(counts)})", ""]
            L += table(["Name", "Id", "Tiles"], [(block(kind, i), i, n) for i, n in sorted(counts.items(), key=lambda kv: -kv[1])])
        L += ["## Not decoded", "", "Bytes left in each section: " + (", ".join(f"{k} {v}" for k, v in m["unreadBySection"].items()) or "none") + ".", ""]
    if m["modded"]:
        mm = m["modded"]
        L += ["## tModLoader side file", "", "Sections: " + ", ".join(mm["sections"]) + ".", ""]
        L += table(["Mod", "Entries"], sorted(mm["mods"].items(), key=lambda kv: -kv[1]))
        L += ["### Mod content", ""] + table(["Section", "Entry", "Count"], mm["items"])
    return L


def row(m):
    run = f"{m['kind'].title()} {m['name']}" + (" (tModLoader)" if m["tmodloader"] else "")
    if m["kind"] == "character":
        return run, {"Play time": duration(m["playSeconds"]), "Max life": m["lifeMax"], "Max mana": m["manaMax"],
                     "Deaths": m["deathsPve"], "Items held": len(m["items"]), "Angler quests": m["anglerQuests"]}
    return run, {"Times saved": m["revision"], "Hardmode": m["hardmode"], "Bosses and events": len(m["downed"]),
                 "Kills": sum(m["bestiaryKills"].values()), "Kinds killed": len(m["bestiaryKills"]), "Residents": len(m["townNpcs"]),
                 "Chests": len(m["chests"])}


def seen(m):
    if m["kind"] == "character":
        return {"Item": [i["name"] for i in m["items"]], "Upgrade": m["upgrades"]}
    return {"Boss or event beaten": m["downed"], "Creature killed": list(m["bestiaryKills"]),
            "Resident": [t["type"] for t in m["townNpcs"]]}
