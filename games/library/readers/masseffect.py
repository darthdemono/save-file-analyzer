"""Mass Effect Legendary Edition, Mass Effect 1 local profile (GamerProfile.pcsav)."""
import os, struct

from lib.common import SaveError, blob, bullets, find as files, mtime, table, when

NAME = "Mass Effect Legendary Edition"
SUFFIXES = (".pcsav",)
ROOTS = ("/mnt/*/Backup/Documents/BioWare/Mass Effect Legendary Edition/Save",
         "/mnt/*/Documents/BioWare/Mass Effect Legendary Edition/Save",
         "~/Documents/BioWare/Mass Effect Legendary Edition/Save",
         "~/Games/Heroic/Prefixes/default/*/pfx/drive_c/users/steamuser/Documents/BioWare/Mass Effect Legendary Edition/Save")


def find(roots):
    return [p for p in files(roots, SUFFIXES) if os.path.basename(p) == "GamerProfile.pcsav"]


def read(path):
    d = blob(path)
    u = lambda p: struct.unpack_from("<I", d, p)[0]
    if len(d) < 16 or u(0) != 50 or 8 + 8 * u(4) > len(d):
        raise SaveError("not a Mass Effect 1 (Legendary Edition) profile")
    unlocked = u(4)
    p = 8 + 8 * unlocked + 8
    count = u(p)
    p += 4
    if p + 12 * count > len(d):
        raise SaveError("profile is cut short")
    slots = [struct.unpack_from("<III", d, p + 12 * i) for i in range(count)]
    p = d.find(b"LiftUses") - 4
    if p < 8:
        raise SaveError("profile has no power use counters")
    counters = []
    for _ in range(u(p - 4)):
        size = u(p)
        name = d[p + 4 : p + 3 + size].decode("ascii")
        done, goal, slot = struct.unpack_from("<III", d, p + 4 + size)
        counters.append((name, done, goal, slot))
        p += 4 + size + 20
    rest = [u(i) for i in range(p, len(d) - 4, 4)]
    return {"path": str(path), "version": u(0), "unlocked": unlocked, "slots": slots, "counters": counters, "rest": rest}


def md(m):
    L = [f"# {NAME}: Mass Effect 1 profile", "", "## At a glance", ""]
    done = sum(c[1] >= c[2] for c in m["counters"])
    L += bullets([("Tracked actions completed", f"{done} of {len(m['counters'])}"), ("Unlocked entries listed", m["unlocked"]),
                  ("File", m["path"]), ("File time", when(mtime(m["path"]))), ("Profile version", m["version"])])
    L += ["Only the launcher profile is on disk. There is no career save, so there is no Shepard, squad or mission data.", ""]
    L += ["## Tracked actions", ""]
    L += table(["Counter", "Done", "Goal", "Achievement slot"], m["counters"])
    L += ["## Achievement slots", ""]
    L += table(["Slot", "Stored id", "Goal"], [(slot, key or "none", goal) for key, slot, goal in m["slots"]])
    L += ["## Remaining values", "", "Settings and further tables, in file order; the file does not name them.", "",
          " ".join(map(str, m["rest"])), ""]
    return L


def row(m):
    return "Profile", {"Unlocked entries": m["unlocked"], "Counters": len(m["counters"]),
                       "Counters started": sum(bool(c[1]) for c in m["counters"])}


def seen(m):
    return {"Counters started": [c[0] for c in m["counters"] if c[1]]}
