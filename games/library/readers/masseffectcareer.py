"""Mass Effect 1 (Legendary Edition) and Mass Effect 2 (original and Legendary Edition) career saves.

Field order from KarlitosVII/trilogy-save-editor (CeCILL 2.1). Plot and item names come from
db/masseffect.json, built by tools/masseffect_db.py. The Mass Effect 1 launcher profile is read by
readers/masseffect.py, Mass Effect 3 by readers/masseffect3.py."""
import os, struct, zlib

from lib.common import SaveError, base, blob, bullets, duration, find as files, table
from readers import masseffect3 as me3
from readers.masseffect3 import ENDINGS, ORIGINS, REPUTATION, Save, checklist, label, pick, plot_sections, squad_name

NAME = "Mass Effect 1 and 2 careers"
SUFFIXES = (".pcsav",)
ROOTS = tuple(f"{d}/BioWare/{game}" for d in me3._DOCS
              for game in ("Mass Effect 2/Save", "Mass Effect Legendary Edition/Save/ME1", "Mass Effect Legendary Edition/Save/ME2"))
MAGIC = b"\xc1\x83\x2a\x9e"  # Unreal compressed chunk, how Mass Effect 1 wraps a career
CLASSES = ("Soldier", "Engineer", "Adept", "Infiltrator", "Sentinel", "Vanguard")
DIFFICULTY = ("Casual", "Normal", "Veteran", "Hardcore", "Insanity")
QUALITY = ("", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X")
# complex talent ids the editor names; the game's other talent ids have no published name list
TALENTS = {7: "Assault Rifles", 15: "Shotguns", 21: "Sniper Rifles", 49: "Throw", 50: "Lift", 56: "Warp", 57: "Singularity",
           63: "Barrier", 64: "Stasis", 84: "Electronics", 86: "Damping", 91: "Hacking", 93: "Decryption", 98: "First Aid", 99: "Medicine"}


def find(roots):
    out = []
    for p in files(roots, SUFFIXES):
        with open(p, "rb") as fh:
            head = fh.read(4)
        if head == MAGIC or head in (struct.pack("<I", 29), struct.pack("<I", 30)):
            out.append(p)
    return out


def inflate(data):
    """Chunk table: magic, block size, total sizes, then one (packed, unpacked) pair per block."""
    s = Save(data, 4)
    block, packed, total = s.u32(), s.u32(), s.u32()
    if not 0 < block <= 1 << 24 or total > 1 << 27:
        raise SaveError("bad compressed block table")
    chunks = [(s.u32(), s.u32()) for _ in range((total + block - 1) // block)]
    out = bytearray()
    for size, unpacked in chunks:
        z = zlib.decompressobj()
        out += z.decompress(s.raw(size), unpacked)
    if len(out) != total:
        raise SaveError("compressed blocks do not add up to the stated size")
    return bytes(out)


def plot_tail(s, m):
    """Journal and codex, the same in both games."""
    s.i32()
    m["quests"] = len(s.list(lambda: (s.i32(), s.bool(), s.list(s.i32))))
    s.list(s.i32)
    m["codex_pages"] = sum(len(e) for e in s.list(lambda: s.list(lambda: (s.i32(), s.bool()))))
    s.list(s.i32)


def item(s):
    ident, level, maker, _, new, junk = s.i32(), s.u8(), s.i32(), s.i32(), s.bool(), s.bool()
    return ident, level, maker, s.list(lambda: (s.i32(), s.u8(), s.i32(), s.i32()))


def talents(s):
    simple = s.list(lambda: (s.i32(), s.i32()))
    full = s.list(lambda: (s.i32(), s.i32(), s.i32(), s.i32(), s.i32(), s.i32(), s.list(s.i32), s.list(s.i32)))
    return simple, full


def read_me1(data):
    s = Save(inflate(data))
    if s.u32() != 50:
        raise SaveError("not a Mass Effect 1 (Legendary Edition) career")
    s.string(), s.stamp()  # character id, creation date
    m = {"game": 1, "plot": s.vector_plot()}
    plot_tail(s, m)
    m["saved"], m["seconds"] = s.stamp(), s.i32()
    p = m["player"] = {"female": s.bool()}
    s.i32()  # localised class name
    p["class"] = pick(CLASSES, s.u8())
    p["level"], p["xp"], p["first_name"] = s.i32(), s.f32(), s.string()
    s.i32()
    p["origin"], p["reputation"], _ = s.u8(), s.u8(), s.i32()
    s.u8()  # spectre rank
    p["talent_points"], _, _ = s.i32(), s.i32(), s.string()
    p["custom_face"] = s.bool()
    if p["custom_face"]:
        s.head_morph()
    p["talents"] = talents(s)[1]
    p["inventory"] = {name: s.list(lambda: item(s)) for name in ("Equipped", "Quick slots", "Inventory", "Buy back")}
    p["credits"], p["medigel"], p["grenades"], p["omnigel"] = s.i32(), s.i32(), s.f32(), s.f32()
    p["face_code"] = s.string()
    s.bool(), s.i32(), s.f32(), s.f32(), s.u8(), s.f32()  # armour override, template, growth, race, toxic
    s.raw(4 * 4 + 2 + 5 * 4)  # attributes and social skills, then health and shield
    s.i32(), s.bool()  # xp level, driving
    s.list(s.i32)  # game options
    s.bool(), s.raw(5), s.string(), s.f32()  # helmet, five bytes nobody has named, last power, maximum health
    s.list(lambda: (s.i32(), s.i32()))
    s.string(), s.string()
    s.string()  # level name
    m["level_name"] = s.string()
    s.string(), s.raw(24)  # parent map, position

    def henchman():
        h = {"tag": s.string()}
        _, h["talents"] = talents(s)
        h["equipment"], _ = s.list(lambda: item(s)), s.list(lambda: item(s))
        h["talent_points"] = s.i32()
        s.raw(4 * 4 + 1 + 2 * 4 + 2 + 4 * 5 + 2 + 2 * 4)  # pool, template, names, class, growth, attributes, health
        h["level"], _, _, _ = s.i32(), s.bool(), s.u8(), s.f32()
        return h

    m["squad"] = s.list(henchman)
    return m  # display name, file name and the per-map object states follow; they are not read


def read_me2(data):
    version = struct.unpack("<I", data[:4])[0]
    s = Save(data[:-4], 4)
    s.string()
    m = {"game": 2, "legendary": version == 30, "intact": me3.crc(data[:-4]) == struct.unpack("<I", data[-4:])[0],
         "seconds": s.f32()}
    s.i32()
    m["level_name"] = s.string()
    m["difficulty"], m["ending"], m["saved"] = s.u8(), s.u32(), s.stamp()
    s.raw(24 + 4)
    m["world"] = s.world()
    m["world"]["characters stored"] = len(s.list(lambda: s.raw(16)))
    p = m["player"] = {"female": s.bool(), "class": label(s.string()).replace("Player ", "").replace(" Non Combat", "")}
    p["level"], p["xp"], p["first_name"] = s.i32(), s.f32(), s.string()
    s.i32()
    p["origin"], p["reputation"], p["talent_points"] = s.u8(), s.u8(), s.i32()
    [s.string() for _ in range(3)]
    p["custom_face"] = s.appearance()

    def power():
        name, rank = s.string(), s.f32()
        s.string(), s.i32()
        return name, rank

    p["powers"] = s.list(power)
    p["weapons"] = s.list(lambda: (s.string(), s.i32(), s.i32(), s.bool(), s.bool(), s.string()))
    p["loadout"] = s.loadout()
    s.list(lambda: (s.string(), s.i32()))
    for key in ("credits", "medigel", "eezo", "iridium", "palladium", "platinum", "probes"):
        p[key] = s.i32()
    p["fuel"], p["face_code"] = s.f32(), s.string()
    s.i32()
    if version == 30:
        m["import"] = [s.i32(), s.i32(), *(s.f32() for _ in range(5))]

    def henchman():
        h = {"tag": s.string(), "powers": s.list(power), "level": s.i32(), "talent_points": s.i32(), "loadout": s.loadout()}
        s.string()
        return h

    m["squad"] = s.list(henchman)
    m["plot"] = s.vector_plot()
    plot_tail(s, m)
    m["imported"] = s.vector_plot()
    m["planets"] = s.list(lambda: (s.i32(), s.bool(), len(s.list(lambda: s.raw(8)))))
    m["dlcs"] = s.list(lambda: (s.i32(), s.string()))
    if not s.done():
        raise SaveError(f"{len(s.d) - s.p} bytes left over: the layout does not match this save")
    return m


def read(path):
    data = blob(path)
    if data[:4] == MAGIC:
        m = read_me1(data)
    elif len(data) > 64 and data[:4] in (struct.pack("<I", 29), struct.pack("<I", 30)):
        m = read_me2(data)
    else:
        raise SaveError("not a Mass Effect 1 or 2 career save")
    m["path"] = str(path)
    return m


def item_name(entry, names):
    ident, level, maker = entry[0], entry[1], entry[2]
    text = names.get(f"{ident},{maker}") or f"unnamed item {ident} by maker {maker}"
    return "empty" if text == "None" else f"{text} {pick(QUALITY, level)}".strip()


def talent_table(full):
    named = [(TALENTS[t[0]], f"{t[1]} of {t[2]}") for t in full if t[0] in TALENTS]
    other = [t for t in full if t[0] not in TALENTS]
    L = table(["Talent", "Rank"], named) if named else []
    if other:
        L += [f"Class talents without a published name ({len(other)}): " +
              ", ".join(f"talent {t[0]} at {t[1]} of {t[2]}" for t in other) + ".", ""]
    return L


def md(m, db=None):
    db = me3.database() if db is None else db
    p, plot, game = m["player"], m["plot"], m["game"]
    groups = db.get(f"me{game}", [])
    title = f"Mass Effect {game}"
    L = [f"# {title}: {p['first_name']} Shepard, {base(m['path'])}", "", f"_Source: `{base(m['path'])}`_", "", "## At a glance", ""]
    L += bullets([
        ("Shepard", f"{p['first_name']}, {'female' if p['female'] else 'male'}, {pick(ORIGINS, p['origin'])}, {pick(REPUTATION, p['reputation'])}"),
        ("Edition", "Legendary Edition" if game == 1 or m["legendary"] else "original"),
        ("Class", p["class"]), ("Level", p["level"]), ("Experience", round(p["xp"])),
        ("Difficulty", pick(DIFFICULTY, m["difficulty"]) if game == 2 else None), ("Time played", duration(m["seconds"])),
        ("Saved", m["saved"]), ("Ending state", pick(ENDINGS, m["ending"]) if game == 2 else None), ("Location", m["level_name"]),
        ("Credits", p["credits"]), ("Medi-gel", round(p["medigel"])), ("Unspent talent points", p["talent_points"]),
        ("Squad members stored", len(m["squad"])), ("Journal entries", m["quests"]), ("Codex pages", m["codex_pages"]),
        ("Checksum", ("matches" if m["intact"] else "DOES NOT match: the file was changed or damaged") if game == 2 else None)])

    if game == 1:
        items = db.get("me1_items", {})
        L += ["## Talents", ""] + talent_table(p["talents"])
        for bag, entries in p["inventory"].items():
            L += [f"## {bag}: {len(entries)} item{'' if len(entries) == 1 else 's'}", ""]
            count = {}
            for e in entries:
                text = item_name(e, items)
                if e[3]:
                    text += " with " + ", ".join(item_name(x, items) for x in e[3])
                count[text] = count.get(text, 0) + 1
            L += table(["Item", "Number"], sorted(count.items()))
        L += ["## Squad", ""]
        L += table(["Squad member", "Level", "Talent points", "Equipment"],
                   [(squad_name(h["tag"]), h["level"], h["talent_points"],
                     ", ".join(item_name(e, items) for e in h["equipment"]) or "none") for h in m["squad"]])
        for h in m["squad"]:
            L += [f"### {squad_name(h['tag'])}", ""] + talent_table(h["talents"])
    else:
        L += ["## Powers", ""] + table(["Power", "Rank"], [(label(a), f"{b:g}") for a, b in p["powers"]])
        L += ["## Weapons equipped", ""] + bullets([(slot, label(w)) for slot, w in zip(me3.SLOTS, p["loadout"]) if w not in ("", "None")])
        L += ["## Weapons carried", ""] + table(["Weapon", "Ammo left"], [(label(w[0]), f"{max(w[2] - w[1], 0)} of {w[2]}") for w in p["weapons"]])
        L += ["## Resources", ""]
        L += table(["Resource", "Amount"], [(k.capitalize(), p[k]) for k in ("credits", "medigel", "eezo", "iridium", "palladium", "platinum", "probes", "fuel")])
        if "import" in m:
            keys = ("Imported Mass Effect 1 level", "Starting level", "Bonus experience", "Bonus credits", "Bonus resources",
                    "Bonus paragon", "Bonus renegade")
            L += ["## Mass Effect 1 import", ""] + bullets(list(zip(keys, m["import"])))
        L += ["## Squad", ""]
        L += table(["Squad member", "Level", "Talent points", "Weapons equipped"],
                   [(squad_name(h["tag"]), h["level"], h["talent_points"],
                     ", ".join(label(w) for w in h["loadout"] if w not in ("", "None")) or "none") for h in m["squad"]])
        for h in m["squad"]:
            L += [f"### {squad_name(h['tag'])}", ""] + table(["Power", "Rank"], [(label(a), f"{b:g}") for a, b in h["powers"]])
        lists = [(s, g, body) for s, g, body in groups if s in ("research_upgrades", "rewards")]
        if lists:
            L += ["## Upgrades and rewards", ""]
            for section, group, body in lists:
                L += checklist(group or section.capitalize(), plot, body.get("booleans", {}))
            groups = [g for g in groups if g[0] not in ("research_upgrades", "rewards")]

    L += ["## Plot choices and progress", ""] + plot_sections(plot, groups, 3)
    if game == 2:
        L += ["## Galaxy map and downloadable content", ""]
        L += bullets([("Planets on record", len(m["planets"])), ("Planets visited", sum(x[1] for x in m["planets"])),
                      ("Probes launched", sum(x[2] for x in m["planets"])),
                      ("Downloadable content", ", ".join(x[1] for x in m["dlcs"]) or "none")])
    L += ["## Other state", ""] + bullets([("Plot flags set", len(plot["booleans"])), ("Custom face", p["custom_face"]),
                                           ("Face code", p["face_code"] or None)])
    L += ["Not decoded: unnamed plot flags and talents, positions and the state of objects on each map.", ""]
    return L


def row(m):
    p = m["player"]
    run = f"Mass Effect {m['game']}: {os.path.basename(os.path.dirname(m['path'])) or p['first_name']}"
    return run, {"Level": p["level"], "Time played (s)": int(m["seconds"]), "Credits": p["credits"],
                 "Plot flags set": len(m["plot"]["booleans"]), "Squad members": len(m["squad"]), "Journal entries": m["quests"],
                 "Location": m["level_name"]}


def seen(m):
    return {"Squad": [squad_name(h["tag"]) for h in m["squad"]], "Locations": [m["level_name"]]}
