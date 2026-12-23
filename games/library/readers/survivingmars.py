"""Surviving Mars saves (*.savegame.sav): a Haemimont "BPUL" pack holding a Lua metadata table, the
persisted Lua state and a screenshot.

The pack, chunk compression and Lua state encoding follow rako233/SurvivingMarsEditor (MIT), which
parses the Lua part completely; field names follow HaemimontGames/SurvivingMars. The engine's own
sections in front of the Lua state (map grids, map objects) are not read. ZSTD needs Python 3.14 or
the zstandard package; without it only the metadata is reported."""
import os, re, struct
from collections import Counter

from lib.common import SaveError, base, blob, bullets, duration, find as files, table, when

NAME = "Surviving Mars"
SUFFIXES = (".savegame.sav",)
_TAIL = "AppData/Roaming/Surviving Mars"
ROOTS = (f"~/Games/Heroic/Prefixes/*/drive_c/users/*/{_TAIL}", f"~/Games/Heroic/Prefixes/*/*/pfx/drive_c/users/steamuser/{_TAIL}",
         f"~/Games/SteamLibrary/steamapps/compatdata/464920/pfx/drive_c/users/steamuser/{_TAIL}",
         "~/.local/share/Surviving Mars", f"/mnt/*/Backup/{_TAIL}", f"/mnt/*/{_TAIL}")
MAX_PERSIST = 1 << 30


def pack(data):
    """{name: bytes} for every file in the root folder of a BPUL pack."""
    if data[:4] != b"BPUL" or len(data) < 0x24:
        raise SaveError("not a Surviving Mars save (no BPUL header)")
    per_file, fs_offset, fs_length = struct.unpack_from("<I", data, 8)[0], *struct.unpack_from("<II", data, 0x1c)
    if not 0 < per_file < 1000 or fs_offset + fs_length > len(data):
        raise SaveError("broken file table")

    def content(index):
        out = bytearray()
        for j in range(per_file):
            offset, length = struct.unpack_from("<II", data, fs_offset + (index * per_file + j) * 8)
            if offset + length > len(data):
                raise SaveError("file fragment runs past the end")
            out += data[offset : offset + length]
        return bytes(out)

    out, root, p = {}, content(0), 0
    while p + 10 <= len(root):
        index, kind, size = struct.unpack_from("<IIH", root, p)
        name = root[p + 10 : p + 10 + size].decode("utf-8", "replace")
        p += 10 + size
        if not 1 <= index <= fs_length // (8 * per_file):
            raise SaveError("broken directory")
        if kind == 0:
            out[name] = content(index - 1)
    return out


