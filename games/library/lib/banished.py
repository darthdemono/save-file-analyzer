"""Banished saves: two LZF payloads (metadata, game state). The state is the engine's object
serialization; the layout of each object type is in db/banished_schema.json."""
import json, struct, sys, zlib
from pathlib import Path

from lib.common import SaveError

START, STOP = 0xAAAAAAAA, 0xBBBBBBBB
SCHEMA = json.loads((Path(__file__).resolve().parent.parent / "db" / "banished_schema.json").read_text())
TYPES = {zlib.crc32(name.encode("utf-16-le")): (name, ops) for name, ops in SCHEMA["types"].items()}
BLOCKS = SCHEMA["blocks"]
FIXED = dict(I8="<b", I16="<h", U16="<H", I32="<i", U32="<I", Time="<q", F32="<f", Ext="<I")
STRUCTS = {k: struct.Struct(v) for k, v in FIXED.items()}
MANY = dict(Times="q", F32s="f", U32s="I")


def lzf(src, out):
    i, end = 0, len(src)
    while i < end:
        ctrl = src[i]
        i += 1
        if ctrl < 32:
            out += src[i : i + ctrl + 1]
            i += ctrl + 1
            continue
        n = ctrl >> 5
        if n == 7:
            n += src[i]
            i += 1
        start = len(out) - (((ctrl & 31) << 8) + src[i] + 1)
        i += 1
        n += 2
        if start < 0:
            raise SaveError("damaged compressed block")
        if start + n <= len(out):
            out += out[start : start + n]
        else:
            for k in range(n):
                out.append(out[start + k])


def stream(payload):
    out = bytearray()
    for i in range(struct.unpack_from("<I", payload)[0]):
        offset, packed, size = struct.unpack_from("<IHH", payload, 4 + 8 * i)
        chunk = payload[offset : offset + packed]
        before = len(out)
        if not packed:  # stored as is
            out += payload[offset : offset + size]
        else:
            lzf(chunk, out)
        if len(out) - before != size:
            raise SaveError("compressed block has the wrong size")
    return bytes(out)


def payloads(data):
    version = struct.unpack_from("<H", data)[0]
    if version not in (1, 2):
        raise SaveError(f"unknown Banished save version {version}")
    out = []
    for offset_at, size_at in ((0x08, 0x0C), (0x14, 0x18)) if version == 1 else ((0x10, 0x14), (0x1C, 0x20)):
        offset, size = struct.unpack_from("<I", data, offset_at)[0], struct.unpack_from("<I", data, size_at)[0]
        out.append(data[offset : offset + size])
    return out


