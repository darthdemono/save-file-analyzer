"""Factorio save zips: header (version, scenario, mods), startup mod settings, every mod's saved script data
(script.dat) and, from the map data, play time, research, production, kill and build statistics and enemy evolution
(lib/factorio_map.py) and everything on the map: buildings, ore, enemies, chests, the character, power, pollution
and the graphs behind them (lib/factorio_entities.py). Layouts were worked out on real 2.0 saves. Prototype names come out of the save;
the game's English wording is used when db/factorio.json (tools/factorio_names.py, not committed) is there."""
import glob, json, os, re, struct, zipfile, zlib

from lib import factorio_entities, factorio_map
from lib.common import Cur, SaveError, bullets, duration, table, when, mtime

NAME = "Factorio"
SUFFIXES = (".zip",)
ROOTS = ("~/.factorio/saves", "/mnt/*/AppData/Roaming/Factorio/saves*", "/mnt/*/Backup/AppData/Roaming/Factorio/saves*",
         "/mnt/*/Games/Heroic/Prefixes/Factorio/drive_c/users/*/AppData/Roaming/Factorio/saves*")


class F(Cur):
    def count(self):
        v = self.u8()
        return self.u32() if v == 255 else v

    def short(self):
        v = self.u8()
        return self.u16() if v == 255 else v

    def string(self):
        return self.raw(self.count()).decode("utf-8", "replace")

    def version(self):
        return f"{self.short()}.{self.short()}.{self.short()}"


def lua(c, depth=0):
    t = c.u8()
    if t == 0:
        return None
    if t in (1, 2):
        return t == 2
    if t == 6:
        return f"same table as reference {c.u16()}"
    if t == 7:  # game object handle: class id, then a handle whose width depends on the class
        kind = c.u32()  # ponytail: widths seen in real saves (class 16 = 2 bytes, others 4); a new class shows as "could not decode"
        return f"game object class {kind} #{c.u16() if kind == 16 else c.u32()}"
    if t == 3:
        return c.u("d")
    if t == 4:
        return c.string()
    if t == 5 and depth < 40:
        out = {}
        for _ in range(c.count()):
            k = lua(c, depth + 1)
            out[k if isinstance(k, (str, float, bool)) else str(k)] = lua(c, depth + 1)
        return out
    raise SaveError(f"script value type {t}")


def tree(c, depth=0):
    """Factorio's PropertyTree (mod settings)."""
    t = c.u8()
    c.u8()
    if t == 0:
        return None
    if t == 1:
        return bool(c.u8())
    if t == 2:
        return c.u("d")
    if t == 3:
        return None if c.u8() else c.string()
    if t in (4, 5) and depth < 20:
        out = {}
        for i in range(c.u32()):
            key = None if c.u8() else c.string()
            out[key if key is not None else i] = tree(c, depth + 1)
        return out
    if t == 6:
        return c.u("q")
    if t == 7:
        return c.u("Q")
    raise SaveError(f"property type {t}")


def _member(z, root, name):
    try:
        d = z.read(f"{root}/{name}")
    except KeyError:
        return None
    return zlib.decompress(d) if d[:1] == b"x" else d


def _header(d):
    c = F(d)
    version = ".".join(str(c.u16()) for _ in range(3))
    c.raw(4)
    scenario = c.string()
    base_mod = c.string()
    difficulty, finished, won = c.u8(), c.u8(), c.u8()
    start = d.find(b"\x04base", c.p)
    if start < 0:
        raise SaveError("mod list not found in the header")
    c.p = start - 1
    mods = []
    for _ in range(c.u8()):
        name, ver = c.string(), c.version()
        crc = c.u32()
        mods.append((name, ver, f"{crc:08x}"))
    settings = {}
    for at in range(c.p, c.p + 64):
        if d[at : at + 2] == b"\x05\x00":
            try:
                settings = tree(F(d, at))
                if isinstance(settings, dict) and settings:
                    break
            except (SaveError, struct.error, UnicodeDecodeError):
                settings = {}
    return {"version": version, "scenario": scenario, "baseMod": base_mod, "difficulty": difficulty,
            "finished": bool(finished), "won": bool(won), "mods": mods, "settings": settings}


