"""Minecraft Java worlds: level.dat, every player, statistics, advancements and the contents of the region files.
Handles the classic layout (playerdata/, stats/) and the 2025+ one (players/..., data/minecraft/*.dat).
A world is identified by its level.dat path."""
import datetime, glob, hashlib, os
from collections import Counter
from pathlib import Path

from lib.common import SaveError, duration, mtime
from lib.minecraft_chunks import scan
from lib.minecraft_md import md
from lib.minecraft_player import MODES, advancements, load_json, load_nbt, player, short, stats

NAME = "Minecraft"
_LAUNCHERS = ("~/.var/app/org.freesmlauncher.FreesmLauncher/data/FreesmLauncher", "~/.var/app/org.prismlauncher.PrismLauncher/data/PrismLauncher",
              "~/.local/share/FreesmLauncher", "~/.local/share/PrismLauncher", "~/.local/share/multimc")
ROOTS = ("~/.minecraft/saves", "/mnt/*/AppData/Roaming/.minecraft/saves", "/mnt/*/Backup/AppData/Roaming/.minecraft/saves",
         *[f"{l}/instances/*/{m}/saves" for l in _LAUNCHERS for m in ("minecraft", ".minecraft")])
DIFFICULTIES = ("Peaceful", "Easy", "Normal", "Hard")
BROKEN = (SaveError, OSError, EOFError, ValueError)


def FOLDER_SAVE(path):
    return os.path.isfile(os.path.join(path, "level.dat"))


def find(roots):
    seen, out = set(), []
    for pat in roots:
        for root in glob.glob(os.path.expanduser(pat)):
            if os.path.isfile(root):
                hits = [root] if os.path.basename(root) == "level.dat" else []
            else:
                hits = [h for depth in ("", "*", "*/*") for h in glob.glob(os.path.join(glob.escape(root), depth, "level.dat"))]
            for hit in hits:
                with open(hit, "rb") as fh:
                    key = (os.path.basename(os.path.dirname(hit)), hashlib.sha1(fh.read()).hexdigest())
                if key not in seen:
                    seen.add(key)
                    out.append(hit)
    return sorted(out, key=mtime)


def latest(files):
    return files


def _files(world, *parts):
    return sorted(glob.glob(os.path.join(glob.escape(str(world)), *parts)))


def _players(world, names):
    out = []
    base = world / "players" if (world / "players").is_dir() else world
    for f in _files(world, "playerdata", "*.dat") or _files(world, "players", "data", "*.dat"):
        uuid = Path(f).stem
        try:
            p = player(load_nbt(f), uuid, names)
        except BROKEN:
            continue
        p["stats"] = stats(base / "stats" / f"{uuid}.json")
        p["advancements"] = advancements(base / "advancements" / f"{uuid}.json")
        out.append(p)
    return out


def _region_chunks(world):
    chunks, size = Counter(), 0
    for d, _, files in os.walk(world):
        for f in files:
            full = os.path.join(d, f)
            size += os.path.getsize(full)
            if f.endswith(".mca") and os.path.basename(d) == "region":
                with open(full, "rb") as fh:
                    head = fh.read(4096)
                chunks[os.path.relpath(d, world)] += sum(1 for i in range(0, len(head), 4) if head[i : i + 4] != bytes(4))
    return dict(chunks), size


def read(path):
    if os.path.isdir(path):
        path = os.path.join(path, "level.dat")
    world = Path(path).parent
    try:
        root = load_nbt(path)
        data = root["Data"]
    except (OSError, KeyError, EOFError, ValueError) as e:
        raise SaveError(f"unreadable level.dat: {e}")
    extra = {}
    for f in _files(world, "data", "minecraft", "*.dat") + _files(world, "data", "scoreboard.dat"):
        try:
            extra[Path(f).stem] = load_nbt(f).get("data", {})
        except BROKEN:
            pass
    names = {}
    for parent in list(world.parents)[:4]:
        cache = load_json(parent / "usercache.json")
        if cache:
            names = {e.get("uuid"): e.get("name") for e in cache}
            break
    players = _players(world, names)
    if not players and data.get("Player"):
        players = [dict(player(data["Player"], "level.dat", names), stats={}, advancements=[])]
    seed = data.get("WorldGenSettings", {}).get("seed", extra.get("world_gen_settings", {}).get("seed", data.get("RandomSeed")))
    difficulty = data.get("difficulty_settings", {}).get("difficulty", data.get("Difficulty", 2))
    spawn = data.get("spawn", {}).get("pos") or [data.get(k) for k in ("SpawnX", "SpawnY", "SpawnZ")]
    packs = data.get("DataPacks", {})
    w = dict(name=data.get("LevelName", world.name), folder=str(world), players=players)
    w["instance"] = world.parents[2].name if world.parent.name == "saves" and len(world.parents) > 2 else ""
    w.update(version=data.get("Version", {}).get("Name"), dataVersion=data.get("DataVersion"), seed=None if seed is None else str(seed),
             mode=MODES[data.get("GameType", 0) % 4], cheats=bool(data.get("allowCommands")),
             difficulty=DIFFICULTIES[difficulty] if isinstance(difficulty, int) else short(difficulty).title(),
             hardcore=bool(data.get("hardcore", data.get("difficulty_settings", {}).get("hardcore"))),
             days=data.get("Time", 0) // 24000, worldSeconds=data.get("Time", 0) / 20,
             lastPlayed=datetime.datetime.fromtimestamp(data.get("LastPlayed", 0) / 1000).strftime("%d-%m-%Y %H:%M"),
             spawn=", ".join(str(x) for x in spawn if x is not None), brands=data.get("ServerBrands", []))
    w["mods"] = [(m.get("ModId"), m.get("ModVersion")) for m in root.get("fml", {}).get("LoadingModList", [])]
    w["datapacks"] = [short(p) for p in packs.get("Enabled", [])]
    w["disabledPacks"] = [short(p) for p in packs.get("Disabled", [])]
    w["gamerules"] = {short(k): v for k, v in (data.get("GameRules") or extra.get("game_rules", {})).items()}
    w["dragon"] = data.get("DragonFight") or {}
    w["scores"] = [(s.get("Name"), s.get("Objective"), s.get("Score")) for s in extra.get("scoreboard", {}).get("PlayerScores", [])]
    w["modData"] = sorted((f.name, f.stat().st_size) for f in (world / "data").glob("*") if f.is_file())
    w["chunks"], w["bytes"] = _region_chunks(world)
    w["dimensions"], w["skippedChunks"] = scan(world)
    return w


def _total(m, category, key=None):
    return sum(sum(p["stats"].get(category, {}).values()) if key is None else p["stats"].get(category, {}).get(key, 0) for p in m["players"])


def row(m):
    seconds = (_total(m, "custom", "play_time") + _total(m, "custom", "play_one_minute")) / 20
    cols = {"In-game days": m["days"], "Play time": duration(seconds), "Players": len(m["players"]), "Chunks": sum(m["chunks"].values()),
            "Advancements": sum(len(p["advancements"]) for p in m["players"]), "Deaths": _total(m, "custom", "deaths"),
            "Mob kills": _total(m, "custom", "mob_kills"), "Highest XP level": max((p["xpLevel"] for p in m["players"]), default=0)}
    return f"{m['name']} ({m['instance'] or m['folder']})", cols


def seen(m):
    return {"Advancement": [a for p in m["players"] for a, _ in p["advancements"]]}
