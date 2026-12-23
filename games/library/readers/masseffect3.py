"""Mass Effect 3 career saves (.pcsav), original PC and Legendary Edition: both are save version 59.

Field order from KarlitosVII/trilogy-save-editor (CeCILL 2.1) and Gibbed.MassEffect3 (zlib).
Names of plot flags and weapons come from db/masseffect.json, built by tools/masseffect_db.py."""
import json, os, re, struct
from pathlib import Path

from lib.common import Cur, SaveError, base, blob, bullets, duration, find as files, n, table

NAME = "Mass Effect 3"
SUFFIXES = (".pcsav",)
_DOCS = ("/mnt/*/Backup/Documents", "/mnt/*/Documents", "~/Documents",
         "~/Games/Heroic/Prefixes/*/drive_c/users/*/Documents",
         "~/Games/Heroic/Prefixes/*/*/pfx/drive_c/users/steamuser/Documents",
         "~/Games/SteamLibrary/steamapps/compatdata/1238020/pfx/drive_c/users/steamuser/Documents",
         "~/Games/SteamLibrary/steamapps/compatdata/1328670/pfx/drive_c/users/steamuser/Documents")
ROOTS = tuple(f"{d}/BioWare/{game}" for d in _DOCS for game in ("Mass Effect 3/Save", "Mass Effect Legendary Edition/Save/ME3"))
DB = Path(__file__).resolve().parent.parent / "db" / "masseffect.json"

ORIGINS = ("none", "Spacer", "Colonist", "Earthborn")
REPUTATION = ("none", "Sole Survivor", "War Hero", "Ruthless")
DIFFICULTY = ("Narrative", "Casual", "Normal", "Hardcore", "Insanity")
ENDINGS = ("not finished", "Out in a blaze of glory", "Lived to fight again")
SLOTS = ("Assault rifle", "Shotgun", "Sniper rifle", "SMG", "Pistol", "Heavy weapon")


def crc(data, table=[]):
    """CRC32, not bit reflected (the BZIP2 variant): the last four bytes of a Mass Effect 2 or 3 save."""
    if not table:
        for i in range(256):
            c = i << 24
            for _ in range(8):
                c = (c << 1 ^ (0x04C11DB7 if c & 0x80000000 else 0)) & 0xFFFFFFFF
            table.append(c)
    c = 0xFFFFFFFF
    for b in data:
        c = (c << 8 & 0xFFFFFFFF) ^ table[c >> 24 ^ b]
    return c ^ 0xFFFFFFFF


class Save(Cur):
    """Unreal archive pieces shared by the three games."""

    def bool(self):
        v = self.u32()
        if v > 1:
            raise SaveError(f"bad yes/no value at {self.p - 4}: the layout does not match this save")
        return bool(v)

    def string(self):
        size = self.i32()
        if size < 0:
            return self.raw(-size * 2).decode("utf-16-le", "replace").rstrip("\0")
        return self.raw(size).decode("cp1252", "replace").rstrip("\0")

    def count(self):
        v = self.u32()
        if v > len(self.d) - self.p:  # every element takes at least a byte
            raise SaveError(f"list of {v} entries at {self.p - 4} passes the end of the save")
        return v

    def list(self, item):
        return [item() for _ in range(self.count())]

    def map(self, key, value):
        return dict((key(), value()) for _ in range(self.count()))

    def floats(self, count):
        return struct.unpack(f"<{count}f", self.raw(4 * count))

    def stamp(self):
        seconds, day, month, year = self.i32(), self.i32(), self.i32(), self.i32()
        return f"{day:02d}-{month:02d}-{year} {seconds // 3600:02d}:{seconds % 3600 // 60:02d}"

    def bits(self):
        words = self.list(self.u32)
        return {i * 32 + j for i, w in enumerate(words) if w for j in range(32) if w >> j & 1}

    def vector_plot(self):
        """Plot table of Mass Effect 1 and 2: flags, then integers and floats indexed by plot id."""
        return {"booleans": self.bits(), "integers": dict(enumerate(self.list(self.i32))), "floats": self.list(self.f32)}

    def levels(self):
        self.list(lambda: (self.string(), self.bool(), self.bool()))

    def world(self):
        """Loaded levels, streaming states, scripted switches and doors: counted, not interpreted."""
        out = {}
        out["levels"] = len(self.list(lambda: (self.string(), self.bool(), self.bool())))
        out["streaming states"] = len(self.list(lambda: (self.string(), self.bool())))
        out["scripted switches"] = len(self.list(lambda: (self.raw(16), self.bool())))
        out["doors"] = len(self.list(lambda: self.raw(18)))
        return out

    def head_morph(self):
        self.string()
        self.list(self.string)
        self.list(lambda: (self.string(), self.f32()))
        self.list(lambda: (self.string(), self.raw(12)))
        for _ in range(4):
            self.raw(12 * self.count())
        self.list(lambda: (self.string(), self.f32()))
        self.list(lambda: (self.string(), self.raw(16)))
        self.list(lambda: (self.string(), self.string()))

    def appearance(self):
        self.u8()
        self.raw(13 * 4)
        custom = self.bool()
        if custom:
            self.head_morph()
        return custom

    def loadout(self):
        return [self.string() for _ in range(6)]


