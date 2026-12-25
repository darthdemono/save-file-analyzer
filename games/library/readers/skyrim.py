"""Skyrim (LE and SE) .ess. Layout from the UESP "Save File Format" pages (documentation only).

Names come from db/skyrim_names.json (UESP, CC BY-SA 2.5); a form that is not in it is shown as its FormID."""
import datetime, json, struct, zlib
from collections import Counter
from pathlib import Path

from lib import skyrim_player as sp
from lib.common import Cur, SaveError, bullets, n, table, when
from lib.skyrim_player import vsval

NAME = "The Elder Scrolls V: Skyrim"
SUFFIXES = (".ess",)
ROOTS = ("~/Documents/My Games/Skyrim Special Edition/Saves", "/mnt/*/Documents/My Games/Skyrim*/Saves",
         "/mnt/*/Backup/Documents/My Games/Skyrim*/Saves",
         "~/.local/share/Steam/steamapps/compatdata/489830/pfx/drive_c/users/*/Documents/My Games/Skyrim*/Saves")
TYPES = ("REFR ACHR PMIS PGRE PBEA PFLA CELL INFO QUST NPC_ ACTI TACT ARMO BOOK CONT DOOR INGR LIGH MISC APPA STAT MSTT "
         "FURN WEAP AMMO KEYM ALCH IDLM NOTE ECZN CLAS FACT PACK NAVM WOOP MGEF SMQN SCEN LCTN RELA PHZD PBAR PCON FLST "
         "LVLN LVLI LVSP PARW ENCH").split()
MONTHS = ("Morning Star", "Sun's Dawn", "First Seed", "Rain's Hand", "Second Seed", "Midyear", "Sun's Height", "Last Seed",
          "Hearthfire", "Frostfall", "Sun's Dusk", "Evening Star")
STAT_GROUPS = ("General", "Quests", "Combat", "Magic", "Crafting", "Crime", "DLC")
SKILLS = tuple(sp.VALUES[i] for i in range(6, 24))


def lz4_block(src, size):
    out, i = bytearray(), 0
    while i < len(src):
        token = src[i]
        i += 1
        length = token >> 4
        if length == 15:
            while True:
                length += src[i]
                i += 1
                if src[i - 1] != 255:
                    break
        out += src[i : i + length]
        i += length
        if i >= len(src):
            break
        off = src[i] | src[i + 1] << 8
        i += 2
        length = token & 15
        if length == 15:
            while True:
                length += src[i]
                i += 1
                if src[i - 1] != 255:
                    break
        length += 4
        start = len(out) - off
        if off == 0 or start < 0:
            raise SaveError("bad LZ4 back reference")
        while length > 0:
            chunk = out[start : start + min(length, off)]
            out += chunk
            start += len(chunk)
            length -= len(chunk)
    if len(out) != size:
        raise SaveError(f"LZ4 gave {len(out)} bytes, header says {size}")
    return bytes(out)


def names():
    path = Path(__file__).resolve().parent.parent / "db" / "skyrim_names.json"
    return json.loads(path.read_text(encoding="utf-8"))["names"] if path.is_file() else {}


