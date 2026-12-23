"""Factorio save zips. Decoded: header (version, scenario, mods), startup mod settings, every mod's saved
script data (script.dat) and the map-data size. Layouts worked out on real 2.0 saves. The map data itself
(entities, research, production, play time) is an undocumented engine format and is not decoded."""
import glob, json, os, re, struct, zipfile, zlib

from lib.common import Cur, SaveError, bullets, table, when, mtime

NAME = "Factorio"
SUFFIXES = (".zip",)
ROOTS = ("~/.factorio/saves", "/mnt/*/AppData/Roaming/Factorio/saves*", "/mnt/*/Backup/AppData/Roaming/Factorio/saves*",
         "/mnt/*/Games/Heroic/Prefixes/Factorio/drive_c/users/*/AppData/Roaming/Factorio/saves*")


class F(Cur):
    def count(self):
        v = self.u8()
        return self.u32() if v == 255 else v

    def short(self):
        v = self.u8()
        return self.u16() if v == 255 else v

    def string(self):
        return self.raw(self.count()).decode("utf-8", "replace")

    def version(self):
        return f"{self.short()}.{self.short()}.{self.short()}"


def lua(c, depth=0):
    t = c.u8()
    if t == 0:
        return None
    if t in (1, 2):
        return t == 2
    if t == 6:
        return f"same table as reference {c.u16()}"
    if t == 7:  # game object handle: class id, then a handle whose width depends on the class
        kind = c.u32()  # ponytail: widths seen in real saves (class 16 = 2 bytes, others 4); a new class shows as "could not decode"
        return f"game object class {kind} #{c.u16() if kind == 16 else c.u32()}"
    if t == 3:
        return c.u("d")
    if t == 4:
        return c.string()
    if t == 5 and depth < 40:
        out = {}
        for _ in range(c.count()):
            k = lua(c, depth + 1)
            out[k if isinstance(k, (str, float, bool)) else str(k)] = lua(c, depth + 1)
        return out
    raise SaveError(f"script value type {t}")


def tree(c, depth=0):
    """Factorio's PropertyTree (mod settings)."""
    t = c.u8()
    c.u8()
    if t == 0:
        return None
    if t == 1:
        return bool(c.u8())
    if t == 2:
        return c.u("d")
    if t == 3:
        return None if c.u8() else c.string()
    if t in (4, 5) and depth < 20:
        out = {}
        for i in range(c.u32()):
            key = None if c.u8() else c.string()
            out[key if key is not None else i] = tree(c, depth + 1)
        return out
    if t == 6:
        return c.u("q")
    if t == 7:
        return c.u("Q")
    raise SaveError(f"property type {t}")


def _member(z, root, name):
    try:
        d = z.read(f"{root}/{name}")
    except KeyError:
        return None
    return zlib.decompress(d) if d[:1] == b"x" else d


def _header(d):
    c = F(d)
    version = ".".join(str(c.u16()) for _ in range(3))
    c.raw(4)
    scenario = c.string()
    base_mod = c.string()
    difficulty, finished, won = c.u8(), c.u8(), c.u8()
    start = d.find(b"\x04base", c.p)
    if start < 0:
        raise SaveError("mod list not found in the header")
    c.p = start - 1
    mods = []
    for _ in range(c.u8()):
        name, ver = c.string(), c.version()
        crc = c.u32()
        mods.append((name, ver, f"{crc:08x}"))
    settings = {}
    for at in range(c.p, c.p + 64):
        if d[at : at + 2] == b"\x05\x00":
            try:
                settings = tree(F(d, at))
                if isinstance(settings, dict) and settings:
                    break
            except (SaveError, struct.error, UnicodeDecodeError):
                settings = {}
    return {"version": version, "scenario": scenario, "baseMod": base_mod, "difficulty": difficulty,
            "finished": bool(finished), "won": bool(won), "mods": mods, "settings": settings}


def _script(d):
    c = F(d)
    c.raw(9)
    out = {}
    for _ in range(c.u32()):
        mod = c.string()
        blob = F(c.raw(c.count()))
        if not blob.d:
            out[mod] = {"data": None, "bytes": 0}
            c.u8()
            continue
        c.u8()  # one flag byte follows each mod's block
        try:
            blob.raw(9)
            out[mod] = {"data": lua(blob), "bytes": len(blob.d), "unread": len(blob.d) - blob.p}
        except (SaveError, struct.error, TypeError) as e:
            out[mod] = {"data": None, "bytes": len(blob.d), "error": str(e)}
    return out


