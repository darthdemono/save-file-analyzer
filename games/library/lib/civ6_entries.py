"""Civilization VI save chunk walker: marker(4), type(4), value. Format as documented by the MIT-licensed
pydt/civ6-save-parser; re-implemented here."""
import struct, zlib

from lib.common import SaveError

END_HEADER = b"\0\0\x01\0"
FLUSH = b"\0\0\xff\xff"


class Walker:
    def __init__(self, data):
        self.d, self.p = data, 0

    def u32(self, at):
        return struct.unpack_from("<I", self.d, at)[0]

    def take(self, size):
        out = self.d[self.p : self.p + size]
        self.p += size
        return out

    def entry(self, depth=0, strict=False):
        """(marker, type, value); unknown types slide one byte forward until something parses."""
        while self.p + 8 <= len(self.d):
            marker, kind = self.d[self.p : self.p + 4], self.u32(self.p + 4)
            self.p += 8
            if not strict and (self.u32(self.p - 8) < 256 or kind == 0):
                return marker, kind, None
            if kind == 0x18 or self.d[self.p - 4 : self.p - 2] == b"\x78\x9c":
                end = self.d.find(FLUSH, self.p)
                if end < 0:
                    raise SaveError("compressed block without an end marker")
                self.p = end + 4
                return marker, kind, None
            value = None
            if kind in (1, 2):
                value = self.u32(self.p + 8)
                value = bool(value) if kind == 1 else value
                self.p += 12
            elif kind in (4, 5):
                value = self.string()
            elif kind == 6:
                size = struct.unpack_from("<H", self.d, self.p)[0] * 2
                self.p += 8
                value = self.take(size).decode("utf-16-le", "replace").rstrip("\0")
            elif kind == 3:
                self.p += 12
            elif kind in (0x14, 0x0D):
                self.p += 16
            elif kind == 0x15:
                self.p += 20 if self.d[self.p : self.p + 4] == b"\0\0\0\x80" else 12
            elif kind == 0x0A and depth < 6:
                value = self.array(depth)
            elif kind == 0x0B and depth < 6:
                value = self.blocks(depth)
            else:
                self.p -= 7
                continue
            return marker, kind, value
        self.p = len(self.d)
        return None

    def string(self):
        size = self.u32(self.p) & 0xFFFFFF
        flavour = self.d[self.p + 3]
        if flavour in (0, 0x20):
            self.p += 12
            return None
        if flavour != 0x21:
            self.p += 2
            return None
        self.p += 8
        raw = self.take(size)
        return raw.split(b"\0")[0].decode("utf-8", "replace")

    def array(self, depth):
        self.p += 8
        count, out = self.u32(self.p), []
        self.p += 4
        for _ in range(count):
            if self.u32(self.p) > count:
                return count
            item = self.entry(depth + 1, strict=True)
            out.append(item[2] if item else None)
        return out

    def blocks(self, depth):
        self.p += 8
        count, out = self.u32(self.p), []
        self.p += 4
        for _ in range(count):
            if self.d[self.p] != 0x0A:
                break
            self.p += 16
            block = []
            while True:
                item = self.entry(depth + 1)
                if item is None or item[2] == "1":
                    break
                block.append(item)
            out.append(block)
        return out


def header(data):
    """Entries before the compressed game state, and the offset where that state starts."""
    if data[:4] != b"CIV6":
        raise SaveError("not a Civilization VI save")
    w, out = Walker(data), []
    start = data.find(bytes.fromhex("99b0d905"))
    if start < 0:
        raise SaveError("game speed marker not found")
    w.p = start
    while w.p + 8 <= len(data):
        if data[w.p : w.p + 4] == END_HEADER:
            return out, w.p
        item = w.entry()
        if item:
            out.append(item)
    return out, None


def game_state(data, at):
    """The deflated game state: 64 KiB chunks, each followed by four bytes that belong to the container."""
    end = data.find(FLUSH, at)
    if end < 0:
        raise SaveError("compressed game state has no end marker")
    packed = data[at + 4 : end + 4]
    joined = b"".join(packed[i : i + 65536] for i in range(0, len(packed), 65540))
    return zlib.decompressobj().decompress(joined, 1 << 28)
