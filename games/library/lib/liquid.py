"""Liquid Engine archives (Frostpunk): zlib streams holding a schema table (struct and field names, type codes)
followed by objects. A variable object is one u32 size per field, then the field data; a fixed struct is raw."""
import struct, zlib

from lib.common import SaveError

MAGIC = b"\xffgJ\xb1"
SCALARS = {0x01: "<q", 0x0C: "<f", 0x0D: "<i", 0x0E: "<i", 0x0F: "<H", 0x17: "<?", 0x40: "<Q"}
VECTORS = (0x12, 0x25, 0x32, 0x35)
IDS = (0x18, 0x36, 0x38)  # 16-byte asset identifiers
OBJECT_LISTS, TYPED_LISTS, ID_SETS = (0x08, 0x09, 0x0B), (0x0A,), (0x37, 0x39)
HANDLES = (0xC8, 0xC9)


def streams(data):
    """Every complete zlib stream in the file, in order."""
    out, p = [], data.find(b"x\xda")
    while p >= 0:
        z, q, parts = zlib.decompressobj(), p, []
        try:
            while not z.eof and q < len(data):
                parts.append(z.decompress(data[q : q + 65536]))
                q += 65536
        except zlib.error:
            p = data.find(b"x\xda", p + 2)
            continue
        if z.eof:
            out.append(b"".join(parts))
            p = data.find(b"x\xda", min(q, len(data)) - len(z.unused_data))
        else:
            p = data.find(b"x\xda", p + 2)
    return out


