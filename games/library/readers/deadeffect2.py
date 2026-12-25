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


def parts(text):
    return [p for p in str(text or "").split(";") if p]


def items(inv):
    for slot, content in (inv.get("Slots") or {}).items():
        for item in (content.get("Items") or {}).values():
            upgrades = item.get("MaxUpgrades") or {}
            yield (words(slot), item.get("DescriptionGuid"), words(item.get("ItemType", "")), item.get("Level"), item.get("BonusLevel"),
                   item.get("Quality"), item.get("Count"), item.get("AmmoCount"), item.get("MaxUpgrade"),
                   ", ".join(f"{k} {item[k]}" for k in ("PowerLev", "HpLev", "StaminaLev") if k in item),
                   ", ".join(f"{k} {v}" for k, v in upgrades.items()), ", ".join(parts(item.get("Upgrades"))))


def md(m):
    who, inv = m["CharacterAbilities"], m["CharacterInventory"]
    other = stats(m).get("Other") or {}
    L = [f"# {NAME}: {m.get('Character', '?')}", "", "## At a glance", ""]
    L += bullets([("Character", m.get("Character")), ("Saved", saved(m)), ("Level", who.get("CharacterLevel")),
                  ("Level before the last one", who.get("CharacterLastLevel")), ("Experience", who.get("Experience")),
                  ("Upgrade points", who.get("UpgradePoints")), ("Unlock points", who.get("UnlockPoints")),
                  ("Times reskilled", who.get("ReskillCount")), ("Play time", duration(int(float(other.get("PlayTime") or 0)))),
                  ("Credits", inv.get("Credits")), ("Crystals", inv.get("Crystals")),
                  ("Daily check lock", (m.get("TimeLocks") or {}).get("DailyCheckLock"))])
    missions = [(k, v.get("Status"), v.get("Finished"), v.get("HiScore")) for k, v in (m.get("MissionInfoStatus") or {}).items()]
    L += ["## Missions", ""] + table(["Mission", "Status", "Times finished", "High score"], missions)
    quests = [(name, q.get("CurrentPhase"), ", ".join(str(t.get("Count")) for t in q.get("Tasks") or []))
              for name, q in ((m.get("SideQuests") or {}).get("Started") or {}).items()]
    L += ["## Side quests started", ""] + table(["Quest", "Phase (from 0)", "Task counts"], quests)
    L += ["## Inventory", ""] + table(["Slot", "Item", "Kind", "Level", "Bonus level", "Quality", "Count", "Ammunition",
                                      "Upgrade limit", "Stat levels", "Upgrades bought", "Upgrades fitted"], list(items(inv)))
    abilities = who.get("Abilities") or {}
    L += ["## Abilities", ""] + bullets([("Equipped", ", ".join(who.get("Equipped") or []))])
    L += table(["Ability", "Unlocked", "Levels"],
               [(k, "yes" if v.get("Unlocked") == "True" else "no",
                 ", ".join(f"{a.removeprefix(k) or 'Level'} {b}" for a, b in (v.get("Levels") or {}).items())) for k, v in abilities.items()])
    for mode, c in (m.get("Custom") or {}).items():
        L += [f"## Campaign: {mode}", ""]
        L += bullets([("Difficulty", c.get("Difficulty")), ("Daily time modifier", c.get("DailyTimeModifier")),
                      ("Data tablets found", ", ".join(parts(c.get("FoundTablets")))),
                      ("Weapons looked at in the shop", ", ".join(parts(c.get("WeaponShopExamined")))),
                      ("Tutorials seen", ", ".join(words(t.removeprefix("Tutorial_")) for t in parts(c.get("UsedTutorials"))))])
    talks = [(who_, len(parts(t)), ", ".join(parts(t))) for who_, t in (m.get("npc") or {}).items()]
    L += ["## Conversations", ""] + table(["Person", "Entries", "Recorded entries"], talks)
    for group, values in stats(m).items():
        L += [f"## Statistics: {group}", ""] + table(["Figure", "Value"], [(k, v) for k, v in values.items() if v not in ("0", "")])
        zero = [k for k, v in values.items() if v in ("0", "")]
        if zero:
            L += ["Zero: " + ", ".join(zero) + ".", ""]
    return L


def row(m):
    shooting = stats(m).get("Shooting") or {}
    other = stats(m).get("Other") or {}
    return f"{m.get('Character', '?')}", {"Level": int(m["CharacterAbilities"].get("CharacterLevel") or 0),
                                          "Play minutes": int(float(other.get("PlayTime") or 0)) // 60,
                                          "Kills": int(shooting.get("EnemiesKilled") or 0), "Head shots": int(shooting.get("HeadShots") or 0),
                                          "Credits": int(m["CharacterInventory"].get("Credits") or 0)}


def seen(m):
    modes = (m.get("Custom") or {}).values()
    return {"Missions": list(m.get("MissionInfoStatus") or {}), "Items": [row_[1] for row_ in items(m["CharacterInventory"])],
            "Data tablets": [t for c in modes for t in parts(c.get("FoundTablets"))]}