# squad tags that do not spell the person's name; the Mass Effect 2 ones match the ids in its plot table
TAGS = {"marine": "James", "prothean": "Javik", "edi": "EDI",
        "asari": "Liara", "quarian": "Tali", "humanfemale": "Ashley", "humanmale": "Kaidan", "krogan": "Wrex", "turian": "Garrus",
        "vixen": "Miranda", "leading": "Jacob", "convict": "Jack", "geth": "Legion", "thief": "Kasumi", "assassin": "Thane",
        "professor": "Mordin", "mystic": "Samara", "veteran": "Zaeed"}


def squad_name(tag):
    short = tag.replace("hench_", "")
    return TAGS.get(short.lower()) or label(short).title()


def pick(names, index):
    return names[index] if 0 <= index < len(names) else f"unknown value {index}"


def label(ident):
    """"SFXGameContentDLC_X.SFXPower_AdrenalineRush" -> "Adrenaline Rush"."""
    text = ident.split(".")[-1]
    text = re.sub(r"^(SFX)?(HeavyWeapon|Power|WeaponMod|Weapon|Pawn_Player|Pawn|Inventory)_?", "", text) or text
    text = re.sub(r"_Player$", "", text)
    text = re.sub(r"(?<=[a-z])(?=[A-Z0-9])|(?<=[A-Z])(?=[A-Z][a-z])", " ", text.replace("_", " "))
    return " ".join(text.split())


