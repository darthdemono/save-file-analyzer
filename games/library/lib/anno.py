"""Anno 1404 saves: an RDA archive ("Resource File V2.0") holding XML settings, a preview and save.sww,
which inflates to a tagged binary tree ("BIN ") with its tag names listed at the end."""
import struct, zlib

from lib.common import SaveError

MAGIC = "Resource File V2.0".encode("utf-16-le")
END = 0xFFFFFFFF


def rda(data):
    """{file name: bytes} of an uncompressed, unencrypted RDA archive."""
    if not data.startswith(MAGIC):
        raise SaveError("not an Anno RDA archive")
    out, at = {}, struct.unpack_from("<I", data, 1044)[0]
    while 0 < at <= len(data) - 20:
        flags, count, size, _, following = struct.unpack_from("<5I", data, at)
        if flags:
            raise SaveError("compressed or encrypted RDA block")
        for i in range(at - size, at - size + count * 540, 540):
            name = data[i : i + 520].decode("utf-16-le").split("\0")[0]
            start, stored = struct.unpack_from("<2I", data, i + 520)
            out[name] = data[start : start + stored]
        if following <= at:
            break
        at = following
    return out


def tree(packed):
    """[(tag, value or children)] of a save.sww."""
    if packed[:4] != b"ZZZZ":
        raise SaveError("unknown inner save layout")
    x = zlib.decompressobj().decompress(packed[8:])  # the stream has no end marker
    if len(x) != struct.unpack_from("<I", packed, 4)[0]:
        raise SaveError("game state is truncated")
    table = struct.unpack_from("<I", x, len(x) - 4)[0]
    if x[:4] != b"BIN " or x[table : table + 4] != b"MAP ":
        raise SaveError("unknown game state layout")
    names, p = {}, table + 8
    for _ in range(struct.unpack_from("<I", x, table + 4)[0]):
        size = x[p]
        name, p = x[p + 1 : p + size].decode("latin-1"), p + 1 + size
        names[struct.unpack_from("<I", x, p)[0]], p = name, p + 4
    root = []
    stack, p = [root], 4
    unpack = struct.Struct("<II").unpack_from
    while p + 4 <= table:
        tag = struct.unpack_from("<I", x, p)[0]
        if tag == END:
            if len(stack) == 1:
                break
            stack.pop()
            p += 4
            continue
        if tag not in names:
            break
        tag, marker = unpack(x, p)
        name, p = names[tag], p + 8
        if marker == 0:
            children = []
            stack[-1].append((name, children))
            stack.append(children)
            continue
        if marker == END:
            z = x.index(b"\0", p)
            stack[-1].append((name, x[p:z].decode("latin-1")))
            p = z + 1
        else:
            stack[-1].append((name, x[p : p + marker]))
            p += marker
        p += 4  # closing marker
    return root, p, table
