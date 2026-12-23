"""Phasmophobia (SaveFile.txt)."""
import os, re

from lib.common import SaveError, bullets, duration, mtime, n, table, when
from lib.common import find as files
from lib.es3 import entries, text

NAME = "Phasmophobia"
SUFFIXES = ("SaveFile.txt",)
TAIL = "pfx/drive_c/users/steamuser/AppData/LocalLow/Kinetic Games/Phasmophobia"
ROOTS = ("~/Games/SteamLibrary/steamapps/compatdata/739630/" + TAIL,
         "~/.steam/steam/steamapps/compatdata/739630/" + TAIL,
         "~/Games/Heroic/Prefixes/Phasmophobia/drive_c/users/steamuser/AppData/LocalLow/Kinetic Games/Phasmophobia",
         "~/Games/Heroic/Prefixes/default/*/" + TAIL)
PASSWORD = b"t36gref9u84y7f43g"  # the game's Easy Save password, shared by community save editors
ITEMS = ("EMFReader,Flashlight,GhostWritingBook,SpiritBox,Thermometer,UVLight,VideoCamera,Crucifix,Firelight,HeadGear,"
         "Igniter,Repellent,MotionSensor,ParabolicMicrophone,PhotoCamera,Salt,SanityMedication,SoundSensor,Tripod,"
         "DOTSProjector,SoundRecorder").split(",")
OVERVIEW = (("Level", "Level"), ("Level after last contract", "NewLevel"), ("Prestige", "Prestige"),
            ("Prestige number", "PrestigeIndex"), ("Experience", "Experience"), ("Total experience", "myTotalExp"),
            ("Money", "PlayersMoney"), ("Last ghost", "GhostType"), ("Reward multiplier", "RewardMultiplier"),
            ("Save version", "SaveVersion"))
STATS = ("totalHuntTime,amountOfGhostHunts,ghostsIdentifiedAmount,ghostsMisidentifiedAmount,diedAmount,revivedAmount,"
         "objectivesCompleted,moneyEarned,moneySpent,itemsBought,itemsLost,photosTaken,videosTaken,soundsTaken,"
         "amountOfGhostEvents,amountOfGhostInteractions,abilitiesUsed,ghostsRepelled,amountOfCursedHuntsTriggered,"
         "amountOfCursedPossessionsUsed,amountOfBonesCollected,phrasesRecognized,sanityLost,sanityGained,"
         "distanceTravelled,ghostDistanceTravelled,timeSpentInvestigating,timeSpentInTruck,timeSpentInGhostsRoom,"
         "timeSpentBeingChased,timeSpentInLight,timeSpentInDark,timeInFavouriteRoom,roomChanged,doorsMoved,"
         "lightsSwitched,fuseboxToggles,objectsUsed,OuijasFound,MirrorsFound,VoodoosFound,MusicBoxesFound,"
         "SummoningCirclesUsed,MonkeyPawFound").split(",")
TIMES = {"totalHuntTime", "timeSpentInvestigating", "timeSpentInTruck", "timeSpentInGhostsRoom", "timeSpentBeingChased",
         "timeSpentInLight", "timeSpentInDark", "timeInFavouriteRoom"}
PRIVATE = re.compile(r"(recent|blocked)Player")


def words(key):
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", key.replace("_", " ")).strip()
    return spaced[:1].upper() + spaced[1:]


def find(roots):
    return files(roots, SUFFIXES)


def read(path):
    values = entries(text(path, PASSWORD))
    if "SaveVersion" not in values:
        raise SaveError("no Phasmophobia data in this file")
    return {"path": str(path), "values": values}


def md(m):
    v = m["values"]
    used = {k for _, k in OVERVIEW} | set(STATS) | {"mostCommonGhosts", "ghostKills", "playedMaps"}
    L = [f"# {NAME}: profile", "", "## At a glance", ""]
    L += bullets([("Folder", os.path.dirname(m["path"])), ("File time", when(mtime(m["path"])))])
    L += bullets([(label, v.get(key)) for label, key in OVERVIEW])
    L += ["## Career statistics", ""]
    L += table(["Figure", "Value"], [(words(k), duration(v[k]) if k in TIMES else v[k]) for k in STATS if k in v])
    seen_g, kills = v.get("mostCommonGhosts") or {}, v.get("ghostKills") or {}
    L += ["## Ghosts", ""]
    L += table(["Ghost", "Times met", "Times it killed you"],
               [(words(g), seen_g.get(g, 0), kills.get(g, 0)) for g in sorted(set(seen_g) | set(kills))])
    L += ["## Contracts by map", "", "Maps are numbered as the game stores them.", ""]
    L += table(["Map number", "Times played"], sorted((v.get("playedMaps") or {}).items(), key=lambda r: -r[1]))
    rows = []
    for item in ITEMS:
        keys = [k for k in v if re.fullmatch(rf"{item}(-?\d*(Inventory|Tier|Amount)|Tier(One|Two|Three)Unlock(ed|Owned)|\d)", k)]
        used.update(keys)
        if keys:
            rows.append((words(item), v.get(f"{item}Inventory"), v.get(f"{item}Tier"),
                         sum(bool(v.get(f"{item}Tier{t}Unlocked")) for t in ("One", "Two", "Three"))))
    L += ["## Equipment", ""] + table(["Item", "Owned", "Selected tier", "Tiers unlocked"], rows)
    loadouts = []
    for i in range(3):
        keys = {item: v.get(f"{item}{i}Amount") for item in ITEMS}
        if any(keys.values()):
            loadouts.append((i + 1, v.get(f"Loadout{i}Name"), ", ".join(f"{words(a)} x{b}" for a, b in keys.items() if b)))
    L += ["## Loadouts", ""] + table(["Number", "Name", "Contents"], loadouts)
    groups = (("Achievement counters", r"ACH_.*"), ("Challenges and tasks", r".*(Progression|Completed|Received|Recieved|Variant|Seed)|daily.*|weekly.*"),
              ("Seasonal events", r".*(Complete|Seen)\d*"), ("Collectibles found", r"(Bone\d+|Tarot.*|Recipe.*|Found.*)"))
    for title, pattern in groups:
        keys = [k for k in v if k not in used and re.fullmatch(pattern, k)]
        used.update(keys)
        L += [f"## {title}", ""] + table(["Entry", "Value"], [(words(k), v[k]) for k in sorted(keys)])
    rest = [(k, v[k]) for k in sorted(v) if k not in used and not PRIVATE.match(k) and isinstance(v[k], (bool, int, float, str))]
    L += ["## Every other setting and value", ""] + table(["Key", "Value"], rest)
    L += ["## Not listed", "", "Outfit and colour records, and the names and ids of other players.",
          f"Players met recently: {n(len(re.findall(r'[^\[\],]+', str(v.get('recentPlayerNames') or ''))))}.", ""]
    return L


def row(m):
    v = m["values"]
    launcher = "Heroic" if "/Heroic/" in m["path"] else "Steam"
    return launcher, {"Level": v.get("Level"), "Prestige": v.get("Prestige"), "Money": v.get("PlayersMoney"),
                      "Experience": v.get("Experience"), "Identified": v.get("ghostsIdentifiedAmount"),
                      "Misidentified": v.get("ghostsMisidentifiedAmount"), "Deaths": v.get("diedAmount")}


def seen(m):
    return {"Ghosts": [words(g) for g in m["values"].get("mostCommonGhosts") or {}]}


def latest(files):
    """Newest save of each launcher's game copy."""
    return list({"Heroic" if "/Heroic/" in f else "Steam": f for f in files}.values())