def database():
    try:
        return json.loads(DB.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def names_of(groups):
    """Class path -> display name, from the weapon groups of the Mass Effect 3 database."""
    return {k.lower(): v.strip() for _, _, body in groups for k, v in body.get("variables", {}).items()}


def named(ident, names):
    return names.get(ident.lower()) or label(ident) if ident and ident != "None" else "none"


def plot_sections(plot, groups, level=2):
    """What the named plot flags say, one table per database group. Groups with nothing set are listed by name."""
    if not groups:
        return ["Plot flag names are not installed (run `tools/masseffect_db.py`), so only counts are shown.", ""]
    sections = {}
    for section, group, body in groups:
        rows = [(label_, "yes") for i, label_ in body.get("booleans", {}).items() if int(i) in plot["booleans"]]
        rows += [(label_, n(plot["integers"][int(i)])) for i, label_ in body.get("integers", {}).items()
                 if plot["integers"].get(int(i))]
        sections.setdefault(section, []).append((group, rows))
    L = []
    for section, entries in sections.items():
        L += ["#" * level + " " + section.replace("_", " ").capitalize(), ""]
        for group, rows in entries:
            if rows:
                L += (["#" * (level + 1) + " " + group, ""] if group else []) + table(["Flag or value", "State"], rows)
        empty = [group or section for group, rows in entries if not rows]
        if empty:
            L += ["Nothing set in: " + ", ".join(empty) + ".", ""]
    return L


def checklist(title, plot, entries, level=3):
    """Done and missing lists over {plot id: name}."""
    have = [name for i, name in entries.items() if int(i) in plot["booleans"]]
    missing = [name for i, name in entries.items() if int(i) not in plot["booleans"]]
    return ["#" * level + f" {title}: {len(have)} of {len(entries)}", "",
            *bullets([("Have", ", ".join(have) or "none"), ("Missing", ", ".join(missing) or "nothing")])]


def power_table(powers):
    return table(["Power", "Rank", "Upgrade picks as stored"],
                 [(label(p[0]), f"{p[1]:g}", " ".join(str(v) for v in p[2] if v) or "none") for p in powers])


def find(roots):
    out = []
    for p in files(roots, SUFFIXES):
        with open(p, "rb") as fh:
            if fh.read(4) == struct.pack("<I", 59):
                out.append(p)
    return out


def read(path):
    data = blob(path)
    if len(data) < 64 or data[:4] != struct.pack("<I", 59):
        raise SaveError("not a Mass Effect 3 career save (version 59, PC byte order)")
    s = Save(data[:-4], 4)
    s.string()  # debug name, empty in every sample
    m = {"path": str(path), "intact": crc(data[:-4]) == struct.unpack("<I", data[-4:])[0],
         "seconds": s.f32(), "disc": s.i32(), "level_name": s.string()}
    s.string()  # level name override
    m["difficulty"], m["ending"], m["saved"] = s.u8(), s.u32(), s.stamp()
    s.raw(24 + 4)  # position, facing, loading tip
    m["world"] = s.world()
    m["world"]["destructible objects"] = len(s.list(lambda: s.raw(18)))
    m["world"]["characters stored"] = len(s.list(lambda: s.raw(16)))

    p = m["player"] = {"female": s.bool(), "class": s.string()}
    s.bool(), s.bool(), s.bool()  # combat pawn, injured, casual clothes
    p["level"], p["xp"], p["first_name"] = s.i32(), s.f32(), s.string()
    s.i32()  # localised surname
    p["origin"], p["reputation"], p["talent_points"] = s.u8(), s.u8(), s.i32()
    p["mapped"] = [s.string() for _ in range(3)]
    p["custom_face"] = s.appearance()
    s.i32()  # emissive colour

    def power():
        name, rank, evolved = s.string(), s.f32(), [s.i32() for _ in range(6)]
        s.string(), s.i32()  # class name, wheel position
        return name, rank, evolved

    def weapon():
        name, used, total, current, last = s.string(), s.i32(), s.i32(), s.bool(), s.bool()
        ammo = s.string()
        s.string()  # which power or squad mate the ammo came from
        return name, used, total, current, ammo

    def mods():
        return s.string(), s.list(s.string)

    p["powers"] = s.list(power)
    p["war_assets"] = s.map(s.i32, s.i32)
    p["weapons"], p["mods"], p["loadout"] = s.list(weapon), s.list(mods), s.loadout()
    s.string(), s.string()  # primary and secondary weapon, repeated from the loadout
    s.list(s.i32)  # loadout weapon groups
    s.list(lambda: (s.string(), s.string()))  # hotkeys
    p["health"] = s.f32()
    for key in ("credits", "medigel", "eezo", "iridium", "palladium", "platinum", "probes"):
        p[key] = s.i32()
    p["fuel"], p["grenades"], p["face_code"] = s.f32(), s.i32(), s.string()
    s.raw(4 + 16)  # localised class name, character id

    def henchman():
        h = {"tag": s.string(), "powers": s.list(power), "level": s.i32(), "talent_points": s.i32(), "loadout": s.loadout()}
        s.string()
        h["mods"], h["grenades"], h["weapons"] = s.list(mods), s.i32(), s.list(weapon)
        return h

    m["squad"] = s.list(henchman)
    m["plot"] = {"booleans": s.bits(), "integers": s.map(s.i32, s.i32), "floats": s.map(s.i32, s.f32)}
    s.i32()
    m["quests"] = len(s.list(lambda: (s.i32(), s.bool(), s.i32(), s.list(s.i32))))
    s.list(s.i32)
    codex = s.list(lambda: s.list(lambda: (s.i32(), s.bool())))
    m["codex_pages"] = sum(map(len, codex))
    s.list(s.i32)
    s.vector_plot()  # the Mass Effect 1 table carried along
    m["variables"] = s.map(s.string, s.i32)
    m["planets"] = s.list(lambda: (s.i32(), s.bool(), len(s.list(lambda: s.raw(8))), s.bool()))
    m["systems"] = s.list(lambda: (s.i32(), s.f32(), s.bool()))
    m["dlcs"] = s.list(lambda: (s.i32(), s.string(), s.string()))
    m["treasures"] = s.list(lambda: (s.string(), s.i32(), s.i32(), s.list(s.string)))
    s.list(lambda: s.raw(16))  # used consoles
    s.u8()  # conversation auto reply setting
    s.list(lambda: (s.string(), s.raw(12), s.i32(), s.string(), s.u8()))  # objective markers
    s.i32()
    if not s.done():
        raise SaveError(f"{len(s.d) - s.p} bytes left over: the layout does not match this save")
    return m


def md(m, db=None):
    db = database() if db is None else db
    groups = db.get("me3", [])
    weapons = names_of(groups)
    p, plot = m["player"], m["plot"]
    flags = {i: v for _, _, body in groups for i, v in body.get("booleans", {}).items()}
    romances = sorted({v.replace("[Romanced] ", "") for i, v in flags.items() if v.startswith("[Romanced]") and int(i) in plot["booleans"]})
    L = [f"# {NAME}: {p['first_name']} Shepard, {base(m['path'])}", "", f"_Source: `{base(m['path'])}`_", "", "## At a glance", ""]
    L += bullets([
        ("Shepard", f"{p['first_name']}, {'female' if p['female'] else 'male'}, {pick(ORIGINS, p['origin'])}, {pick(REPUTATION, p['reputation'])}"),
        ("Class", label(p["class"]).replace("Player ", "").replace(" Non Combat", "")), ("Level", p["level"]), ("Experience", round(p["xp"])),
        ("Difficulty", pick(DIFFICULTY, m["difficulty"])), ("Time played", duration(m["seconds"])), ("Saved", m["saved"]),
        ("Ending state", pick(ENDINGS, m["ending"])), ("Location", m["level_name"]), ("Credits", p["credits"]),
        ("Medi-gel", p["medigel"]), ("Unspent talent points", p["talent_points"]), ("Squad members stored", len(m["squad"])),
        ("Romanced", ", ".join(romances) if groups else None), ("War asset entries", len(p["war_assets"])),
        ("Checksum", "matches" if m["intact"] else "DOES NOT match: the file was changed or damaged")])

    L += ["## Powers", ""] + power_table(p["powers"])
    L += ["## Weapons carried", ""]
    L += bullets([(slot, named(w, weapons)) for slot, w in zip(SLOTS, p["loadout"])])
    if p["weapons"]:  # empty aboard the Normandy
        L += table(["Weapon", "Ammo left", "In hand", "Ammo power"],
                   [(named(w[0], weapons), f"{max(w[2] - w[1], 0)} of {w[2]}", "yes" if w[3] else "",
                     label(w[4]) if w[4] not in ("", "None") else "") for w in p["weapons"]])
    L += ["## Weapon mods fitted", ""]
    L += table(["Weapon", "Mods"], [(named(w, weapons), ", ".join(named(x, weapons) for x in mods) or "none") for w, mods in p["mods"]])
    L += ["## Resources", ""]
    L += table(["Resource", "Amount"], [(k.capitalize(), p[k]) for k in ("credits", "medigel", "grenades", "eezo", "iridium", "palladium", "platinum", "probes", "fuel")])

    L += ["## Squad", ""]
    L += table(["Squad member", "Level", "Talent points", "Weapons equipped"],
               [(squad_name(h["tag"]), h["level"], h["talent_points"],
                 ", ".join(named(w, weapons) for w in h["loadout"] if w not in ("", "None")) or "none") for h in m["squad"]])
    for h in m["squad"]:
        L += [f"### {squad_name(h['tag'])}", ""] + power_table(h["powers"])

    weapon_groups = [(g, body) for s, g, body in groups if s == "weapons_powers"]
    if weapon_groups:
        L += ["## Weapons and powers unlocked", "", "New Game Plus upgrades are listed apart.", ""]
        for group, body in weapon_groups:
            names = body.get("booleans", {})
            L += checklist(group, plot, {i: v for i, v in names.items() if "(New Game Plus)" not in v})
            plus = [v.replace(" (New Game Plus)", "") for i, v in names.items() if "(New Game Plus)" in v and int(i) in plot["booleans"]]
            if plus:
                L += [f"New Game Plus: {', '.join(plus)}.", ""]
    intel = {i: v for s, _, body in groups if s == "intel" for i, v in body.get("booleans", {}).items()}
    if intel:
        L += ["## Upgrades and intel", ""]
        L += checklist("Purchased", plot, {i: v.replace(" (Purchased)", "") for i, v in intel.items() if "(Purchased)" in v})

    L += ["## Plot choices and progress", ""]
    L += plot_sections(plot, [g for g in groups if g[0] not in ("weapons_powers", "intel")], 3)

    L += ["## War assets", "", "Each entry is a war asset number and the strength stored for it. The save does not name them.", ""]
    L += bullets([("Entries", len(p["war_assets"])), ("Stored strengths added up", sum(p["war_assets"].values()))])
    L += table(["War asset number", "Stored strength"], sorted(p["war_assets"].items()))

    L += ["## Journal, codex and galaxy map", ""]
    L += bullets([("Journal entries", m["quests"]), ("Codex pages", m["codex_pages"]),
                  ("Planets on record", len(m["planets"])), ("Planets visited", sum(x[1] for x in m["planets"])),
                  ("Probes launched", sum(x[2] for x in m["planets"])),
                  ("Systems with Reapers present", sum(x[2] for x in m["systems"]))])
    L += ["## Pickups by level", ""]
    L += table(["Level", "Credits", "Experience", "Items"], [(a, b, c, ", ".join(label(x) for x in d) or "none") for a, b, c, d in m["treasures"]])
    L += ["## Downloadable content", ""] + table(["Name", "Internal name"], [(name, inner) for _, name, inner in m["dlcs"]])
    ranked = {k: v for k, v in m["variables"].items() if re.search(r"SFXWeapon(Mod)?_[^.]*$", k, re.I)}
    L += ["## Stored number for each weapon and mod", ""]
    L += table(["Weapon or mod", "Stored number"], sorted((named(k, weapons), v) for k, v in ranked.items()))
    L += ["## Other named game counters", ""] + table(["Name", "Value"], sorted((k, v) for k, v in m["variables"].items() if k not in ranked))
    L += ["## Other state", ""] + bullets([(k.capitalize(), v) for k, v in m["world"].items()]
                                          + [("Plot flags set", len(plot["booleans"])), ("Plot numbers stored", len(plot["integers"])),
                                             ("Custom face", p["custom_face"]), ("Face code", p["face_code"] or None)])
    L += ["Not decoded: war asset names, the meaning of each upgrade pick, unnamed plot flags, positions and scripted world switches.", ""]
    return L


def row(m):
    p = m["player"]
    run = os.path.basename(os.path.dirname(m["path"])) or p["first_name"]
    return run, {"Level": p["level"], "Time played (s)": int(m["seconds"]), "Credits": p["credits"],
                 "War asset entries": len(p["war_assets"]), "Plot flags set": len(m["plot"]["booleans"]),
                 "Squad members": len(m["squad"]), "Journal entries": m["quests"], "Location": m["level_name"]}


def seen(m):
    return {"Powers": [label(x[0]) for x in m["player"]["powers"] if x[1]], "Squad": [label(h["tag"].replace("hench_", "")).title() for h in m["squad"]],
            "Locations": [m["level_name"]]}