class Reader:
    def __init__(self, data):
        self.d, self.p, self.objects, self.refs = data, 0, {}, {}

    def u8(self):
        self.p += 1
        return self.d[self.p - 1]

    def get(self, kind):
        s = STRUCTS[kind]
        value = s.unpack_from(self.d, self.p)[0]
        self.p += s.size
        return value

    def u32(self):
        return self.get("U32")

    def i32(self):
        return self.get("I32")

    def raw(self, n):
        if n < 0 or self.p + n > len(self.d):
            raise SaveError("read past the end of the game state")
        self.p += n
        return self.d[self.p - n : self.p]

    def string(self):
        n = self.u32()
        if n & 0x80000000:
            return self.raw(n & 0x7FFFFFFF).split(b"\0")[0].decode("utf-8", "replace")
        return self.raw(n * 2).decode("utf-16-le", "replace").split("\0")[0]

    def block(self):
        """(version, end): enters a block; the caller reads up to end - 4."""
        if self.u32() != START:
            raise SaveError(f"expected a block at {self.p - 4:#x}")
        size = self.u32()
        end = self.p + size + 4  # size counts the version and payload, then the end marker
        if self.d[end - 4 : end] != b"\xbb\xbb\xbb\xbb":
            raise SaveError(f"block without its end marker at {self.p - 8:#x}")
        return self.u32(), end

    def leave(self, end):
        if self.p != end - 4:
            raise SaveError(f"block read {self.p - end + 4:+d} bytes off at {self.p:#x}")
        self.p = end

    def skip(self):
        _, end = self.block()
        self.p = end

    def pointer(self):
        if not self.u8():
            return None
        index, _, kind = self.i32(), self.u32(), self.u32()
        if index in self.objects:
            return index
        if kind not in TYPES:
            raise SaveError(f"unknown object type {kind:#010x}")
        name, ops = TYPES[kind]
        fields = self.objects[index] = dict(type=name)
        self.run(ops, 0, fields)
        return index

    def pointers(self):
        return [self.pointer() for _ in range(self.i32())]

    def run(self, ops, version, out):
        for op in ops:
            code, name = op[0], op[1]
            if code in STRUCTS:
                value = self.get(code)
                if code == "Ext":
                    value = self.refs.get(value)
                out[name] = value
            elif code == "Bool":
                out[name] = bool(self.u8())
            elif code == "Ptr":
                out[name] = self.pointer()
            elif code == "Block":
                v, end = self.block()
                inner = out[name] = dict()
                self.run(op[3], v, inner)
                self.leave(end)
            elif code == "List":
                items = out[name] = []
                for _ in range(self.i32()):
                    item = dict()
                    self.run(op[2], version, item)
                    items.append(item)
            elif code == "Rest":
                raise SaveError("open ended list")  # handled by the block reader
            elif code == "Sub":
                self.run(name, version, out)
            elif code == "If":
                test, wanted = name[0], name[1]
                if (version >= wanted if test == "VersionAtLeast" else version < wanted if test == "VersionBelow"
                        else out.get(wanted)):
                    self.run(op[2], version, out)
            elif code == "Str":
                out[name] = self.string()
            elif code == "WStr":
                out[name] = self.raw(self.u32() * 2).decode("utf-16-le", "replace").split("\0")[0]
            elif code in MANY:
                out[name] = list(struct.unpack("<%d%s" % (op[2], MANY[code]), self.raw(op[2] * struct.calcsize(MANY[code]))))
            elif code in ("I32sBy", "F32sBy"):
                count = max(out.get(op[2], 0), 0)
                out[name] = list(struct.unpack("<%d%s" % (count, code[0].lower()), self.raw(count * 4)))
            else:
                raise SaveError(f"unknown schema step {code}")


def metadata(payload):
    r = Reader(stream(payload))
    version, _ = r.block()
    name, width, height = r.string(), r.i32(), r.i32()
    r.raw(width * height * 4)
    mods = []
    if version > 2:
        r.i32()
        for _ in range(r.i32()):
            mods.append((r.string(), r.string(), [r.u32() for _ in range(3)]))
    return dict(town=name, preview=(width, height), mods=mods, metadata_version=version)


def state(payload):
    sys.setrecursionlimit(100000)  # objects are written inline, so linked citizens nest deeply
    r = Reader(stream(payload))
    version, _ = r.block()
    _, end = r.block()
    for _ in range(r.i32()):
        key = r.u32()
        r.refs[key] = r.string()
    r.leave(end)
    r.skip()
    g = dict(version=version, climate=r.refs.get(r.u32()), start=r.refs.get(r.u32()), terrain=r.refs.get(r.u32()),
             seed=r.u32(), size=r.i32())
    g["flags"] = r.u32() if version > 0 else 0
    g["scenario"] = r.i32() if version > 2 else None
    r.u32()
    r.raw(624 * 4)
    g["name"], g["goal_done"], g["goal"] = r.string(), bool(r.u8()), r.pointer()
    r.run([BLOCKS["ACHIEVEMENTS"]], 0, g)
    r.skip()  # animation instances
    r.skip()  # sound scene
    r.skip()  # camera
    _, end = r.block()
    g["clock"] = r.get("Time")
    g["entities"] = r.pointers()
    for _ in range(5):
        r.pointers()
    r.raw(40 + 20 * len(g["entities"]))
    r.leave(end)
    r.skip()  # terrain
    r.run([BLOCKS["TOWN"]], 0, g)
    v, end = r.block()
    side = r.i32()
    types = bytearray()
    for _ in range(r.i32()):
        r.pointer()
        r.pointer()
        r.raw(4 + 9 + (4 if v < 3 else 2))
        types.append(r.raw(6)[1])
    r.raw(18)
    r.leave(end)
    g["map"] = (side, bytes(types))
    for name in ("JOBS", "TOOLS", "CALENDAR", "EVENT_LOG", "ENVIRONMENT"):
        if name == "EVENT_LOG" and version < 2:
            continue
        op = BLOCKS[name]
        if name == "ENVIRONMENT":
            start = r.p
            try:
                r.run([op], 0, g)
            except SaveError:
                r.p = start
                r.skip()
        else:
            r.run([op], 0, g)
    g["objects"] = r.objects
    return g
