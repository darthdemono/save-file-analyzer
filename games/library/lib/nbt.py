"""Named Binary Tag reader (Minecraft Java, tModLoader). Big-endian; gzip or zlib wrapped or raw."""
import gzip, struct, zlib

from lib.common import SaveError


def load(data):
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    elif data[:1] == b"\x78":
        data = zlib.decompress(data)
    pos = 0

    def take(fmt, size):
        nonlocal pos
        v = struct.unpack_from(fmt, data, pos)
        pos += size
        return v

    def string():
        nonlocal pos
        size = take(">H", 2)[0]
        s = data[pos : pos + size].decode("utf-8", "replace")
        pos += size
        return s

    def value(tag, depth=0):
        nonlocal pos
        if depth > 64:
            raise SaveError("NBT nested too deeply")
        if tag == 1: return take(">b", 1)[0]
        if tag == 2: return take(">h", 2)[0]
        if tag == 3: return take(">i", 4)[0]
        if tag == 4: return take(">q", 8)[0]
        if tag == 5: return take(">f", 4)[0]
        if tag == 6: return take(">d", 8)[0]
        if tag == 8: return string()
        if tag in (7, 11, 12):
            count = take(">i", 4)[0]
            code, size = {7: ("b", 1), 11: ("i", 4), 12: ("q", 8)}[tag]
            return list(take(f">{count}{code}", count * size))
        if tag == 9:
            inner, count = take(">B", 1)[0], take(">i", 4)[0]
            return [value(inner, depth + 1) for _ in range(count)]
        if tag == 10:
            out = {}
            while True:
                t = take(">B", 1)[0]
                if t == 0:
                    return out
                name = string()
                out[name] = value(t, depth + 1)
        raise SaveError(f"unknown NBT tag {tag}")

    try:
        tag = take(">B", 1)[0]
        string()
        return value(tag)
    except struct.error as e:
        raise SaveError(f"truncated NBT: {e}")
