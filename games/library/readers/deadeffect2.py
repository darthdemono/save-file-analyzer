"""Dead Effect 2: UTF-16 JSON, as copied from Play Games cloud saves (cloudsave_0, cloudsave_1)."""
import json

from lib.common import SaveError, blob, bullets, duration, table
from lib.common import find as files

NAME = "Dead Effect 2"
SUFFIXES = (".bin",)
ROOTS = ("/mnt/*/Backup/Android/play-cloud/Dead Effect 2",)


def find(roots):
    return [f for f in files(roots, SUFFIXES) if blob(f)[:2] == b"{\0" and "GameState".encode("utf-16-le") in blob(f)[:64]]


def words(key):
    return key.replace("_", " ").strip()


def read(path):
    try:
        save = json.loads(blob(path).decode("utf-16"))["GameState"]
    except (ValueError, KeyError, TypeError) as e:
        raise SaveError(f"not a Dead Effect 2 save: {e!r}")
    if "CharacterAbilities" not in save or "CharacterInventory" not in save:
        raise SaveError("not a Dead Effect 2 save: no character")
    return save


def latest(paths):
    """The newest save of each character."""
    out = {}
    for path in paths:  # oldest first
        try:
            out[read(path).get("Character")] = path
        except SaveError:
            continue
    if not out:
        raise SaveError("no readable character")
    return list(out.values())


def stats(m):
    return m.get("GlobalGameStatistic") or {}


def saved(m):
    t = m.get("SaveTime") or {}
    try:
        return f"{int(t['Day']):02d}-{int(t['Month']):02d}-{t['Year']} {int(t['Hour']):02d}:{int(t['Minute']):02d}"
    except (KeyError, ValueError):
        return None


def md(m):
    who, inv = m["CharacterAbilities"], m["CharacterInventory"]
    other = stats(m).get("Other") or {}
    L = [f"# {NAME}: {m.get('Character', '?')}", "", "## At a glance", ""]
    L += bullets([("Character", m.get("Character")), ("Saved", saved(m)), ("Level", who.get("CharacterLevel")),
                  ("Experience", who.get("Experience")), ("Play time", duration(int(float(other.get("PlayTime") or 0)))),
                  ("Credits", inv.get("Credits")), ("Crystals", inv.get("Crystals"))])
    missions = [(k, v.get("Status"), v.get("HiScore")) for k, v in (m.get("MissionInfoStatus") or {}).items()]
    L += ["## Missions", ""] + table(["Mission", "Status", "High score"], missions)
    items = []
    for slot, content in (inv.get("Slots") or {}).items():
        for item in (content.get("Items") or {}).values():
            items.append((words(slot), item.get("DescriptionGuid"), item.get("Level")))
    L += ["## Inventory", ""] + table(["Slot", "Item", "Level"], items)
    have = [k for k, v in (who.get("Abilities") or {}).items() if v.get("Unlocked") == "True"]
    L += ["## Abilities unlocked", "", ", ".join(have) or "none", ""]
    for group, values in stats(m).items():
        L += [f"## Statistics: {group}", ""] + table(["Figure", "Value"], [(k, v) for k, v in values.items() if v not in ("0", "")])
    return L


def row(m):
    shooting = stats(m).get("Shooting") or {}
    other = stats(m).get("Other") or {}
    return f"{m.get('Character', '?')}", {"Level": int(m["CharacterAbilities"].get("CharacterLevel") or 0),
                                          "Play minutes": int(float(other.get("PlayTime") or 0)) // 60,
                                          "Kills": int(shooting.get("EnemiesKilled") or 0), "Head shots": int(shooting.get("HeadShots") or 0),
                                          "Credits": int(m["CharacterInventory"].get("Credits") or 0)}


def seen(m):
    return {"Missions": list(m.get("MissionInfoStatus") or {})}