class Archive:
    def __init__(self, blob):
        start = blob.find(MAGIC, 0, 16)
        if start < 0:
            raise SaveError("not a Liquid Engine object stream")
        self.b = blob
        _, count = struct.unpack_from("<II", blob, start + 4)
        p, self.types = start + 12, [None]
        for _ in range(count):
            size, n = struct.unpack_from("<iH", blob, p)
            p, fields = p + 6, []
            for _ in range(n):
                end = blob.index(b"\0", p)
                name, p = blob[p:end].decode("latin-1"), end + 1
                kind, sub, ref = struct.unpack_from("<HHI", blob, p)
                p, width = p + 8, None
                if size != -1:
                    width = struct.unpack_from("<I", blob, p)[0]
                    p += 4
                fields.append((name, kind, sub, ref, width))
            self.types.append((size, fields))
        if blob[p : p + 4] == b"\xff" * 4:
            p += 4
        self.root_at = p

    def root(self):
        index = struct.unpack_from("<I", self.b, self.root_at)[0]
        return self.object(index, self.root_at + 4, len(self.b))[0]

    def object(self, index, p, end):
        """(dict, next position) of one object of struct number `index`."""
        if not 0 < index < len(self.types):
            raise ValueError("bad struct index")
        size, fields = self.types[index]
        out = {}
        if size != -1:
            for name, kind, sub, ref, width in fields:
                out[name] = self.value(kind, sub, ref, p, p + width)
                p += width
            return out, p
        widths = struct.unpack_from(f"<{len(fields)}I", self.b, p)
        p += 4 * len(fields)
        if p + sum(widths) > end:
            raise ValueError("object runs past its slot")
        for (name, kind, sub, ref, _), width in zip(fields, widths):
            out[name] = self.value(kind, sub, ref, p, p + width)
            p += width
        return out, p

    def typed(self, p, end):
        """A polymorphic value: class name, struct number, object."""
        n = self.b[p]
        if not n:
            return None, p + 1
        if n == 1:  # inside lists the name is flagged and zero-terminated instead of length-prefixed
            z = self.b.index(b"\0", p + 1, end)
            name, p = self.b[p + 1 : z].decode("latin-1"), z + 1
        else:
            name, p = self.b[p + 1 : p + 1 + n].decode("latin-1"), p + 1 + n
        index = struct.unpack_from("<I", self.b, p)[0]
        body, p = self.object(index, p + 4, end)
        return dict(body, **{"@class": name}), p

    def value(self, kind, sub, ref, p, end):
        """Decoded value of the bytes [p, end); the bytes themselves when the type is not understood."""
        raw = self.b[p:end]
        try:
            v, q = self.parse(kind, sub, ref, p, end)
            if q == end:
                return v
        except (ValueError, struct.error, IndexError, RecursionError, UnicodeDecodeError):
            pass
        return raw

    def parse(self, kind, sub, ref, p, end):
        b, n = self.b, end - p
        if kind in SCALARS and n >= struct.calcsize(SCALARS[kind]):
            fmt = SCALARS[kind]
            return struct.unpack_from(fmt, b, p)[0], p + struct.calcsize(fmt)
        if kind in VECTORS and n and not n % 4:
            return list(struct.unpack_from(f"<{n // 4}{'i' if kind == 0x25 else 'f'}", b, p)), end
        if kind in IDS:
            return b[p : p + 16].hex(), p + 16
        if kind == 0x3E:  # enum, stored as its name
            z = b.index(b"\0", p, end)
            return b[p:z].decode("latin-1"), z + 1
        if kind == 0x3D:  # optional value
            return (None, p + 1) if not b[p] else self.element(sub, ref, p + 1, end)
        if kind in (0x19, 0x1A):
            start = p + 1 if kind == 0x1A else p
            z = b.index(b"\0", start, end)
            return b[start:z].decode("utf-8", "replace"), z + 1
        if kind == 0x1B:
            z = p
            while b[z : z + 2] != b"\0\0":
                if z >= end:
                    raise ValueError("unterminated text")
                z += 2
            return b[p:z].decode("utf-16-le"), z + 2
        if kind == 0x41:  # flag, lookup path, then optional literal text
            z = b.index(b"\0", p + 1, end)
            literal = b[z + 1 : end].decode("utf-16-le", "replace").strip("\0")
            return literal or b[p + 1 : z].decode("utf-8", "replace"), end
        if kind in HANDLES:
            return (int.from_bytes(raw, "little") if (raw := b[p:end]) and len(raw) <= 8 else raw), end
        if kind == 0x06:
            return self.object(ref, p, end)
        if kind == 0x07:
            return self.typed(p, end)
        if kind == 0x29:
            if n == 1 and not b[p]:
                return None, end
            v, q = self.object(ref, p + 1, end)
            return v, q
        if kind in OBJECT_LISTS or kind in TYPED_LISTS or kind in ID_SETS or kind == 0x04 or (kind in (0x2C, 0x2F) and ref):
            count = struct.unpack_from("<I", b, p)[0]
            if count > n:
                raise ValueError("bad count")
            p, out = p + 4, []
            for _ in range(count):
                if kind in TYPED_LISTS:
                    v, p = self.typed(p, end)
                elif kind in ID_SETS:
                    v, p = b[p : p + 16].hex(), p + 16
                elif kind == 0x04:
                    v, p = self.element(sub, ref, p, end)
                else:
                    v, p = self.object(ref, p, end)
                out.append(v)
            return out, p
        raise ValueError("unknown type")

    def element(self, kind, ref, p, end):
        if kind in SCALARS or kind in IDS or kind in (0x19, 0x1A, 0x1B, 0x06, 0x07):
            return self.parse(kind, 0, ref, p, end)
        if kind in (0xC8, 0xC9):
            return struct.unpack_from("<I", self.b, p)[0], p + 4
        raise ValueError("unknown element type")


def scene(blob):
    """The game systems of a save's scene stream: {system name: decoded object}."""
    a = Archive(blob)
    index = struct.unpack_from("<I", blob, a.root_at)[0]
    widths = struct.unpack_from("<3I", blob, a.root_at + 4)
    base = a.root_at + 16 + widths[0] + widths[1]
    n = blob[base]
    data_index = struct.unpack_from("<I", blob, base + 1 + n)[0]
    header, data_end = a.object(data_index, base + 5 + n, len(blob))
    systems = {}
    for entry in header.get("Systems") or []:
        at, size = data_end + entry["Offset"], entry["Size"]
        try:
            body, _ = a.object(struct.unpack_from("<I", blob, at)[0], at + 4, at + size)
        except (ValueError, struct.error, IndexError):
            body = blob[at : at + size]
        systems[entry["ClassName"].removeprefix("Frostpunk").removesuffix("System")] = body
    return header, systems, index