def lz4_block(src, size):
    out, p = bytearray(), 0

    def length(n):
        nonlocal p
        if n == 15:
            while True:
                extra = src[p]
                p += 1
                n += extra
                if extra != 255:
                    break
        return n

    while p < len(src):
        token = src[p]
        p += 1
        count = length(token >> 4)
        out += src[p : p + count]
        p += count
        if p >= len(src):
            break
        offset = src[p] | src[p + 1] << 8
        p += 2
        count = length(token & 15) + 4
        if not 0 < offset <= len(out) or len(out) + count > size:
            raise SaveError("broken LZ4 block")
        start = len(out) - offset
        if offset >= count:
            out += out[start : start + count]
        else:
            out += (out[start:] * (count // offset + 1))[:count]
    return bytes(out)


def zstd_decompress():
    try:
        from compression import zstd  # Python 3.14
        return lambda chunk, size: zstd.decompress(chunk)
    except ImportError:
        try:
            import zstandard
        except ImportError:
            return None
        d = zstandard.ZstdDecompressor()
        return lambda chunk, size: d.decompress(chunk, max_output_size=size)


def unwrap(data):
    """Strip the chunked compression envelope: tag, total size, chunk size, one offset per chunk."""
    tag = data[:4]
    if tag not in (b"ZSTD", b"LZ4 "):
        return data
    total, chunk = struct.unpack_from("<II", data, 4)
    if not chunk or total > MAX_PERSIST:
        raise SaveError("bad compression header")
    count = (total + chunk - 1) // chunk
    offsets = [*struct.unpack_from(f"<{count}I", data, 12), len(data)]
    decode = lz4_block if tag == b"LZ4 " else zstd_decompress()
    if decode is None:
        return None
    out = bytearray()
    for k in range(count):
        out += decode(data[offsets[k] : offsets[k + 1]], min(chunk, total - k * chunk))
    if len(out) != total:
        raise SaveError("compressed data does not add up to the stated size")
    return bytes(out)


TOKEN = re.compile(r'\s+|--[^\n]*|("(?:\\.|[^"\\])*")|(-?\d+(?:\.\d+)?)|([A-Za-z_][\w.]*)|([{}()\[\]=,;])', re.S)


def lua_table(text):
    """The metadata file: a Lua table constructor. Returns a dict (list items under numbers)."""
    toks = [m for m in TOKEN.finditer(text) if m.lastindex]
    pos = next((i for i, m in enumerate(toks) if m.group() == "{"), None)
    if pos is None:  # bare "key = value" lines
        toks, pos = [*TOKEN.finditer("{"), *toks, *TOKEN.finditer("}")], 0

    def peek():
        return toks[pos].group() if pos < len(toks) else "}"

    def value():
        nonlocal pos
        m = toks[pos]
        t = m.group()
        pos += 1
        if t == "{":
            out, number = {}, 0
            while peek() != "}":
                if peek() in ",;":
                    pos += 1
                    continue
                if peek() == "[":
                    pos += 1
                    key = value()
                    pos += 2
                    out[key] = value()
                elif pos + 1 < len(toks) and toks[pos + 1].group() == "=":
                    key = peek()
                    pos += 2
                    out[key] = value()
                else:
                    number += 1
                    out[number] = value()
            pos += 1
            return out
        if m.group(1):
            return re.sub(r"\\(.)", lambda e: {"n": "\n", "t": "\t"}.get(e[1], e[1]), t[1:-1])
        if m.group(2):
            return float(t) if "." in t else int(t)
        if peek() in "({":  # a constructor such as T(12, "name") or point(1, 2)
            if peek() == "{":
                return value()
            pos += 1
            args = []
            while peek() != ")":
                if peek() in ",;":
                    pos += 1
                else:
                    args.append(value())
            pos += 1
            texts = [a for a in args if isinstance(a, str)]
            return texts[-1] if texts else args
        return {"true": True, "false": False, "nil": None}.get(t, t)

    try:
        out = value()
    except (IndexError, TypeError, RecursionError):
        raise SaveError("metadata is not a readable Lua table")
    return out if isinstance(out, dict) else {}


class Table:
    __slots__ = ("meta", "arr", "hash")

    def __init__(self):
        self.meta, self.arr, self.hash = None, [], {}

    def get(self, key, default=None):
        if key in self.hash:
            return self.hash[key]
        if isinstance(key, int) and 1 <= key <= len(self.arr):
            return self.arr[key - 1]
        return default

    def items(self):
        yield from ((i + 1, v) for i, v in enumerate(self.arr))
        yield from self.hash.items()

    def values(self):
        yield from self.arr
        yield from self.hash.values()

    def __len__(self):
        return len(self.arr) + len(self.hash)


class Perm(str):
    """A permanent referred to by name, such as class:Colonist."""


class Blob(bytes):
    """Userdata and other raw payloads."""


class Lua:
    """Value tag = kind << 4 | e. Containers are parsed by generators, so nesting depth costs no stack."""

    def __init__(self, data, pos):
        self.d, self.p, self.refs = data, pos, [None]

    def byte(self):
        v = self.d[self.p]
        self.p += 1
        return v

    def take(self, n):
        if n < 0 or self.p + n > len(self.d):
            raise SaveError("Lua state is cut short")
        v = self.d[self.p : self.p + n]
        self.p += n
        return v

    def num(self, e):
        if e <= 7:
            if not e:
                raise SaveError(f"bad number tag at {self.p}")
            return (0, 0, 1, -1, 2, 3, 4, 5)[e]
        if e == 14:
            return struct.unpack("<q", self.take(8))[0]
        if e == 15:
            raise SaveError(f"bad number tag at {self.p}")
        size = {8: 1, 9: 1, 10: 2, 11: 2, 12: 4, 13: 4}[e]
        v = int.from_bytes(self.take(size), "little")
        return -v if e & 1 else v

    def count(self):
        t = self.byte()
        if t >> 4 != 1:
            raise SaveError(f"expected a number at {self.p - 1}")
        return self.num(t & 15)

    def register(self, obj=None):
        self.refs.append(obj)
        return len(self.refs) - 1

    def value(self):
        """A leaf value, or a generator that yields whenever it needs its next child."""
        t = self.byte()
        kind, e = t >> 4, t & 15
        if kind == 0 and 1 <= e <= 3:
            return (None, True, False)[e - 1]
        if t == 0x1F:
            return struct.unpack("<d", self.take(8))[0]
        if kind == 1:
            return self.num(e)
        if kind == 2:
            s = self.take(self.num(e)).decode("utf-8", "replace")
            self.register(s)
            return s
        if kind == 3:
            ref = self.num(e)
            if not 0 < ref < len(self.refs):
                raise SaveError(f"reference {ref} out of range")
            return self.refs[ref]
        if kind == 4:
            return ("T", self.num(e))
        if kind == 5:
            return self.table(self.num(e))
        if kind == 6 and e == 0:
            return self.upvalue()
        if kind == 7:
            return self.userdata_light(self.num(e))
        if kind in (8, 13):
            return self.closure(self.num(e))
        if kind == 9:
            return self.thread(self.num(e))
        if kind == 10 and e == 0:
            return self.proto()
        if kind == 11:
            return ("object", self.num(e))
        if kind == 12:
            name = Perm(self.take(self.num(e)).decode("utf-8", "replace"))
            self.register(name)
            return name
        if kind == 15 and e == 0:
            return self.userdata()
        raise SaveError(f"unknown value tag {t:#04x} at {self.p - 1}")

    def table(self, narr):
        out = Table()
        self.register(out)
        out.meta = yield
        for _ in range(narr):
            out.arr.append((yield))
        while True:
            key = yield
            if key is None:
                return out
            value = yield
            try:
                out.hash[key] = value
            except TypeError:
                out.hash[id(key)] = value

    def upvalue(self):
        ref = self.register()
        self.refs[ref] = yield
        return self.refs[ref]

    def userdata_light(self, size):
        ref = self.register()
        raw = self.refs[ref] = Blob(self.take(size))
        yield  # metatable
        return raw

    def closure(self, upvalues):
        ref = self.register("function")
        for _ in range(upvalues + 1):  # the prototype, then the upvalues
            yield
        return self.refs[ref]

    def proto(self):
        self.register("prototype")
        self.take(7)  # parameters, varargs, stack size, first and last line
        self.take(4 * self.count())
        for _ in range(self.count()):  # constants
            yield
        for _ in range(self.count()):  # nested prototypes
            yield
        for _ in range(self.count()):  # upvalue descriptions
            self.take(2)
            self.take(self.count())
        self.take(self.count())  # source name
        self.take(2 * self.count())
        for _ in range(self.count()):  # local names
            self.take(self.count() + 4)
        return "prototype"

    def thread(self, _):
        self.register("thread")
        for _ in range(self.count()):
            yield
        status = self.byte()
        self.count()  # error function
        for _ in range(self.count()):
            self.count(), self.count()
            self.take(2)
            call = self.byte()
            if call & 2:
                self.count(), self.count()
            elif call & 0x10:
                self.count(), self.count(), self.count()
                yield
        if status == 1:
            self.count()
        while self.count() != -1:  # open upvalues
            yield
        return "thread"

    def userdata(self):
        ref = self.register()
        meta = yield
        name = str(meta).split(":")[-1]
        start = self.p
        if name == "TaskRequest.meta":
            self.take(30)
        elif name in ("TerrainRef.meta", "RealmRef.meta"):
            self.take(struct.unpack("<I", self.take(4))[0])
        elif name == "XMgrid.meta":
            cell, width = struct.unpack("<II", self.take(8))
            self.take(width * width * {1: 1, 2: 2, 3: 4}[cell])
        elif name == "grid.meta":
            magic = self.take(4)
            if magic[:3] == b"BGR":
                width, height, _ = struct.unpack("<III", self.take(12))
                rows = {b"BGR8": 4, b"BGRA": 2, b"BGRB": 1}[magic]
                self.take((height + rows - 1) // rows * width * 4)
            else:
                _, _, _, tiles_x, tiles_y, size = struct.unpack("<6I", self.take(24))
                cell = {b"HGA8": 1, b"HGAA": 2, b"HGAB": 4}[magic]
                used = sum(1 for v in struct.unpack(f"<{tiles_x * tiles_y}I", self.take(4 * tiles_x * tiles_y)) if v)
                self.take(used * size * size * cell)
        else:
            raise SaveError(f"unknown userdata type {name!r}")
        out = self.refs[ref] = Blob(self.d[start : self.p])
        return out

    def parse(self):
        stack, result = [], self.value()
        while True:
            if hasattr(result, "send"):
                stack.append(result)
                send = None  # start the generator
            elif not stack:
                return result
            else:
                send = result
            try:
                stack[-1].send(send)
                result = self.value()
            except StopIteration as done:
                stack.pop()
                result = done.value


def lua_state(persist):
    start = persist.find(b"LUA\0")
    if start < 0:
        raise SaveError("no Lua state in the persisted data")
    reader = Lua(persist, start + 4)
    try:
        root = reader.parse()
    except (IndexError, KeyError, struct.error):
        raise SaveError(f"Lua state could not be read past byte {reader.p}")
    if reader.p != len(persist) or not isinstance(root, Table):
        raise SaveError("Lua state does not end where the data ends")
    return root


def path(root, dotted):
    for key in dotted.split("."):
        if not isinstance(root, Table):
            return None
        root = root.get(key)
    return root


def class_of(obj):
    for _ in range(4):
        meta = getattr(obj, "meta", None)
        if isinstance(meta, Perm):
            return meta.split(":", 1)[-1]
        obj = meta
    return "unknown"


def words(ident):
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", str(ident).replace("_", " "))


def number(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def colony(root):
    """The figures of the report, taken out of the Lua globals."""
    city = path(root, "UICity")
    labels = path(city, "labels") or Table()
    research = path(root, "UIColony") if isinstance(path(root, "UIColony.tech_status"), Table) else city
    funding = path(root, "UIColony.funds.funding")
    out = {"funding": funding if funding is not None else path(city, "funding"),
           "labels": {str(k): len(v) for k, v in labels.items() if isinstance(v, Table) and len(v)},
           "milestones": {str(k): v is not False and v is not None for k, v in (path(root, "MilestoneCompleted") or Table()).items()},
           "techs": {}, "queue": [t for t in (path(research, "research_queue") or Table()).values() if isinstance(t, str)],
           "buildings": Counter(), "stored": Counter(), "deposits": [], "colonists": []}
    for ident, status in (path(research, "tech_status") or Table()).items():
        if isinstance(status, Table):
            out["techs"][str(ident)] = (status.get("field"), number(status.get("researched")), number(status.get("points")),
                                        number(status.get("cost")), bool(status.get("discovered")))

    def objects(label):
        return [o for o in (labels.get(label) or Table()).values() if isinstance(o, Table)]

    for b in objects("Building"):
        out["buildings"][class_of(b)] += 1
        stock = b.get("stockpiled_amount")
        if isinstance(stock, Table):
            for resource, amount in stock.items():
                out["stored"][str(resource)] += number(amount)
        elif isinstance(b.get("stockpiled_resource"), str):
            out["stored"][b.get("stockpiled_resource")] += number(stock)
    for d in objects("SubsurfaceDeposit"):
        out["deposits"].append((words(class_of(d).replace("SubsurfaceDeposit", "")), number(d.get("amount")) / 1000,
                                number(d.get("max_amount")) / 1000, d.get("grade")))
    for c in objects("Colonist"):
        traits = c.get("traits")
        out["colonists"].append({
            "specialist": c.get("specialist") or "none", "age_group": c.get("age_trait") or "unknown",
            "gender": c.get("gender") or "unknown", "birthplace": c.get("birthplace") or "unknown",
            "age": c.get("age"), "traits": sorted(str(k) for k, v in traits.items() if v) if isinstance(traits, Table) else [],
            "stats": [number(c.get(f"stat_{s}")) / 1000 for s in ("health", "sanity", "comfort", "morale")]})
    return out


def find(roots):
    return files(roots, SUFFIXES)


def read(source):
    entries = pack(blob(source))
    if "savegame_metadata" not in entries:
        raise SaveError("pack has no savegame metadata")
    m = {"path": str(source), "meta": lua_table(unwrap(entries["savegame_metadata"]).decode("utf-8", "replace")),
         "files": {k: len(v) for k, v in entries.items()}, "colony": None, "note": ""}
    if "persist" in entries:
        try:
            persist = unwrap(entries["persist"])
            if persist is None:
                m["note"] = "The colony data is ZSTD compressed. Install the zstandard package or use Python 3.14 to read it."
            else:
                m["colony"] = colony(lua_state(persist))
        except (SaveError, struct.error, IndexError) as e:
            m["note"] = f"The colony data could not be read: {e}"
    return m


def md(m):
    meta, c = m["meta"], m["colony"]
    title = meta.get("displayname") or base(m["path"])
    stamp = meta.get("timestamp")
    play = meta.get("playtime")
    rules = meta.get("active_game_rules")
    mods = meta.get("active_mods")
    L = [f"# {NAME}: {title}", "", f"_Source: `{base(m['path'])}`_", "", "## At a glance", ""]
    pairs = [("Colony", title), ("Sol", meta.get("elapsed_sols")), ("Saved", when(stamp) if isinstance(stamp, int) else None),
             ("Time played", duration(play / 1000) if isinstance(play, (int, float)) else None),
             ("Sponsor", words(meta.get("mission_sponsor_id") or "") or None), ("Commander", words(meta.get("commander_profile_id") or "") or None),
             ("Map", meta.get("map")), ("Latitude", meta.get("latitude")), ("Longitude", meta.get("longitude")),
             ("Game rules", ", ".join(words(k if v is True else v) for k, v in rules.items()) or "none" if isinstance(rules, dict) else None),
             ("Mods", len(mods) if isinstance(mods, dict) else None), ("Game revision", meta.get("lua_revision"))]
    if c:
        done = sum(1 for t in c["techs"].values() if t[1])
        pairs += [("Funding (millions)", round(number(c["funding"]) / 1e6) if c["funding"] is not None else None),
                  ("Colonists", c["labels"].get("Colonist", 0)), ("Drones", c["labels"].get("Drone", 0)),
                  ("Buildings", sum(c["buildings"].values())), ("Technologies researched", f"{done} of {len(c['techs'])}" if c["techs"] else None),
                  ("Milestones reached", f"{sum(c['milestones'].values())} of {len(c['milestones'])}" if c["milestones"] else None)]
    L += bullets(pairs)
    if m["note"]:
        L += [m["note"], ""]
    if isinstance(mods, dict) and mods:
        L += ["## Mods", ""] + table(["Mod", "Version"], [(x.get("title") or x.get("id"), x.get("version")) if isinstance(x, dict) else (x, "")
                                                         for x in mods.values()])
    if c:
        L += md_colony(c)
    L += ["## Files inside the save", ""] + table(["File", "Bytes"], sorted(m["files"].items()))
    L += ["Not decoded: the map grids and map objects stored in front of the game's script state.", ""]
    return L


def md_colony(c):
    L = []
    if c["milestones"]:
        have = [words(k) for k, v in sorted(c["milestones"].items()) if v]
        missing = [words(k) for k, v in sorted(c["milestones"].items()) if not v]
        L += ["## Milestones", ""] + bullets([("Reached", ", ".join(have) or "none"), ("Missing", ", ".join(missing) or "nothing")])
    if c["techs"]:
        L += ["## Research", ""]
        L += table(["Queue", "Technology", "Points so far", "Cost"],
                   [(i + 1, words(t), round(c["techs"].get(t, (0, 0, 0, 0))[2] / 1000), c["techs"].get(t, (0, 0, 0, 0))[3])
                    for i, t in enumerate(c["queue"])])
        fields = {}
        for ident, (field, done, _, _, discovered) in c["techs"].items():
            fields.setdefault(words(field or "other"), []).append((words(ident), done, discovered))
        for field, techs in sorted(fields.items()):
            have = sorted(f"{t} x{d}" if d > 1 else t for t, d, _ in techs if d)
            seen_ = sorted(t for t, d, v in techs if not d and v)
            hidden = sorted(t for t, d, v in techs if not d and not v)
            L += [f"### {field}: {len(have)} of {len(techs)}", ""]
            L += bullets([("Researched", ", ".join(have) or "none"), ("Visible, not researched", ", ".join(seen_) or "nothing"),
                          ("Not yet revealed", ", ".join(hidden) or "nothing")])
    L += ["## Buildings", ""] + table(["Building", "Number"], [(words(k), v) for k, v in c["buildings"].most_common()])
    L += ["## Resources in storage", ""] + table(["Resource", "Units"], [(words(k), round(v / 1000, 1)) for k, v in sorted(c["stored"].items())])
    L += ["## Underground deposits found", ""]
    L += table(["Resource", "Left", "Full size", "Grade"], sorted(c["deposits"], key=lambda d: (d[0], -d[1])))
    people = c["colonists"]
    L += ["## Colonists", ""]
    if people:
        averages = [round(sum(p["stats"][i] for p in people) / len(people), 1) for i in range(4)]
        L += bullets(list(zip(("Average health", "Average sanity", "Average comfort", "Average morale"), averages)))
        for key, label in (("specialist", "Specialization"), ("age_group", "Age group"), ("gender", "Gender"), ("birthplace", "Birthplace")):
            L += table([label, "Colonists"], [(words(k), v) for k, v in Counter(str(p[key]) for p in people).most_common()])
        L += ["### Traits", ""] + table(["Trait", "Colonists"], [(words(k), v) for k, v in Counter(t for p in people for t in p["traits"]).most_common()])
    else:
        L += ["No colonists yet.", ""]
    L += ["## Every object group", "", "The game files its objects under these labels.", ""]
    L += table(["Label", "Objects"], sorted(c["labels"].items()))
    return L


def row(m):
    meta, c = m["meta"], m["colony"] or {}
    run = f"{words(meta.get('mission_sponsor_id') or 'colony')} at {meta.get('latitude')}, {meta.get('longitude')}"
    cols = {"Sol": meta.get("elapsed_sols")}
    if c:
        cols.update({"Funding (millions)": round(number(c["funding"]) / 1e6), "Colonists": c["labels"].get("Colonist", 0),
                     "Drones": c["labels"].get("Drone", 0), "Buildings": sum(c["buildings"].values()),
                     "Technologies": sum(1 for t in c["techs"].values() if t[1])})
    return run, cols


def seen(m):
    c = m["colony"]
    if not c:
        return {}
    return {"Technologies": sorted(words(k) for k, v in c["techs"].items() if v[1]), "Building types": sorted(map(words, c["buildings"])),
            "Milestones": sorted(words(k) for k, v in c["milestones"].items() if v)}
