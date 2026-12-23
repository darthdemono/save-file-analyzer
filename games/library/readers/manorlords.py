"""Manor Lords: the settings save (rtsSettings.sav) and any save game next to it."""
import os

from lib.common import SaveError, blob, bullets, table
from lib.gvas import Gvas, flatten

NAME = "Manor Lords"
SUFFIXES = (".sav",)
_TAIL = "AppData/Local/ManorLords/Saved/SaveGames"
ROOTS = (f"~/Games/Heroic/Prefixes/Manor Lords/drive_c/users/*/{_TAIL}", f"/mnt/*/Backup/{_TAIL}", f"/mnt/*/{_TAIL}")


def read(path):
    g = Gvas(blob(path))
    values = list(flatten(g.properties()))
    if not values:
        raise SaveError("no properties could be read")
    return {"file": os.path.basename(path), "engine": g.engine, "class": g.class_name.split("/")[-1], "values": values}


def md(m):
    L = [f"# Manor Lords: {m['file']}", "", f"_Source: `{m['file']}`_", "", "## At a glance", ""]
    L += bullets([("Unreal Engine", m["engine"]), ("Save class", m["class"]), ("Values stored", len(m["values"]))])
    if m["file"].lower() == "rtssettings.sav":
        L += ["This is the settings file. No game (town) save exists in the folders searched, so there is no settlement, "
              "population or resource data to report.", ""]
    return L + ["## Every stored value", ""] + table(["Name", "Value"], m["values"])


def row(m):
    return m["file"], {"Engine": m["engine"], "Values stored": len(m["values"])}


def seen(m):
    return {}
