"""Lazy parsers for Clausewitz save data (EU4, Victoria 3): the text and the binary token encodings.
A block is a (start, end) span; items() parses one level and leaves nested blocks unparsed.
Binary field names are 16-bit ids; names come from a local table (see tools/eu4_tokens.py)."""
import re, struct

from lib.common import SaveError

EQ, OPEN, CLOSE, RGB = 0x0001, 0x0003, 0x0004, 0x0243
FIXED = {0x000C: (4, "<i"), 0x0014: (4, "<I"), 0x000D: (4, "<i"), 0x000E: (1, "<?"), 0x029C: (8, "<Q"), 0x0167: (8, "<q"), 0x0317: (8, "<q")}
STRINGS = (0x000F, 0x0017)


class Block(tuple):
    """(start, end) of a block's contents."""


class Tok(int):
    """A binary field id with no known name."""
    def __str__(self):
        return f"field_{int(self):04x}"


def date(value):
    """Binary dates are hours since 1 January 5000 BC in years of 365 days."""
    year, day = value // 8760 - 5000, value % 8760 // 24
    for month, length in enumerate((31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31), 1):
        if day < length:
            return f"{year}.{month}.{day + 1}"
        day -= length


class Binary:
    binary = True

    def __init__(self, data, names=None, start=0, scale=32768):
        """scale: divisor of 64-bit fixed-point numbers. EU4 stores 1/32768 units, Victoria 3 hundred-thousandths."""
        self.d, self.names, self.cache, self.scale = data, names or {}, {}, scale
        self.root = Block((start, len(data)))

    def _u16(self, p):
        return self.d[p] | self.d[p + 1] << 8

    def _scalar(self, t, p):
        """(value, new position) for the token t whose payload starts at p."""
        if t in STRINGS:
            size = self._u16(p)
            return self.d[p + 2 : p + 2 + size].decode("utf-8", "replace"), p + 2 + size
        if t in FIXED:
            size, fmt = FIXED[t]
            v = struct.unpack_from(fmt, self.d, p)[0]
            if t == 0x000D:
                v /= 1000
            elif t == 0x0167:
                v = round(v / self.scale, 5)
            return v, p + size
        return Tok(t), p

    def _skip(self, p, end):
        """Position of the CLOSE that ends the block starting at p."""
        d, depth = self.d, 0
        while p < end:
            t = d[p] | d[p + 1] << 8
            p += 2
            if t == OPEN:
                depth += 1
            elif t == CLOSE:
                if not depth:
                    return p - 2
                depth -= 1
            elif t in STRINGS:
                p += 2 + (d[p] | d[p + 1] << 8)
            elif t in FIXED:
                p += FIXED[t][0]
        return end

    def items(self, block):
        raw = self.cache.get(block)
        if raw is None:
            raw = self.cache[block] = self._parse(block)
        return [(k if k is None else self.name(k), self.name(v)) for k, v in raw]

    def _parse(self, block):
        p, end = block
        out, pending, key = [], None, None
        while p < end - 1:
            t = self._u16(p)
            p += 2
            if t == EQ:
                key, pending = pending, None
                continue
            if t == CLOSE:
                continue
            if t == OPEN:
                stop = self._skip(p, end)
                value, p = Block((p, stop)), stop + 2
            elif t == RGB:
                continue
            else:
                value, p = self._scalar(t, p)
            if key is not None:
                out.append((key, value))
                key = None
            else:
                if pending is not None:
                    out.append((None, pending))
                pending = value
        if pending is not None:
            out.append((None, pending))
        return out

    def name(self, v):
        return self.names.get(int(v), v) if isinstance(v, Tok) else v


class Text:
    binary = False
    TOKEN = re.compile(rb'\s*("[^"]*"|[{}=]|[^\s{}="]+)')
    BRACE = re.compile(rb'"[^"]*"|[{}]')

    def __init__(self, data, start=0):
        self.d, self.cache = data, {}
        self.root = Block((start, len(data)))

    def _skip(self, p, end):
        depth = 0
        for m in self.BRACE.finditer(self.d, p, end):
            c = m.group()
            if c == b"{":
                depth += 1
            elif c == b"}":
                if not depth:
                    return m.start()
                depth -= 1
        return end

    def items(self, block):
        if block not in self.cache:
            self.cache[block] = self._parse(block)
        return self.cache[block]

    def _parse(self, block):
        p, end = block
        out, pending, key = [], None, None
        while p < end:
            m = self.TOKEN.match(self.d, p, end)
            if not m:
                break
            t, p = m.group(1), m.end()
            if t == b"=":
                key, pending = pending, None
                continue
            if t == b"}":
                continue
            if t == b"{":
                stop = self._skip(p, end)
                value, p = Block((p, stop)), stop + 1
            else:
                value = t[1:-1].decode("cp1252", "replace") if t[:1] == b'"' else t.decode("cp1252", "replace")
            if key is not None:
                out.append((key, value))
                key = None
            else:
                if pending is not None:
                    out.append((None, pending))
                pending = value
        if pending is not None:
            out.append((None, pending))
        return out


def get(doc, block, *path):
    """First value at the path of names, or None."""
    value = block
    for name in path:
        if not isinstance(value, Block):
            return None
        value = next((v for k, v in doc.items(value) if k == name), None)
    return value


def check(condition, message):
    if not condition:
        raise SaveError(message)