def _script(d):
    c = F(d)
    c.raw(9)
    out = {}
    for _ in range(c.u32()):
        mod = c.string()
        blob = F(c.raw(c.count()))
        if not blob.d:
            out[mod] = {"data": None, "bytes": 0}
            c.u8()
            continue
        c.u8()  # one flag byte follows each mod's block
        try:
            blob.raw(9)
            out[mod] = {"data": lua(blob), "bytes": len(blob.d), "unread": len(blob.d) - blob.p}
        except (SaveError, struct.error, TypeError) as e:
            out[mod] = {"data": None, "bytes": len(blob.d), "error": str(e)}
    return out


def _achievements(save):
    """Steam-emulator achievement file next to the Factorio folder, when there is one."""
    base = os.path.dirname(os.path.dirname(os.path.dirname(save)))
    for f in glob.glob(os.path.join(base, "GSE Saves", "427520", "achievements.json")):
        with open(f) as fh:
            return [(k, v.get("earned_time")) for k, v in json.load(fh).items() if v.get("earned")]
    return []


def _names_table():
    try:
        with open(os.path.join(os.path.dirname(__file__), "..", "db", "factorio.json"), encoding="utf-8") as fh:
            return json.load(fh)["names"]
    except OSError:
        return {}


NAMES = _names_table()


def label(name, *kinds):
    """The game's English name for a prototype; without one, its id spelled out."""
    for kind in kinds or ("item", "entity", "fluid", "equipment"):
        hit = NAMES.get(kind, {}).get(name)
        if hit:
            return hit
    level = re.fullmatch(r"(.+)-(\d+)", name)
    if level:
        return f"{label(level.group(1), *kinds)} {level.group(2)}"
    words = name.replace("WideChests_", "").replace("-", " ").replace("_", " ")
    return words[:1].upper() + words[1:]


def read(path):
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile as e:
        raise SaveError(str(e))
    with z:
        names = z.namelist()
        if not names or not any(n.endswith("/level-init.dat") for n in names):
            raise SaveError("not a Factorio save")
        root = names[0].split("/")[0]
        head = _header(_member(z, root, "level.dat0") or _member(z, root, "level-init.dat"))
        chunks = sorted((int(m.group(1)), n) for n in names if (m := re.fullmatch(re.escape(root) + r"/level\.dat(\d+)", n)))
        level = b"".join(zlib.decompress(z.read(n)) for _, n in chunks)
        script = _script(_member(z, root, "script.dat") or b"\0" * 13)
        description = _member(z, root, "description.json")
        head.update({
            "file": os.path.basename(path), "name": os.path.basename(path)[:-4], "saved": when(mtime(path)),
            "zipBytes": os.path.getsize(path), "mapDataBytes": len(level), "mapChunks": len(chunks),
            "description": json.loads(description) if description else None, "script": script,
            "map": factorio_map.decode(level), "achievements": _achievements(path),
        })
        head["live"] = factorio_entities.decode(level, head["map"])
    return head


def flatten(v, prefix=""):
    if isinstance(v, dict):
        if not v:
            yield prefix or "(root)", "empty"
        for k, x in v.items():
            key = int(k) if isinstance(k, float) and k.is_integer() else k
            yield from flatten(x, f"{prefix}.{key}" if prefix else str(key))
    else:
        yield prefix, v


# the built table's groups, by prototype type
GROUPS = (
    ("Logistics", ("transport-belt", "underground-belt", "splitter", "lane-splitter", "loader", "loader-1x1", "inserter",
                   "pipe", "pipe-to-ground", "pump", "storage-tank", "container", "logistic-container", "roboport",
                   "logistic-robot", "construction-robot", "lamp", "constant-combinator", "arithmetic-combinator",
                   "decider-combinator", "selector-combinator", "programmable-speaker", "display-panel")),
    ("Power", ("electric-pole", "solar-panel", "accumulator", "boiler", "generator", "burner-generator", "reactor",
               "heat-pipe", "fusion-generator", "fusion-reactor", "lightning-attractor", "power-switch")),
    ("Production", ("mining-drill", "furnace", "assembling-machine", "lab", "beacon", "offshore-pump", "rocket-silo",
                    "agricultural-tower", "asteroid-collector", "thruster")),
    ("Defence", ("wall", "gate", "ammo-turret", "electric-turret", "fluid-turret", "artillery-turret", "radar",
                 "land-mine")),
    ("Trains and vehicles", ("straight-rail", "curved-rail-a", "curved-rail-b", "half-diagonal-rail", "rail-ramp",
                             "rail-support", "rail-signal", "rail-chain-signal", "train-stop", "locomotive",
                             "cargo-wagon", "fluid-wagon", "artillery-wagon", "car", "spider-vehicle")),
)
ENEMIES = (("unit", "Biters and spitters"), ("unit-spawner", "Nests"), ("turret", "Worms"), ("spider-unit", "Pentapods"),
           ("segmented-unit", "Demolishers"))
