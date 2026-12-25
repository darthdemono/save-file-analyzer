"""2048 (the Unity game that keeps six board sizes): a .NET stream, as copied from Play Games cloud saves."""
from datetime import datetime

from lib import nrbf
from lib.common import SaveError, blob, bullets, n, table
from lib.common import find as files

NAME = "2048"
SUFFIXES = (".bin",)
ROOTS = ("/mnt/*/Backup/Android/play-cloud/2048",)
SIZES = range(3, 9)


def find(roots):
    return [f for f in files(roots, SUFFIXES) if b"highScore_4x4" in blob(f)]


def read(path):
    save = nrbf.load(blob(path))
    if not isinstance(save, dict) or "highScore_4x4" not in save:
        raise SaveError("not a 2048 save")
    return save


def md(m):
    L = [f"# {NAME}", "", "## At a glance", ""]
    L += bullets([("Best score", n(max(m.get(f"highScore_{s}x{s}") or 0 for s in SIZES)))])
    rows = []
    for s in SIZES:
        stamp = m.get(f"saveTimestamp_{s}x{s}")
        rows.append((f"{s}x{s}", m.get(f"score_{s}x{s}"), m.get(f"highScore_{s}x{s}"), max(m.get(f"tiles_{s}x{s}") or [0]) or None,
                     "yes" if m.get(f"isEndless_{s}x{s}") else "no", datetime.fromtimestamp(stamp).strftime("%d-%m-%Y %H:%M") if stamp else None))
    L += ["## Scores by board", ""] + table(["Board", "Current", "Best", "Largest tile", "Endless", "Saved"], rows)
    for s in SIZES:
        for title, key in (("Board in play", "tiles"), ("Board before the last move (undo)", "undoTiles")):
            tiles = m.get(f"{key}_{s}x{s}")
            if tiles and len(tiles) == s * s:
                L += [f"## {title}, {s}x{s}", ""]
                if key == "undoTiles":
                    L += [f"Score then: {n(m.get(f'undoScore_{s}x{s}') or 0)}", ""]
                L += table([str(i + 1) for i in range(s)], [[tiles[r * s + c] or "" for c in range(s)] for r in range(s)])
    return L


def row(m):
    return "Scores", {f"Best {s}x{s}": m.get(f"highScore_{s}x{s}") for s in SIZES if m.get(f"highScore_{s}x{s}")}


def seen(m):
    return {}
