"""Crossout: user_config.xml and user_bindings.xml. Vehicles and progress are on the game's servers; login.cache is never read."""
import os
import xml.etree.ElementTree as ET

from lib.common import SaveError, blob, bullets, table

NAME = "Crossout"
SUFFIXES = ("user_config.xml",)
_TAIL = "Documents/My Games/Crossout"
ROOTS = (f"~/{_TAIL}", f"/mnt/*/Backup/{_TAIL}", f"/mnt/*/{_TAIL}")


def read(path):
    root = ET.fromstring(blob(path).decode("utf-8-sig"))
    if root.tag != "UserConfig":
        raise SaveError("not a Crossout config")
    cvars = [(e.tag, e.get("val")) for node in root.iter("CVars") for e in node]
    bindings = os.path.join(os.path.dirname(str(path)), "user_bindings.xml")
    binds = []
    if os.path.isfile(bindings):
        binds = [(e.tag, ", ".join(f"{k}={v}" for k, v in e.attrib.items())) for e in ET.fromstring(blob(bindings).decode("utf-8-sig")).iter() if e.attrib]
    return {"cvars": cvars, "binds": binds}


def md(m):
    c = dict(m["cvars"])
    L = [f"# {NAME}: settings", "", "## At a glance", ""]
    L += bullets([("Settings stored", len(m["cvars"])), ("Render scale", c.get("MainView.RenderScale")), ("DLSS mode", c.get("MainView.DLSS.Mode")),
                  ("Shadow map resolution", c.get("MainView.ShadowMapResolution")), ("Brightness / contrast / saturation",
                  " / ".join(filter(None, (c.get(f"MainView.{k}") for k in ("Brightness", "Contrast", "Saturation"))))),
                  ("Changed key bindings", len(m["binds"]))])
    L += ["Vehicles, parts, resources and levels are kept on the game's servers, so there is no progress to report.", ""]
    for group in dict.fromkeys(k.split(".")[0] if "." in k else "Other" for k, _ in m["cvars"]):
        rows = [(k, v) for k, v in m["cvars"] if (k.split(".")[0] if "." in k else "Other") == group]
        L += [f"## {group}", ""] + table(["Setting", "Value"], rows)
    if m["binds"]:
        L += ["## Key bindings", ""] + table(["Action", "Binding"], m["binds"])
    return L


def row(m):
    return "Settings", {"Settings stored": len(m["cvars"])}


def seen(m):
    return {}
