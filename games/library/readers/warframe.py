"""Warframe: EE.cfg, the engine settings and key bindings. Mastery, gear and missions are kept on the game's servers.

Account sections and anything that looks like a login are left out."""
import re

from lib.common import SaveError, blob, bullets, table

NAME = "Warframe"
SUFFIXES = ("EE.cfg",)
_TAIL = "AppData/Local/Warframe"
ROOTS = (f"~/Games/Heroic/Prefixes/Warframe/drive_c/users/steamuser/{_TAIL}", f"/mnt/*/Backup/{_TAIL}")
PRIVATE = re.compile(r"account|email|mail|token|password|login|nonce|session|server", re.I)


def read(path):
    sections, current, action, keys, depth = {}, None, None, [], 0
    for line in blob(path).decode("utf-8", "replace").splitlines():
        text = line.strip()
        if text.startswith("[") and text.endswith("]"):
            current = None if PRIVATE.search(text) else text.strip("[]").split(",")[0]
            continue
        if current is None:
            continue
        if text.endswith("={"):
            action, keys, depth = text[:-2], [], 1
        elif action:
            depth += text.startswith("{") - text.startswith("}")
            if text.startswith("key="):
                keys.append(text[4:].removeprefix("EN_"))
            if depth == 0:
                sections.setdefault(current, {"values": [], "binds": []})["binds"].append((action, ", ".join(keys)))
                action = None
        elif "=" in text:
            k, v = text.split("=", 1)
            if not PRIVATE.search(k) and "@" not in v:
                sections.setdefault(current, {"values": [], "binds": []})["values"].append((k, v))
    if not sections:
        raise SaveError("not a Warframe settings file")
    return {"sections": sections}


def md(m):
    s = m["sections"]
    flat = {k: v for body in s.values() for k, v in body["values"]}
    L = [f"# {NAME}: settings", "", "## At a glance", ""]
    L += bullets([("Actions with key bindings", sum(len(b["binds"]) for b in s.values())), ("Settings stored", len(flat)),
                  ("Resolution", f"{flat['Graphics.Width']} x {flat['Graphics.Height']}" if "Graphics.Width" in flat and "Graphics.Height" in flat else None)])
    L += ["Mastery rank, Warframes, weapons, mods and mission progress are kept on the game's servers and are not in any local file.", ""]
    for name, body in s.items():
        L += [f"## {name}", ""]
        if body["values"]:
            L += table(["Setting", "Value"], body["values"])
        if body["binds"]:
            L += table(["Action", "Keys"], body["binds"])
    return L


def row(m):
    return "Settings", {"Bindings": sum(len(b["binds"]) for b in m["sections"].values())}


def seen(m):
    return {}