SCENERY = ("tree", "simple-entity", "plant", "fish", "cliff")
NOT_BUILT = re.compile(r"crash-site-.*|item-on-ground|character(-corpse)?")


def _stat(m, key):
    return m["map"].get("statistics", {}).get(key) or {"gained": {}, "spent": {}}


def _of_kind(m, counts, kinds):
    types = m["map"].get("entityTypes", {})
    return {n: v for n, v in counts.items() if types.get(n) in kinds}


def _science(m):
    """Science packs that exist in this save, in the order the game unlocks them."""
    order = ["automation", "logistic", "military", "chemical", "production", "utility", "space", "metallurgic",
             "agricultural", "electromagnetic", "cryogenic", "promethium"]
    have = set(m["map"].get("items", []))
    return [f"{p}-science-pack" for p in order if f"{p}-science-pack" in have]


def figures(m):
    """The numbers both the summary and the history use."""
    mp = m["map"]
    techs = mp.get("research", {}).get("technologies", {})
    made, kills = _stat(m, "items")["gained"], _stat(m, "kills")
    out = {"ticks": mp.get("ticks"), "techs": len(techs), "researched": [n for n, t in techs.items() if t["levels"]],
           "extra": sum(t["levels"] - 1 for t in techs.values() if t["levels"] > 1),
           "packs": [p for p in _science(m) if made.get(p)], "packsMade": sum(made.get(p, 0) for p in _science(m)),
           "built": sum(_stat(m, "builds")["gained"].values()), "lost": sum(kills["spent"].values()),
           "evolution": next(iter(mp.get("evolution", {}).values()), None)}
    for kind, title in ENEMIES[:3]:
        out[kind] = sum(_of_kind(m, kills["gained"], (kind,)).values())
    return out


def _names(found, *kinds):
    """Sorted labels, numbered series folded: "Braking force 1-3"."""
    series = {}
    for text in sorted(label(n, *kinds) for n in found):
        m = re.fullmatch(r"(.+) (\d+)", text)
        base, level = (m.group(1), int(m.group(2))) if m else (text, None)
        series.setdefault(base, []).append(level)
    out = []
    for base, levels in series.items():
        numbered = sorted(x for x in levels if x is not None)
        if None in levels:
            out.append(base)
        if numbered:
            run = f"{numbered[0]}-{numbered[-1]}" if numbered == list(range(numbered[0], numbered[-1] + 1)) and len(numbered) > 1 else ", ".join(map(str, numbered))
            out.append(f"{base} {run}")
    return ", ".join(out) or "none"


def _world(m):
    return m.get("live", {}).get("world") or {}


def _chest_totals(m):
    out = {}
    for *_, held in _world(m).get("chests", []):
        for n, v in held.items():
            out[n] = out.get(n, 0) + v
    return out


def _enemies(m, *kinds):
    return sum(_of_kind(m, _world(m).get("enemies", {}), kinds).values())


def _joules(j):
    for unit, size in (("TJ", 1e12), ("GJ", 1e9), ("MJ", 1e6)):
        if j >= size:
            return f"{j / size:,.1f} {unit}"
    return f"{j:,.0f} J"


def _plural(count, word):
    return f"{count:,} {word}{'' if count == 1 else 's'}"


def _fold(title, lines):
    return ["<details>", f"<summary>{title}</summary>", "", *lines, "</details>", ""]


