"""2048 (the Unity game that keeps six board sizes): a .NET stream, as copied from Play Games cloud saves."""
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
    L += ["## Scores by board", ""] + table(["Board", "Current", "Best"], [(f"{s}x{s}", m.get(f"score_{s}x{s}"), m.get(f"highScore_{s}x{s}")) for s in SIZES])
    for s in SIZES:
        tiles = m.get(f"tiles_{s}x{s}")
        if tiles and len(tiles) == s * s:
            L += [f"## Board in play, {s}x{s}", ""]
            L += table([str(i + 1) for i in range(s)], [[tiles[r * s + c] or "" for c in range(s)] for r in range(s)])
    return L


def row(m):
    return "Scores", {f"Best {s}x{s}": m.get(f"highScore_{s}x{s}") for s in SIZES if m.get(f"highScore_{s}x{s}")}


def seen(m):
    return {}
