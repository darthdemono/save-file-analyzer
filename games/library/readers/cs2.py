"""Counter-Strike 2: the account's convar and key files. Rank, matches and items are kept by Valve, not on disk."""
import os, re

from lib.common import SaveError, blob, bullets, table

NAME = "Counter-Strike 2"
SUFFIXES = ("cs2_user_convars.vcfg",)
_TAIL = "userdata/*/730/remote"
ROOTS = (f"~/.local/share/Steam/{_TAIL}", f"~/Games/SteamLibrary/{_TAIL}", f"/mnt/*/Backup/Steam/{_TAIL}")
PAIR = re.compile(r'^\s*"([^"]+)"\s+"([^"]*)"', re.M)
GROUPS = (("Crosshair", ("cl_crosshair", "crosshair", "cl_grenadecrosshair", "cl_fixedcrosshair", "cl_ironsight")),
          ("Mouse and aim", ("sensitivity", "m_", "zoom_sensitivity")), ("Viewmodel", ("viewmodel_", "cl_prefer_lefthanded")),
          ("Buying and inventory", ("cl_buy", "cl_inventory", "cl_use_opens", "cl_showloadout")), ("Controller", ("joy_",)))


def read(path):
    convars = dict(PAIR.findall(blob(path).decode("utf-8", "replace")))
    if not convars:
        raise SaveError("not a CS2 convar file")
    keys = os.path.join(os.path.dirname(str(path)), "cs2_user_keys.vcfg")
    binds = PAIR.findall(blob(keys).decode("utf-8", "replace")) if os.path.isfile(keys) else []
    local = os.path.join(os.path.dirname(str(path)), "..", "local", "cfg", "cs2_machine_convars.vcfg")
    machine = PAIR.findall(blob(local).decode("utf-8", "replace")) if os.path.isfile(local) else []
    return {"convars": convars, "binds": binds, "machine": machine}


def md(m):
    c = m["convars"]
    L = [f"# {NAME}: settings", "", "## At a glance", ""]
    L += bullets([("Player name", c.get("name")), ("Mouse sensitivity", c.get("sensitivity")), ("Zoom sensitivity ratio", c.get("zoom_sensitivity_ratio")),
                  ("Crosshair style / size / gap", " / ".join(filter(None, (c.get(f"cl_crosshair{k}") for k in ("style", "size", "gap"))))),
                  ("Viewmodel field of view", c.get("viewmodel_fov")), ("Changed key bindings", len(m["binds"]))])
    L += ["Rank, match history and inventory are kept on Valve's servers, so there is no progress to report.", ""]
    done = set()
    for title, prefixes in GROUPS:
        rows = [(k, v) for k, v in sorted(c.items()) if k.startswith(prefixes)]
        done.update(k for k, _ in rows)
        L += [f"## {title}", ""] + table(["Setting", "Value"], rows)
    L += ["## Other settings", ""] + table(["Setting", "Value"], [(k, v) for k, v in sorted(c.items()) if k not in done])
    L += ["## This computer's settings", ""] + table(["Setting", "Value"], sorted(m["machine"]))
    L += ["## Key bindings", ""] + table(["Key", "Action"], m["binds"])
    return L


def row(m):
    return "Settings", {"Sensitivity": float(m["convars"].get("sensitivity") or 0)}


def seen(m):
    return {}