def _glance(m, f):
    mp = m["map"]
    research = mp.get("research", {})
    silo = any(n == "rocket-silo" for n in _stat(m, "builds")["gained"])
    current = research.get("current")
    rows = [("Play time on this map", f"{duration(f['ticks'] / 60)} ({f['ticks']:,} game ticks)" if f["ticks"] else None),
            ("Campaign", ("finished" if m["finished"] else "not finished") + (", won" if m["won"] else ""))]
    if f["techs"]:
        extra = f", plus {_plural(f['extra'], 'further level')} of endless research" if f["extra"] else ""
        rows += [("Research", f"{len(f['researched'])} of {f['techs']} technologies{extra}"),
                 ("Researching", f"{label(current, 'technology')} ({research['progress']:.0%})" if current else "nothing queued")]
    if _stat(m, "items")["gained"]:
        rows += [("Science packs", f"{len(f['packs'])} of {len(_science(m))} kinds made, {f['packsMade']:,} packs in all")]
    if f["built"]:
        rows += [("Rocket", "a rocket silo has been built" if silo else "no rocket silo has ever been built"),
                 ("Factory", f"{f['built']:,} things placed by you or your robots")]
    if _stat(m, "kills")["gained"]:
        rows += [("Enemies killed", f"{f['unit']:,} biters and spitters, {f['unit-spawner']:,} nests, {f['turret']:,} worms")]
        if _stat(m, "kills")["spent"].get("character"):
            rows += [("Deaths", _plural(_stat(m, "kills")["spent"]["character"], "time"))]
    if f["evolution"]:
        rows += [("Enemy evolution", f"{f['evolution'][0]:.1%}")]
    world, networks = _world(m), m.get("live", {}).get("power") or []
    if world:
        rows += [("Map generated", f"{world['chunks']:,} chunks of 32×32 tiles, {world['chunks'] * 1024 / 1e6:.1f} km²"),
                 ("Enemies on it now", f"{_enemies(m, 'unit'):,} biters and spitters, {_enemies(m, 'unit-spawner'):,} nests, {_enemies(m, 'turret'):,} worms")]
    if networks:
        rows += [("Electricity made", _joules(sum(sum(n["made"].values()) for n in networks)))]
    rows += [("Game version", m["version"]), ("Scenario", f"{m['baseMod']} / {m['scenario']}"),
             ("Map seed", str(mp["seed"]) if mp.get("seed") is not None else None), ("Saved (file time)", m["saved"]),
             ("Mods", len(m["mods"]))]
    return ["## At a glance", ""] + bullets(rows)


def _research_md(m, f):
    research = m["map"].get("research")
    if not research:
        return []
    techs = research["technologies"]
    L = [f"## Research: {len(f['researched'])} of {len(techs)}", ""]
    if research["current"]:
        L += [f"Now: **{label(research['current'], 'technology')}**, {research['progress']:.0%} done."
              + (f" Queue after it: {', '.join(label(n, 'technology') for n in research['queue'][1:])}." if research["queue"][1:] else ""), ""]
    endless = [(label(n, "technology"), t["levels"]) for n, t in techs.items() if t["levels"] > 1]
    if endless:
        L += table(["Endless research", "Levels finished"], endless)
    L += [f"### Researched ({len(f['researched'])})", "", _names(f["researched"], "technology"), ""]
    missing = [n for n, t in techs.items() if not t["levels"]]
    L += [f"### Not researched ({len(missing)})", "", _names(missing, "technology"), ""]
    return L


def _production_md(m, f):
    items, fluids = _stat(m, "items"), _stat(m, "fluids")
    if not items["gained"]:
        return []
    hours = f["ticks"] / 216000 if f["ticks"] else 0
    L = ["## Science", "", "Totals kept by the game since the map began. \"Used\" is mostly labs.", ""]
    L += table(["Pack", "Made", "Used", "Made per hour"],
               [(label(p), items["gained"].get(p, 0), items["spent"].get(p, 0),
                 round(items["gained"].get(p, 0) / hours) if hours else None) for p in _science(m)])
    row = lambda n, s: (label(n), s["gained"].get(n, 0), s["spent"].get(n, 0))
    order = sorted(set(items["gained"]) | set(items["spent"]), key=lambda n: (-items["gained"].get(n, 0), n))
    L += ["## Production", "", f"{len(items['gained'])} kinds of item made. The thirty largest:", ""]
    L += table(["Item", "Made", "Used"], [row(n, items) for n in order[:30]])
    if order[30:]:
        L += _fold(f"The other {len(order) - 30} items", table(["Item", "Made", "Used"], [row(n, items) for n in order[30:]]))
    if fluids["gained"]:
        L += ["## Fluids", ""] + table(["Fluid", "Made", "Used"], [
            (label(n, "fluid"), v, fluids["spent"].get(n, 0)) for n, v in sorted(fluids["gained"].items(), key=lambda x: -x[1])])
    return L


