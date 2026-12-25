"""Plague Inc.: the Android preferences as JSON, as copied from Play Games cloud saves."""
import json
from datetime import datetime

from lib.common import SaveError, blob, bullets, table
from lib.common import find as files

NAME = "Plague Inc."
SUFFIXES = (".bin",)
ROOTS = ("/mnt/*/Backup/Android/play-cloud/Plague Inc.",)


def find(roots):
    return [f for f in files(roots, SUFFIXES) if b'"speedrun_' in blob(f)]


def words(key):
    return key.replace("_", " ").replace("-", " ").strip().capitalize()


def number(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def read(path):
    try:
        save = json.loads(blob(path))
    except ValueError as e:
        raise SaveError(f"not a Plague Inc. save: {e}")
    if not isinstance(save, dict) or not any(k.startswith("speedrun_") for k in save):
        raise SaveError("not a Plague Inc. save")
    return save


def md(m):
    stamp = number(m.get("customScenarioEpoche"))
    on = sorted(words(k[8:]) for k, v in m.items() if k.startswith("enabled_") and number(v))
    off = sorted(words(k[8:]) for k, v in m.items() if k.startswith("enabled_") and not number(v))
    L = [f"# {NAME}", "", "## At a glance", ""]
    L += bullets([("Modifiers switched on", len(on)), ("Modifiers known to the save", len(on) + len(off)),
                  ("Custom scenario time stamp", datetime.fromtimestamp(stamp).strftime("%d-%m-%Y") if stamp else None)])
    runs = sorted((words(k[9:]), v) for k, v in m.items() if k.startswith("speedrun_"))
    L += ["## Speed runs", "", "The save's own figure for each disease.", ""] + table(["Disease", "Value"], runs)
    other = sorted((words(k), v) for k, v in {k.replace("-", "_"): v for k, v in m.items()}.items() if not k.startswith(("enabled_", "speedrun_", "nosync", "sound", "music")))
    L += ["## Other entries", ""] + table(["Entry", "Value"], other)
    if on:
        L += ["## Modifiers on", "", ", ".join(on), ""]
    return L


def row(m):
    return "Progress", {words(k): number(v) for k, v in m.items() if k.startswith("speedrun_")}


def seen(m):
    return {}