def _achievements(save):
    """Steam-emulator achievement file next to the Factorio folder, when there is one."""
    base = os.path.dirname(os.path.dirname(os.path.dirname(save)))
    for f in glob.glob(os.path.join(base, "GSE Saves", "427520", "achievements.json")):
        with open(f) as fh:
            return [(k, v.get("earned_time")) for k, v in json.load(fh).items() if v.get("earned")]
    return []


def read(path):
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile as e:
        raise SaveError(str(e))
    with z:
        names = z.namelist()
        if not names or not any(n.endswith("/level-init.dat") for n in names):
            raise SaveError("not a Factorio save")
        root = names[0].split("/")[0]
        head = _header(_member(z, root, "level.dat0") or _member(z, root, "level-init.dat"))
        chunks = [n for n in names if re.fullmatch(re.escape(root) + r"/level\.dat\d+", n)]
        level_bytes = sum(len(zlib.decompress(z.read(n))) for n in chunks)
        script = _script(_member(z, root, "script.dat") or b"\0" * 13)
        description = _member(z, root, "description.json")
        head.update({
            "file": os.path.basename(path), "name": os.path.basename(path)[:-4], "saved": when(mtime(path)),
            "zipBytes": os.path.getsize(path), "mapDataBytes": level_bytes, "mapChunks": len(chunks),
            "description": json.loads(description) if description else None, "script": script,
            "surfaces": [], "achievements": _achievements(path),
        })
    return head


def flatten(v, prefix=""):
    if isinstance(v, dict):
        if not v:
            yield prefix or "(root)", "empty"
        for k, x in v.items():
            key = int(k) if isinstance(k, float) and k.is_integer() else k
            yield from flatten(x, f"{prefix}.{key}" if prefix else str(key))
    else:
        yield prefix, v


def md(m):
    L = [f"# Factorio save: {m['name']}", "", f"_Source: `{m['file']}`_", ""]
    L += bullets([("Game version", m["version"]), ("Scenario", f"{m['baseMod']} / {m['scenario']}"), ("Saved (file time)", m["saved"]),
                  ("Campaign finished", m["finished"]), ("Won", m["won"]), ("Save file", f"{m['zipBytes']:,} bytes"),
                  ("Map data", f"{m['mapDataBytes']:,} bytes in {m['mapChunks']} chunks")])
    L += [f"## Mods ({len(m['mods'])})", ""] + table(["Mod", "Version", "Checksum"], m["mods"])
    if m["settings"]:
        L += [f"## Mod startup settings ({len(m['settings'])})", ""]
        L += table(["Setting", "Value"], [(k, ", ".join(f"{a}={b}" for a, b in flatten(v.get("value", v))) if isinstance(v, dict) else v)
                                          for k, v in m["settings"].items()])
    L += ["## Saved script data by mod", ""]
    L += table(["Mod", "Bytes", "State"], [(k, v.get("bytes", 0), "could not decode: " + v["error"] if v.get("error") else "decoded") for k, v in m["script"].items()])
    for mod, v in m["script"].items():
        rows = list(flatten(v["data"])) if v.get("data") else []
        if not rows:
            continue
        L += [f"### {mod} ({len(rows)} values)", ""] + table(["Key", "Value"], rows[:80])
        if len(rows) > 80:
            L += [f"{len(rows) - 80} further values are in the JSON output.", ""]
    if m["achievements"]:
        L += [f"## Achievements earned ({len(m['achievements'])}, from the Steam emulator's file)", ""]
        L += table(["Achievement", "Earned"], [(a, when(t)) for a, t in sorted(m["achievements"], key=lambda x: x[1] or 0)])
    L += ["## Not decoded", "", "The map data (entities, inventories, research, production figures, play time) is Factorio's "
          "undocumented engine format; only its size is reported.", ""]
    return L


def row(m):
    return "All saves in the folder", {"Version": m["version"], "Mods": len(m["mods"]), "Map data (bytes)": m["mapDataBytes"],
                                       "Save (bytes)": m["zipBytes"], "Scripted mods": sum(1 for v in m["script"].values() if v.get("data"))}


def seen(m):
    return {"Mod": [f"{n} {v}" for n, v, _ in m["mods"]]}