def _built_md(m):
    builds, lost = _stat(m, "builds"), _stat(m, "kills")["spent"]
    if not builds["gained"]:
        return []
    types = m["map"].get("entityTypes", {})
    standing = _world(m).get("standing", {})
    names = [n for n in set(builds["gained"]) | set(builds["spent"]) | set(lost) | set(standing) if types.get(n) not in SCENERY and not NOT_BUILT.fullmatch(n)]
    L = ["## What you built", "",
         "Placed and picked up are the game's own counters (by hand or by robot); destroyed counts your things that "
         "something killed. They are running totals, not what stands now: upgrades change one thing into another, "
         "so more can be picked up than was ever placed."
         + (" Standing now is counted on the map itself." if standing else ""), ""]
    used = set()
    for title, kinds in (*GROUPS, ("Other", None)):
        chosen = [n for n in names if (types.get(n) in kinds if kinds else n not in used)]
        used.update(chosen)
        rows = [(label(n, "entity", "item"), builds["gained"].get(n, 0), builds["spent"].get(n, 0), lost.get(n, 0),
                 standing.get(n, 0) if standing else None) for n in chosen]
        rows.sort(key=lambda r: (-r[1], r[0]))
        if not rows:
            continue
        section = table(["Thing", "Placed", "Picked up", "Destroyed", "Standing now"], rows)
        L += _fold(f"Other ({len(rows)})", section) if not kinds else [f"### {title}", "", *section]
    return L


def _combat_md(m, f):
    kills = _stat(m, "kills")
    if not kills["gained"] and not f["evolution"]:
        return []
    L = ["## Enemies", ""]
    types = m["map"].get("entityTypes", {})
    rows = [(title, label(n, "entity"), v) for kind, title in ENEMIES
            for n, v in sorted(_of_kind(m, kills["gained"], (kind,)).items(), key=lambda x: -x[1])]
    L += table(["Group", "Enemy", "Killed"], rows)
    if f["evolution"]:
        total, pollution, _, time, _, spawners = f["evolution"]
        parts = pollution + time + spawners
        L += [f"Evolution stands at **{total:.1%}**." + (
            f" Of what drove it: pollution {pollution / parts:.0%}, time {time / parts:.0%}, nests destroyed "
            f"{spawners / parts:.0%}." if parts else ""), ""]
    scenery = _of_kind(m, {**_stat(m, "builds")["spent"]}, SCENERY)
    for n, v in _of_kind(m, kills["gained"], SCENERY).items():
        scenery[n] = scenery.get(n, 0) + v
    if scenery:
        trees = sum(v for n, v in scenery.items() if types.get(n) == "tree")
        rocks = sum(v for n, v in scenery.items() if types.get(n) == "simple-entity")
        L += [f"Cleared from the landscape, mined or destroyed: {trees:,} trees and {rocks:,} rocks.", ""]
    return L


def _place(x, y):
    """Map coordinates in words: x grows to the east, y to the south, the start is 0, 0."""
    side = [f"{abs(v):,} {a if v > 0 else b}" for v, a, b in ((x, "east", "west"), (y, "south", "north")) if v]
    return ", ".join(side) or "at the start"


