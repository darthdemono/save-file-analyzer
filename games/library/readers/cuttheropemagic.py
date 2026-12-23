"""Cut the Rope: Magic: a Java TreeMap of preferences, as copied from Play Games cloud saves."""
import re
from collections import defaultdict

from lib import javaser
from lib.common import SaveError, blob, bullets, table
from lib.common import find as files

NAME = "Cut the Rope: Magic"
SUFFIXES = (".bin",)
ROOTS = ("/mnt/*/Backup/Android/play-cloud/Cut the Rope_ Magic",)


def find(roots):
    return [f for f in files(roots, SUFFIXES) if b"COMMON_TOTAL_GAMES" in blob(f)]


def read(path):
    save = javaser.load(blob(path))
    if not isinstance(save, dict) or "COMMON_TOTAL_GAMES" not in save:
        raise SaveError("not a Cut the Rope: Magic save")
    return save


def boxes(m):
    out = defaultdict(dict)
    for key, value in m.items():
        if hit := re.fullmatch(r"PREFS_LEVEL_STATUS__(\d+)_(\d+)", key):
            out[int(hit[1])][int(hit[2])] = value
    return out


def md(m):
    levels = boxes(m)
    done = sum(1 for box in levels.values() for v in box.values() if v)
    L = [f"# {NAME}", "", "## At a glance", ""]
    L += bullets([("First version", m.get("COMMON_START_VERSION")), ("First day", m.get("COMMON_COHORT_DAY")),
                  ("Games played", m.get("COMMON_TOTAL_GAMES")), ("Levels with progress", done),
                  ("Last level pack", m.get("COMMON_LAST_LEVEL_PACK")), ("Stardust used", m.get("COMMON_STARDUST_USED")),
                  ("Hints used", m.get("COMMON_HINTS_USED_ANALYTICS"))])
    L += ["## Levels by box", "", "A level counts when the save holds a non-zero status for it; what the status bits mean is not verified.", ""]
    L += table(["Box", "Levels with progress", "Levels"], [(i, sum(1 for v in box.values() if v), len(box)) for i, box in sorted(levels.items())])
    done_packs = [(k.rsplit(".ac", 1)[-1].removesuffix("Completed"), f"{v:g}%") for k, v in m.items() if k.startswith("PREFS_ACHIEVEMENT__") and v]
    L += ["## Achievements", ""] + table(["Achievement", "Progress"], done_packs)
    L += ["## Other entries", ""] + table(["Entry", "Value"], sorted((k[7:], v) for k, v in m.items() if k.startswith("COMMON_") and v not in ("", None)))
    return L


def row(m):
    return "Progress", {"Games played": m.get("COMMON_TOTAL_GAMES"),
                        "Levels with progress": sum(1 for box in boxes(m).values() for v in box.values() if v)}


def seen(m):
    return {}