def read(path):
    with open(path, "rb") as fh:
        data = fh.read()
    if data[:13] != b"TESV_SAVEGAME":
        raise SaveError("not a Skyrim save")
    c = Cur(data, 13)
    c.u32()
    version, number = c.u32(), c.u32()
    name, level, location, game_date, race = c.wstr(), c.u32(), c.wstr(), c.wstr(), c.wstr()
    sex, xp, xp_next, filetime = c.u16(), c.f32(), c.f32(), c.u64()
    width, height = c.u32(), c.u32()
    compression = c.u16() if version >= 12 else 0
    c.raw(width * height * (4 if version >= 12 else 3))
    if compression:
        base = c.p  # stored offsets count from the two length fields
        plain, packed = c.u32(), c.u32()
        blob = c.raw(packed)
        body = lz4_block(blob, plain) if compression == 2 else zlib.decompress(blob)
    else:
        base, body = c.p, data[c.p :]
    b = Cur(body)
    form_version = b.u8()
    b.u32()
    plugins = [b.wstr() for _ in range(b.u8())]
    light = [b.wstr() for _ in range(b.u16())] if version >= 12 and form_version >= 78 else []
    form_array_at, unknown3_at, g1_at, g2_at, cf_at, g3_at, g1_n, g2_n, g3_n, cf_n = [b.u32() for _ in range(10)]
    b.raw(15 * 4)

    f = Cur(body, form_array_at - base)
    form_ids = [f.u32() for _ in range(f.u32())]
    worldspaces = [f.u32() for _ in range(f.u32())]

    def ref(cur):
        v = int.from_bytes(cur.raw(3), "big")
        kind, v = v >> 22, v & 0x3FFFFF
        if kind == 0:
            return form_ids[v - 1] if 0 < v <= len(form_ids) else 0
        return v if kind == 1 else 0xFF000000 | v

    def source(fid):
        top = fid >> 24
        if top == 0xFF:
            return "created in play"
        if top == 0xFE:
            i = (fid >> 12) & 0xFFF
            return light[i] if i < len(light) else "unknown light plugin"
        return plugins[top] if top < len(plugins) else "unknown plugin"

    known = names()

    def name_of(fid):
        """The published name, or None."""
        at = (fid >> 24, fid & 0xFFFFFF)
        if at[0] == 0xFF:
            return None
        plugin, own = (source(fid), fid & 0xFFF) if at[0] == 0xFE else (source(fid), at[1])
        return known.get(plugin.lower(), {}).get(f"{own:06X}")

    def label(fid):
        return name_of(fid) or f"{fid:08X} ({source(fid)})"

    globals_ = {}
    for at, count in ((g1_at, g1_n), (g2_at, g2_n), (g3_at, g3_n + 1)):
        g = Cur(body, at - base)
        for _ in range(count):
            if g.p + 8 > len(body):
                break
            kind, length = g.u32(), g.u32()
            if kind > 1200:
                break
            globals_[kind] = g.raw(length)

    stats = []
    if 0 in globals_:
        s = Cur(globals_[0])
        for _ in range(s.u32()):
            stat, cat, value = s.wstr(), s.u8(), s.i32()
            stats.append((STAT_GROUPS[cat] if cat < len(STAT_GROUPS) else str(cat), stat, value))
    where = None
    if 1 in globals_:
        s = Cur(globals_[1])
        s.u32()
        world, cx, cy, cell = ref(s), s.i32(), s.i32(), ref(s)
        where = {"worldspace": world, "cellX": cx, "cellY": cy, "cell": cell, "x": s.f32(), "y": s.f32(), "z": s.f32()}

    types, quests, npc, read_books, cleared, ingredients, words, failed, actor = Counter(), [], {}, [], [], [], [], 0, {}
    w = Cur(body, cf_at - base)
    for _ in range(cf_n):
        fid = ref(w)
        flags, kind, _ver = w.u32(), w.u8(), w.u8()
        size = {0: "B", 1: "H", 2: "I"}[kind >> 6]
        len1, len2 = w.u(size), w.u(size)
        blob = w.raw(len1)
        kind &= 0x3F
        form = TYPES[kind] if kind < len(TYPES) else f"type {kind}"
        types[form] += 1
        if len2 and (form in ("QUST", "NPC_") or fid == sp.PLAYER):
            blob = zlib.decompress(blob)
        try:
            if form == "QUST":
                quests.append(_quest(Cur(blob), fid, flags, source(fid)))
            elif form == "NPC_" and fid == 7:
                npc = _player(Cur(blob), flags, ref, label)
            elif form == "ACHR" and fid == sp.PLAYER:
                actor = sp.player(blob, flags, ref, xp, xp_next)
            elif form == "BOOK" and flags & 0x40:
                read_books.append(fid)
            elif form == "LCTN" and flags & 0x80000000:
                cleared.append(fid)
            elif form == "INGR" and flags & 0x80000000:
                ingredients.append(fid)
            elif form == "WOOP":
                words.append(fid)
        except (SaveError, struct.error, KeyError):
            failed += 1

    made, clock = {}, None
    try:
        made = sp.created(globals_.get(4, b"\0" * 4), ref)
    except SaveError:
        failed += 1
    if 3 in globals_:
        g = sp.global_variables(globals_[3], ref)
        if all(i in g for i in (0x35, 0x36, 0x37, 0x38)) and 0 <= g[0x36] < 12:
            minutes = int(g[0x38] * 60)
            clock = f"{int(g[0x37])} {MONTHS[int(g[0x36])]}, 4E {int(g[0x35])}, {minutes // 60:02d}:{minutes % 60:02d}"
    effects = lambda fid: ", ".join(f"{label(e)} {n(round(m, 1))}" + (f" for {t} s" if t else "") for e, m, t, _ in made[fid])

    def item(fid, count, extra):
        """(name, count, notes, FormID) of one inventory line."""
        notes = []
        for x in extra:
            if sp.WORN in x or sp.WORN_LEFT in x:
                notes.append("equipped" + (" (left hand)" if sp.WORN_LEFT in x else ""))
            if x.get(sp.NAME, [None])[0]:
                notes.append(f'named "{x[sp.NAME][0]}"')
            if sp.HEALTH in x:
                notes.append(f"improved to {x[sp.HEALTH][0]:.2f}")
            if sp.CHARGE in x:
                notes.append(f"charge {n(round(x[sp.CHARGE][0]))}")
            if x.get(sp.ENCHANTMENT, [None])[0] in made:
                notes.append("enchanted: " + effects(x[sp.ENCHANTMENT][0]))
        shown = "Made in play: " + effects(fid) if fid in made else name_of(fid) or "(no published name)"
        return shown, count, "; ".join(dict.fromkeys(notes)), f"{fid:08X}"

    base, now = actor.get("base", {}), actor.get("now", {})
    bag = sp.carried(actor["items"]) if "items" in actor else None
    character = {
        "items": None if bag is None else sorted((item(i, c, x) for i, (c, x) in bag.items()), key=lambda r: (r[0].startswith("("), r[0])),
        "gold": None if bag is None else bag.get(0xF, (0,))[0],
        "values": [(sp.VALUES[i], base[i], now.get(i)) for i in (24, 25, 26) if i in base],
        "weight": base.get(31), "capacity": now.get(32),
        "skills": [(s, base.get(6 + i), *(actor["skills"][i] if "skills" in actor else (None, None))) for i, s in enumerate(SKILLS)]
        if base else [],
        "perks": [label(p) for p, _ in actor.get("perks", [])], "spells": sorted({label(s) for s in actor.get("spells", [])}),
        "unread": actor.get("unread", ["the player's record"]),
    }
    stamp = datetime.datetime(1601, 1, 1) + datetime.timedelta(microseconds=filetime // 10)
    hx = lambda ids: sorted(label(i) for i in ids)
    return {
        "file": path.rsplit("/", 1)[-1], "edition": "Special Edition" if version >= 12 else "Legendary Edition",
        "saveNumber": number, "name": name, "level": level, "location": location, "gameDate": game_date,
        "race": race.removesuffix("Race"), "sex": "female" if sex == 1 else "male", "xp": round(xp, 1),
        "xpNext": round(xp_next, 1), "savedUtc": stamp.strftime("%d-%m-%Y %H:%M"),
        "plugins": plugins, "lightPlugins": light, "formVersion": form_version,
        "stats": stats, "where": where, "player": npc, "character": character, "clock": clock, "quests": quests,
        "booksRead": hx(read_books), "locationsCleared": hx(cleared), "ingredientsLearned": hx(ingredients),
        "wordsTouched": hx(words), "worldspacesVisited": hx(worldspaces), "changeForms": dict(types),
        "bytes": len(body), "changeFormsNotParsed": failed,
    }


def _quest(c, fid, flags, src):
    q = {"id": f"{fid:08X}", "source": src, "stages": [], "objectives": [], "ran": bool(flags & 0x04000000)}
    try:
        if flags & 0x1:
            c.u32()
            c.u16()
        if flags & 0x2:
            c.u16()
        if flags & 0x4:
            c.f32()
        if flags & 0x80000000:
            for _ in range(vsval(c)):
                stage, done = c.u16(), c.u8()
                q["stages"].append((stage, done))
        if flags & 0x20000000:
            for _ in range(vsval(c)):
                q["objectives"].append((c.u32(), c.u32()))
    except SaveError:
        q["partial"] = True
    return q


def _player(c, flags, ref, label):
    p = {}
    hexref = lambda: label(ref(c))
    if flags & 0x1:
        c.u32()
        c.u16()
    if flags & 0x2:
        a = Cur(c.raw(24))
        p["baseFlags"] = a.u32()
    if flags & 0x40:
        p["factions"] = [(hexref(), c.u("b")) for _ in range(vsval(c))]
    if flags & 0x10:
        p["spells"] = [hexref() for _ in range(vsval(c))]
        p["leveledSpells"] = [hexref() for _ in range(vsval(c))]
        p["shouts"] = [hexref() for _ in range(vsval(c))]
    if flags & 0x8:
        c.raw(20)
    if flags & 0x20:
        p["fullName"] = c.wstr()
    if flags & 0x200:
        values, mods = list(c.raw(18)), list(c.raw(18))
        p["skills"] = list(zip(SKILLS, values, mods))
        p["health"], p["magicka"], p["stamina"] = c.u16(), c.u16(), c.u16()
    return p


def play_time(raw):
    """"hhh.mm.ss" from the save -> "12h 25m"; anything else is shown as it is."""
    parts = str(raw).split(".")
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        return f"{int(parts[0])}h {int(parts[1]):02d}m"
    return raw


def md(m):
    L = [f"# Skyrim save: {m['name']}, level {m['level']}", "", f"_Source: `{m['file']}`_", ""]
    st = {a: v for _, a, v in m["stats"]}
    L += ["## At a glance", ""]
    bounty = sum(v for _, a, v in m["stats"] if a.endswith("Bounty"))
    L += bullets([(k, st.get(k)) for k in ("Days Passed", "Quests Completed", "Misc Objectives Completed", "Main Quests Completed",
                                           "Side Quests Completed", "Locations Discovered", "Dungeons Cleared", "Standing Stones Found",
                                           "Dragon Souls Collected", "Shouts Learned", "Words Of Power Learned", "Spells Learned",
                                           "Skill Increases", "Books Read", "Most Gold Carried", "Gold Found")]
                 + [("People, animals and creatures killed", sum(st.get(k, 0) for k in ("People Killed", "Animals Killed", "Creatures Killed",
                                                                                       "Undead Killed", "Daedra Killed", "Automatons Killed"))),
                    ("Bounty owed, all holds", bounty)])
    L += ["## Character", ""]
    L += bullets([("Edition", m["edition"]), ("Save number", m["saveNumber"]), ("Race", m["race"]), ("Sex", m["sex"]),
                  ("Level", m["level"]), ("Experience to next level", f"{n(m['xp'])} of {n(m['xpNext'])}"),
                  ("Gold", m["character"]["gold"]), ("Location", m["location"]), ("Date in the game", m["clock"]), ("Play time", play_time(m["gameDate"])),
                  ("Saved (UTC)", m["savedUtc"])])
    if m["where"]:
        w = m["where"]
        L += ["## Position", ""] + bullets([("Worldspace FormID", f"{w['worldspace']:08X}"), ("Cell FormID", f"{w['cell']:08X}"),
                                             ("Grid", f"{w['cellX']}, {w['cellY']}"),
                                             ("Coordinates", f"{w['x']:.0f}, {w['y']:.0f}, {w['z']:.0f}")])
    for group in dict.fromkeys(s[0] for s in m["stats"]):
        L += [f"## {group} statistics", ""] + table(["Statistic", "Value"], [(a, v) for g, a, v in m["stats"] if g == group])
    p, who = m["player"], m["character"]
    if who["values"]:
        L += ["## Attributes", "", "The base value counts level-ups; the current value also counts damage, equipment and active effects.", ""]
        L += table(["Attribute", "Base", "Current"], [(a, b, None if now is None else round(now, 1)) for a, b, now in who["values"]])
        L += bullets([("Weight carried", who["weight"] and round(who["weight"], 1)), ("Carrying capacity", who["capacity"])])
    if who["skills"]:
        L += ["## Skills", ""] + table(["Skill", "Level", "Experience", "Needed for the next level"],
                                       [(a, b, x and round(x, 1), y and round(y, 1)) for a, b, x, y in who["skills"]])
    if who["perks"]:
        L += [f"## Perks ({len(who['perks'])})", "", "Entries without a name are ones the game or its add-ons give out in the background.", ""]
        L += [f"- {x}" for x in sorted(who["perks"], key=lambda x: (x[:8].isalnum() and x[8:10] == " (", x))] + [""]
    if who["items"] is not None:
        L += [f"## Inventory ({len(who['items'])} kinds of item)", "", "The save stores differences from the starting inventory "
              "of the unmodified game; the counts here have it added back.", ""] + table(["Item", "Count", "Notes", "FormID"], who["items"])
    spells = sorted({*p.get("spells", []), *who["spells"]})
    for found, title in ((spells, "Spells, powers and abilities"), (p.get("shouts"), "Shouts")):
        if found:
            L += [f"## {title} ({len(found)})", ""] + [f"- {x}" for x in found] + [""]
    if p.get("factions"):
        L += ["## Factions", ""] + table(["Faction", "Rank"], p["factions"])
    staged = [q for q in m["quests"] if q["stages"] or q["objectives"]]
    L += ["## Quests", "", f"{len(m['quests'])} quest records changed from the game files, {len(staged)} with stages or objectives. "
          "Quest names live in the game's plugin files, which are not installed here, so quests are listed by FormID.", ""]
    L += table(["Quest", "From", "Highest stage done", "Stages done", "Objectives (id:state)"],
               [(q["id"], q["source"], max((s for s, d in q["stages"] if d & 1), default="-"),
                 " ".join(str(s) for s, d in sorted(q["stages"]) if d & 1) or "-",
                 " ".join(f"{a}:{b}" for a, b in q["objectives"]) or "-") for q in staged])
    for key, title in (("booksRead", "Books read"), ("locationsCleared", "Locations cleared"),
                       ("ingredientsLearned", "Ingredients with learned effects"), ("wordsTouched", "Words of Power changed"),
                       ("worldspacesVisited", "Worldspaces visited")):
        L += [f"## {title} ({len(m[key])})", "", ", ".join(m[key]) or "_none_", ""]
    L += [f"## Plugins ({len(m['plugins'])} full, {len(m['lightPlugins'])} light)", ""]
    L += table(["#", "Plugin"], [(f"{i:02X}", x) for i, x in enumerate(m["plugins"])] + [(f"FE {i:03X}", x) for i, x in enumerate(m["lightPlugins"])])
    L += ["## Changed objects by type", ""] + table(["Type", "Count"], sorted(m["changeForms"].items(), key=lambda kv: -kv[1]))
    L += ["## Not decoded", "", "Scripts (Papyrus), AI and physics state are left unread, and so are the player's running "
          "magic effects, whose layout differs per effect and is not published.",
          f"Records that failed to parse: {m['changeFormsNotParsed']}."
          + (f" Parts of the player's record not read in this save: {', '.join(who['unread'])}." if who["unread"] else ""), ""]
    return L


def row(m):
    st = {a: v for _, a, v in m["stats"]}
    cols = {"Level": m["level"], "Gold": m["character"]["gold"], "Location": m["location"], "Save #": m["saveNumber"]}
    for k in ("Days Passed", "Quests Completed", "Locations Discovered", "Dungeons Cleared", "People Killed",
              "Creatures Killed", "Dragon Souls Collected", "Words Of Power Learned", "Gold Found", "Books Read"):
        cols[k] = st.get(k)
    return m["name"], cols


def seen(m):
    return {"Location reached": [m["location"]],
            "Quest with a completed stage": [q["id"] for q in m["quests"] if any(d & 1 for _, d in q["stages"])],
            "Location cleared": m["locationsCleared"], "Book read": m["booksRead"], "Perk": m["character"]["perks"],
            "Spell or ability": m["character"]["spells"], "Shout": m["player"].get("shouts", [])}