def _timeline_md(m):
    """The game's own graphs, cut into equal stretches of play."""
    live, ticks = m.get("live", {}), m["map"].get("ticks")
    graphs = live.get("graphs") or {}
    if not ticks:
        return []
    items, kills = graphs.get("items"), graphs.get("kills")
    pick = lambda g, names: (g["width"], [g["graph"][n] for n in names if n in g["graph"]]) if g else None
    enemies = _of_kind(m, kills["graph"], [k for k, _ in ENEMIES]) if kills else ()
    networks, cloud = live.get("power") or [], live.get("pollution")
    lines = [("Iron plates", pick(items, ["iron-plate"])), ("Copper plates", pick(items, ["copper-plate"])),
             ("Steel", pick(items, ["steel-plate"])), ("Green circuits", pick(items, ["electronic-circuit"])),
             ("Science packs", pick(items, _science(m))),
             ("Average power (MW)", (networks[0]["width"], [s for n in networks for s in n["graph"].values()]) if networks else None),
             ("Pollution", pick(cloud, list(cloud["graph"])) if cloud else None), ("Enemies killed", pick(kills, enemies))]
    lines = [(title, *got) for title, got in lines if got and got[1]]
    if not lines:
        return []
    width = max(w for _, w, _ in lines)
    step = next((h for h in (0.5, 1, 2, 5, 10, 20, 50, 100) if h * 216000 % width == 0 and ticks / h / 216000 <= 20), 200) * 216000
    rows = []
    for k in range(int(ticks // step) + 1):
        cells = []
        for title, w, series in lines:
            total, last = 0, ticks // w  # the running sample is the last one, all series end together
            for s in series:
                first = last - len(s) + 1
                total += sum(v for i, v in enumerate(s, first) if k * step <= i * w < (k + 1) * step)
            seconds = (min(ticks, (k + 1) * step) - k * step) / 60
            cells.append(round(total / seconds / 1e6, 1) if "MW" in title and seconds else round(total))
        rows.append((f"{k * step / 216000:g} to {min(ticks, (k + 1) * step) / 216000:.4g}", *cells))
    return ["## Through the game", "", "Made in each stretch of play, from the graphs the game itself keeps.", "",
            *table(["Hours", *(title for title, *_ in lines)], rows)]


def _power_md(m):
    networks = m.get("live", {}).get("power") or []
    if not networks:
        return []
    L = ["## Electricity", "", f"{_plural(len(networks), 'network')} in the save. Totals since the map began.", ""]
    for i, net in enumerate(networks, 1):
        made, used = sum(net["made"].values()), sum(net["used"].values())
        if len(networks) > 1:
            L += [f"### Network {i}", ""]
        for title, part, total in (("Made by", net["made"], made), ("Used by", net["used"], used)):
            L += table([title, "Energy", "Share"], [(label(n, "entity"), _joules(v), f"{v / total:.1%}")
                                                    for n, v in sorted(part.items(), key=lambda x: -x[1]) if v])
    return L


def _pollution_md(m):
    live, world = m.get("live", {}), _world(m)
    cloud, air = live.get("pollution"), world.get("cloud")
    if not cloud:
        return []
    made, absorbed = cloud["made"], cloud["absorbed"]
    natural = {"tile-proxy": "The ground and water", "tree-proxy": "Trees", "tree-dying-proxy": "Trees, while being harmed by it"}
    L = ["## Pollution", ""]
    if air:
        L += [f"{air['total']:,.0f} units hang over {air['chunks']:,} chunks right now; the worst chunk "
              f"({_place(*air['worst'][1:])}) holds {air['worst'][0]:,.0f}.", ""]
    L += table(["Made by", "Units", "Share"], [(label(n, "entity"), round(v), f"{v / sum(made.values()):.1%}")
                                               for n, v in sorted(made.items(), key=lambda x: -x[1])])
    L += table(["Absorbed by", "Units"], [(natural.get(n) or label(n, "entity"), round(v)) for n, v in sorted(absorbed.items(), key=lambda x: -x[1])])
    return L


def _map_md(m):
    world = _world(m)
    if not world:
        return []
    L = ["## On the map", "", f"{world['chunks']:,} chunks have been generated. Places are in tiles from the map's centre.", ""]
    if world["badChunks"]:
        L += [f"**{_plural(world['badChunks'], 'chunk')} could not be read to the end**, so counts below may be a little low.", ""]
    def patches(name, found):
        near = min(found, key=lambda p: p[2] ** 2 + p[3] ** 2)
        return (label(name, "entity"), sum(p[0] for p in found), len(found), f"{found[0][0]:,} ({_place(*found[0][2:])})",
                f"{near[0]:,} ({_place(*near[2:])})")
    L += ["### Ore left in the ground", ""] + table(["Ore", "Left", "Patches", "Largest patch", "Nearest to the centre"],
                                                    [patches(n, p) for n, p in sorted(world["ore"].items())])
    for name, found in world["wells"].items():
        near = min(found, key=lambda p: p[2] ** 2 + p[3] ** 2)
        L += [f"{label(name, 'entity')}: {_plural(len(found), 'well')}, the nearest to the centre {_place(*near[2:])}.", ""]
    if world["enemies"]:
        L += ["### Enemies alive", ""]
        L += table(["Group", "Enemy", "Alive"], [(title, label(n, "entity"), v) for kind, title in ENEMIES for n, v in
                                                 sorted(_of_kind(m, world["enemies"], (kind,)).items(), key=lambda x: -x[1])])
        homes = world["characters"][:1] or [{"x": 0, "y": 0}]
        if world["nests"]:
            far = lambda p, c: ((p[0] - c["x"]) ** 2 + (p[1] - c["y"]) ** 2) ** 0.5
            near = min(world["nests"], key=lambda p: far(p, homes[0]))
            L += [f"The nest nearest to {'the character' if world['characters'] else 'the centre'} is {far(near, homes[0]):,.0f} tiles away ({_place(*near)}).", ""]
    if world["ghosts"]:
        named = lambda n: "Floor tiles" if n == "tile-ghost" else label(n, "entity", "item")
        L += ["### Planned, not built yet", ""] + table(["Ghost of", "Count"], [(named(n), v) for n, v in sorted(world["ghosts"].items(), key=lambda x: -x[1])])
    return L


def _belongings_md(m):
    world = _world(m)
    L = []
    items = lambda held: ", ".join(f"{label(n)} × {v:,}" for n, v in sorted(held.items(), key=lambda x: -x[1])) or "empty"
    if world.get("characters"):
        L += ["## Character", ""]
        for c in world["characters"]:
            main = c.get("main")
            L += bullets([("Standing at", _place(c["x"], c["y"])), ("Armour", label(c["armor"]) if c.get("armor") else None),
                          ("In its grid", ", ".join(f"{label(n, 'equipment')} × {v}" for n, v in sorted(c.get("grid", {}).items())) or None),
                          ("Weapons", items(c["guns"]) if "guns" in c else None), ("Ammunition", items(c["ammo"]) if "ammo" in c else None),
                          ("Inventory", f"{main['read']} of {main['slots']} slots read" + ("" if main["read"] == main["slots"] else
                           "; the rest sit behind a blueprint or planner, which is not decoded") if main else None)])
            if main:
                L += _fold(f"Carried ({len(main['items'])} kinds of item)", table(["Item", "Count"], [(label(n), v) for n, v in sorted(main["items"].items(), key=lambda x: -x[1])]))
    if world.get("vehicles"):
        L += ["## Vehicles", ""] + table(["Vehicle", "Where", "Trunk"], [
            (label(v["name"], "entity"), _place(v["x"], v["y"]), items(v["trunk"]) if v["trunk"] is not None else "not read") for v in world["vehicles"]])
    held = _chest_totals(m)
    if held:
        order = sorted(held.items(), key=lambda x: (-x[1], x[0]))
        L += ["## In storage", "", f"{sum(held.values()):,} items of {len(held)} kinds in {_plural(len(world['chests']), 'chest')}."
              + (f" {_plural(world['chestsUnread'], 'more chest')} could not be read, because of an item with contents of its own." if world["chestsUnread"] else ""), ""]
        L += table(["Item", "In chests"], [(label(n), v) for n, v in order[:20]])
        if order[20:]:
            L += _fold(f"The other {len(order) - 20} kinds", table(["Item", "In chests"], [(label(n), v) for n, v in order[20:]]))
    return L


def _counters_md(m):
    c = m.get("live", {}).get("counters") or {}
    if "byRobots" not in c and "handCrafted" not in c:
        return []
    L = ["## Achievement counters", "", "The map keeps these itself. Which achievements were earned is stored by Steam, not in the save.", ""]
    rows = []
    if "byRobots" in c:
        done = c["byRobots"] > c["byHand"]
        rows += [("You are doing it right", f"{c['byRobots']:,} things built by robots, {c['byHand']:,} by hand"
                  + (": robots are ahead, so the count has stopped" if done else ""))]
    if "handCrafted" in c:
        rows += [("Lazy bastard", f"{c['handCrafted']:,} items crafted by hand" if c["handCrafted"] <= 111 else "out of reach on this map: more than the 111 items allowed were crafted by hand")]
    return L + bullets(rows)


def _goal(goal):
    kind, name, quantity = goal.get("type", ""), goal.get("name", ""), int(goal.get("quantity", 1))
    if kind == "kill":
        return f"Kill {quantity:,} × {label(name, 'entity')}"
    if kind == "technology":
        return f"Research {label(name, 'technology')}"
    verb = "Use" if "consum" in kind else "Make"
    quality = f" ({goal['quality']})" if goal.get("quality", "normal") != "normal" else ""
    return f"{verb} {quantity:,} × {label(name, 'fluid') if 'fluid' in kind else label(name)}{quality}"


def _milestones(m):
    """(reached with tick, not yet reached) from the Milestones mod, for the player force."""
    data = (m["script"].get("mod-Milestones") or {}).get("data") or {}
    force = (data.get("forces") or {}).get("player") or {}
    goals = lambda key: [g for g in (force.get(key) or {}).values() if isinstance(g, dict) and g.get("name")]
    done = sorted(goals("complete_milestones"), key=lambda g: g.get("completion_tick", 0))
    return done, [g for g in goals("incomplete_milestones") if not g.get("hidden")]


def _milestones_md(m):
    done, todo = _milestones(m)
    done = [g for g in done if not g.get("hidden")]
    if not done and not todo:
        return []
    L = [f"## Milestones: {len(done)} of {len(done) + len(todo)}", "", "Kept by the Milestones mod, with the play time each was reached.", ""]
    L += table(["Milestone", "Reached after"], [(_goal(g), duration(g.get("completion_tick", 0) / 60)) for g in done])
    groups = {}
    for g in sorted(todo, key=lambda g: g.get("sort_index", 0)):
        groups.setdefault(g.get("group", "Other"), []).append(_goal(g))
    L += ["### Not yet reached", ""] + [f"- **{k}:** {'; '.join(v)}" for k, v in groups.items()] + [""]
    return L


def _setup_md(m):
    L = ["## Mods and settings", "", f"{len(m['mods'])} mods, counting the game's own.", ""]
    L += _fold("Mod list", table(["Mod", "Version"], [(n, v) for n, v, _ in m["mods"]]))
    if m["settings"]:
        L += _fold(f"Startup settings ({len(m['settings'])})", table(["Setting", "Value"], [
            (k, ", ".join(f"{a}={b}" for a, b in flatten(v["value"])) if isinstance(v.get("value"), dict) else v.get("value"))
            if isinstance(v, dict) else (k, v) for k, v in m["settings"].items()]))
    L += _fold("Saved script data by mod", table(["Mod", "Bytes", "State"], [
        (k, v.get("bytes", 0), "could not decode: " + v["error"] if v.get("error") else "decoded") for k, v in m["script"].items()]))
    return L


def md(m):
    mp, f = m["map"], figures(m)
    L = [f"# Factorio save: {m['name']}", "", f"_Source: `{m['file']}`_", ""]
    L += _glance(m, f)
    for part, why in {**mp.get("errors", {}), **m.get("live", {}).get("errors", {})}.items():
        L += [f"**Could not read the {part}** from this save's map data: {why}.", ""]
    L += _research_md(m, f) + _milestones_md(m) + _timeline_md(m) + _production_md(m, f)
    L += _power_md(m) + _pollution_md(m) + _built_md(m) + _map_md(m) + _combat_md(m, f) + _belongings_md(m) + _counters_md(m)
    if m["achievements"]:
        L += [f"## Achievements earned ({len(m['achievements'])}, from the Steam emulator's file)", ""]
        L += table(["Achievement", "Earned"], [(a, when(t)) for a, t in sorted(m["achievements"], key=lambda x: x[1] or 0)])
    L += _setup_md(m)
    L += ["## Not decoded", "", "What is inside machines, belts, tanks and trains, settings of single buildings, blueprints, and items that carry "
          "contents of their own are not read. Everything was worked out on version 2.0.76 maps with only Nauvis; figures "
          "for other planets and platforms would be missing."
          + (f" This save holds {mp['statistics']['unread']} further statistic blocks that are not counted."
             if mp.get("statistics", {}).get("unread") else ""), ""]
    return L


def row(m):
    f, made = figures(m), _stat(m, "items")["gained"]
    seed = m["map"].get("seed")
    return f"Map {seed}" if seed is not None else "All saves in the folder", {
        "Play time (h)": round(f["ticks"] / 216000, 2) if f["ticks"] else None,
        "Research finished": len(f["researched"]) + f["extra"], "Science packs made": f["packsMade"],
        "Evolution (%)": round(f["evolution"][0] * 100, 1) if f["evolution"] else None,
        "Biters and worms killed": f["unit"] + f["turret"], "Things placed": f["built"], "Iron plates": made.get("iron-plate", 0),
        "Nests destroyed": f["unit-spawner"], "Own losses": f["lost"],
        "Chunks generated": _world(m).get("chunks"), "Nests on the map": _enemies(m, "unit-spawner") if _world(m) else None,
        "Electricity made (GJ)": round(sum(sum(n["made"].values()) for n in m.get("live", {}).get("power") or []) / 1e9, 1) or None,
        "Items in chests": sum(_chest_totals(m).values()) if _world(m) else None, "Mods": len(m["mods"])}


def seen(m):
    types = m["map"].get("entityTypes", {})
    return {"Research": [label(n, "technology") for n in figures(m)["researched"]],
            "Milestone": [_goal(g) for g in _milestones(m)[0] if not g.get("hidden")],
            "Science pack": [label(p) for p in figures(m)["packs"]],
            "Building": [label(n, "entity", "item") for n in _stat(m, "builds")["gained"]
                         if types.get(n) not in SCENERY and not NOT_BUILT.fullmatch(n)],
            "Enemy killed": [label(n, "entity") for n in _of_kind(m, _stat(m, "kills")["gained"], [k for k, _ in ENEMIES])],
            "Mod": [f"{n} {v}" for n, v, _ in m["mods"]]}
