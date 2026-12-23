"""Tomb Raider (2013) PC saves (saveN.dat, lastcamp.dat): a zlib stream of one large block.

Header, chunk framing and several chunk ids follow asilz/TombRaiderSaveEditor, written for
the sequel; only what was checked against this game's saves is reported."""
import os, re, struct, zlib

from lib.common import SaveError, base, blob, bullets, duration, find as files, table

NAME = "Tomb Raider (2013)"
SUFFIXES = (".dat",)
ROOTS = ("/mnt/*/Backup/Documents/Tomb Raider", "/mnt/*/Documents/Tomb Raider", "~/Documents/Tomb Raider",
         "~/Games/Heroic/Prefixes/default/*/pfx/drive_c/users/steamuser/Documents/Tomb Raider")
SIZE_AT, FIRST = 8520, 8524
KINDS = {4: "object zone", 5: "placed object", 7: "checkpoint", 8: "game state 8", 9: "game state 9", 10: "game state 10",
         11: "game state 11", 13: "customisation", 14: "action graph", 15: "objectives", 16: "level", 17: "player values",
         18: "loaded areas", 19: "camp sites"}


def find(roots):
    return [p for p in files(roots, SUFFIXES) if re.fullmatch(r"(save\d+|lastcamp)\.dat", os.path.basename(p))]


def names(data):
    return [m.decode() for m in re.findall(rb"[a-z][a-z0-9_]{3,60}(?=\x00)", data)]


def read(path):
    try:
        d = zlib.decompressobj().decompress(blob(path))
    except zlib.error as e:
        raise SaveError(f"not a Tomb Raider save: {e}") from e
    if len(d) < FIRST + 16:
        raise SaveError("too short for a Tomb Raider save")
    year, _, month, _, day, hour, minute, second = struct.unpack_from("<HHBBBBBB", d, 8)
    seconds = struct.unpack_from("<I", d, 24)[0]
    percent = struct.unpack_from("<f", d, 36)[0]
    end = FIRST + struct.unpack_from("<I", d, SIZE_AT)[0]
    if not FIRST < end <= len(d) or not 0 <= percent <= 100:
        raise SaveError("not a Tomb Raider (2013) save layout")
    p, chunks = FIRST, []
    while p + 4 <= end:
        head = struct.unpack_from("<I", d, p)[0]
        size = head >> 6 & 0x3FFFFFC
        if size < 4:
            raise SaveError(f"broken block at byte {p}")
        chunks.append((head & 255, d[p : p + size]))
        p += size
    checkpoint = next((names(body) for kind, body in chunks if kind == 7), [])
    levels = {s for kind, body in chunks if kind == 16 for s in names(body)}
    # some name buffers keep the tail of an earlier, longer name
    levels = sorted(s for s in levels if not any(o != s and o.endswith(s) for o in levels))
    values = []
    for kind, body in chunks:
        if kind == 17:
            for at in range(12, len(body) - 7, 8):
                key, v = struct.unpack_from("<II", body, at)
                if key and v:
                    values.append((f"{key:08x}", v))
    counts = {}
    for kind, body in chunks:
        c = counts.setdefault(kind, [0, 0])
        c[0] += 1
        c[1] += len(body)
    return {"path": str(path), "saved": f"{day:02d}-{month:02d}-{year} {hour:02d}:{minute:02d}:{second:02d}",
            "seconds": seconds, "percent": percent, "difficulty": d[40], "level": checkpoint[0] if checkpoint else None,  # the rest of the buffer is stale text
            "levels": levels, "values": values,
            "blocks": [(k, KINDS.get(k, f"kind {k}"), c, b) for k, (c, b) in sorted(counts.items())]}


def md(m):
    L = [f"# {NAME}: {base(m['path'])}", ""]
    L += bullets([("Folder", os.path.dirname(m["path"])), ("Saved (inside the file)", m["saved"]),
                  ("Completion", f"{m['percent']:.2f} %"), ("Play time", duration(m["seconds"])),
                  ("Difficulty number", m["difficulty"]), ("Current level", m["level"])])
    L += ["## Areas recorded in this save", "", "The game's own internal names.", ""] + table(["Area"], [[a] for a in m["levels"]])
    L += ["## Player values", "", "Stored as a key number and a value; the file does not name the keys.", ""]
    L += table(["Key", "Value"], m["values"])
    L += ["## What the save holds", ""] + table(["Block id", "Contents", "Blocks", "Bytes"], m["blocks"])
    L += ["## Not decoded", "", "Weapons, upgrades, skills and collectibles are stored under numeric keys and are not listed.", ""]
    return L


def row(m):
    return os.path.basename(os.path.dirname(m["path"])), {
        "Saved": m["saved"], "Completion %": round(m["percent"], 2), "Play time": duration(m["seconds"]),
        "Level": m["level"], "Areas": len(m["levels"]),
        "Placed objects": next((c for k, _, c, _ in m["blocks"] if k == 5), 0)}


def seen(m):
    return {"Areas": m["levels"]}
