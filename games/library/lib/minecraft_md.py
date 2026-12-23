"""Markdown rendering for the Minecraft reader."""
from lib.common import bullets, duration, table

CATEGORIES = (("killed", "Creatures killed"), ("killed_by", "Killed by"), ("mined", "Blocks mined"), ("crafted", "Items crafted"),
              ("used", "Items used or placed"), ("broken", "Tools broken"), ("picked_up", "Items picked up"), ("dropped", "Items dropped"))


def words(key):
    """Game id as words: minecraft:diamond_sword -> Diamond sword. Other values pass through."""
    if not isinstance(key, str):
        return key
    s = key.split(":")[-1].split(".")[-1].replace("_", " ")
    return s[:1].upper() + s[1:]


def wcol(rows, *idx):
    return [tuple(words(v) if j in idx else v for j, v in enumerate(r)) for r in rows]


def _custom(stats):
    """Readable totals from the custom category: ticks to time, centimetres to km, damage in hearts."""
    out = []
    for k, v in sorted(stats.get("custom", {}).items()):
        if k in ("play_time", "play_one_minute", "total_world_time", "time_since_death", "time_since_rest", "sneak_time"):
            out.append((k, duration(v / 20)))
        elif k.endswith("_one_cm"):
            out.append((k[:-7] + " distance", f"{v / 100000:,.2f} km"))
        elif k.startswith("damage_"):
            out.append((k + " (hearts)", v / 20))
        else:
            out.append((k, v))
    return out


def _player(p):
    stats = p["stats"]
    L = [f"## Player: {p['name']}", ""]
    L += bullets([("Position", p["position"]), ("Dimension", p["dimension"]), ("Game mode", p["mode"]), ("Health", p["health"]),
                  ("Food", p["food"]), ("Saturation", p["saturation"]), ("XP level", p["xpLevel"]), ("Total XP", p["xpTotal"]),
                  ("Score", p["score"]), ("Recipes unlocked", p["recipes"]), ("Seen the credits", p["seenCredits"]),
                  ("Respawn point", p["respawn"]), ("Last death", p["lastDeath"])])
    if p["effects"]:
        L += ["### Active effects", ""] + table(["Effect", "Level", "Seconds"], p["effects"])
    L += ["### Attributes", ""] + table(["Attribute", "Base"], wcol(p["attributes"], 0))
    L += [f"### Items ({len(p['items'])} stacks)", ""]
    L += table(["Where", "Slot", "Item", "Count", "Details"], wcol(p["items"], 2))
    if stats.get("custom"):
        L += ["### Lifetime statistics", ""] + table(["Statistic", "Value"], wcol(_custom(stats), 0))
    for category, label in CATEGORIES:
        values = stats.get(category)
        if values:
            L += [f"### {label}: {len(values)} kinds, {sum(values.values()):,} in total", ""]
            L += table(["Name", "Count"], wcol(sorted(values.items(), key=lambda kv: (-kv[1], kv[0])), 0))
    return L + [f"### Advancements completed ({len(p['advancements'])})", ""] + table(["Advancement", "Completed"], p["advancements"])


def glance(m):
    def total(key):
        return sum(p["stats"].get("custom", {}).get(key, 0) for p in m["players"])

    seconds = (total("play_time") + total("play_one_minute")) / 20
    return ["## At a glance", ""] + bullets([
        ("Players", ", ".join(p["name"] for p in m["players"])), ("Play time, all players", duration(seconds)),
        ("In-game days", m["days"]), ("Chunks generated", sum(m["chunks"].values())),
        ("Advancements completed", sum(len(p["advancements"]) for p in m["players"])), ("Deaths", total("deaths")),
        ("Mob kills", total("mob_kills")), ("Highest XP level", max((p["xpLevel"] for p in m["players"]), default=None))])


def md(m):
    L = [f"# Minecraft world: {m['name']}" + (f" ({m['instance']})" if m["instance"] else ""), "", f"_Source: `{m['folder']}`_", ""]
    L += glance(m) + ["## World", ""]
    L += bullets([("Version", m["version"]), ("Data version", m["dataVersion"] and str(m["dataVersion"])), ("Seed", m["seed"]),
                  ("Game mode", m["mode"]), ("Difficulty", m["difficulty"]), ("Hardcore", m["hardcore"]), ("Cheats", m["cheats"]),
                  ("In-game days", m["days"]), ("World running time", duration(m["worldSeconds"])), ("Last played", m["lastPlayed"]),
                  ("World spawn", m["spawn"]), ("Loader", ", ".join(m["brands"])), ("Folder size", f"{m['bytes']:,} bytes"),
                  ("Data packs", ", ".join(m["datapacks"])), ("Disabled data packs", ", ".join(m["disabledPacks"]))])
    L += ["## Explored chunks", ""] + table(["Region folder", "Chunks generated"], sorted(m["chunks"].items()))
    if m["dragon"]:
        L += ["## Ender Dragon", ""] + bullets([(k, len(v) if isinstance(v, list) else v) for k, v in m["dragon"].items()])
    for p in m["players"]:
        L += _player(p)
    if m["gamerules"]:
        L += ["## Game rules", ""] + table(["Rule", "Value"], wcol(sorted(m["gamerules"].items()), 0))
    if m["mods"]:
        L += [f"## Mods ({len(m['mods'])})", ""] + table(["Mod", "Version"], m["mods"])
    if m["scores"]:
        L += ["## Scoreboard", ""] + table(["Name", "Objective", "Score"], m["scores"])
    if m["modData"]:
        L += ["## World data files", ""] + table(["File", "Bytes"], m["modData"])
    return L + ["## Not decoded", "", "Chunk contents (blocks, containers, entities) and mod-specific world data files are not read; "
                "region files are only counted.", ""]
