"""Java object serialisation (the published stream protocol) read into plain values. No class is loaded.
Maps written by java.util classes come back as dicts, boxed numbers as numbers."""
import struct

from lib.common import SaveError

_PRIM = {"B": ">b", "C": ">H", "D": ">d", "F": ">f", "I": ">i", "J": ">q", "S": ">h", "Z": ">?"}
_END = object()


class _Reader:
    def __init__(self, data):
        self.d, self.p, self.handles = data, 0, []

    def take(self, n):
        if n < 0 or self.p + n > len(self.d):
            raise SaveError("truncated Java stream")
        out = self.d[self.p:self.p + n]
        self.p += n
        return out

    def num(self, fmt):
        return struct.unpack(fmt, self.take(struct.calcsize(fmt)))[0]

    def utf(self, fmt=">H"):
        return self.take(self.num(fmt)).decode("utf-8", "replace")

    def new(self, value=None):
        self.handles.append(value)
        return len(self.handles) - 1

    def annotations(self):
        out = []
        while (v := self.content()) is not _END:
            out.append(v)
        return out

    def content(self):
        kind = self.num(">B")
        if kind == 0x70:
            return None
        if kind == 0x71:
            return self.handles[self.num(">I") - 0x7E0000]
        if kind == 0x74 or kind == 0x7C:
            s = self.utf(">H" if kind == 0x74 else ">Q")
            self.new(s)
            return s
        if kind == 0x77:
            return self.take(self.num(">B"))
        if kind == 0x7A:
            return self.take(self.num(">I"))
        if kind == 0x78:
            return _END
        if kind == 0x72:
            desc = {"name": self.utf()}
            self.take(8)
            self.new(desc)
            desc["flags"] = self.num(">B")
            fields = []
            for _ in range(self.num(">H")):
                code, name = chr(self.num(">B")), self.utf()
                if code in "[L":
                    self.content()
                fields.append((code, name))
            desc["fields"] = fields
            self.annotations()
            desc["super"] = self.content()
            return desc
        if kind == 0x73:
            desc = self.content()
            chain = []
            while desc:
                chain.insert(0, desc)
                desc = desc["super"]
            obj, extra = {}, []
            at = self.new(obj)
            for c in chain:
                if c["flags"] & 0x04:  # externalizable
                    extra += self.annotations()
                    continue
                for code, name in c["fields"]:
                    obj[name] = self.num(_PRIM[code]) if code in _PRIM else self.content()
                if c["flags"] & 0x01:
                    extra += self.annotations()
            name = chain[-1]["name"] if chain else ""
            value = obj
            if name.startswith("java.lang.") and "value" in obj:
                value = obj["value"]
            elif name.endswith(("Map", "Hashtable")):
                pairs = [x for x in extra if not isinstance(x, bytes)]
                value = {str(k): v for k, v in zip(pairs[::2], pairs[1::2])}
            elif name.endswith(("List", "Set", "Deque", "Vector")):
                value = [x for x in extra if not isinstance(x, bytes)]
            self.handles[at] = value
            return value
        if kind == 0x75:
            desc = self.content()
            out = []
            self.new(out)
            count = self.num(">i")
            if count < 0 or count > len(self.d):
                raise SaveError("bad array length")
            code = desc["name"][1]
            out += [self.num(_PRIM[code]) if code in _PRIM else self.content() for _ in range(count)]
            return out
        if kind == 0x7E:
            self.content()
            at = self.new()
            self.handles[at] = name = self.content()
            return name
        raise SaveError(f"unsupported Java stream element {kind:#x}")


def load(data):
    r = _Reader(data)
    if r.take(4) != b"\xac\xed\x00\x05":
        raise SaveError("not a Java serialised stream")
    try:
        return r.content()
    except (IndexError, KeyError, TypeError, RecursionError) as e:
        raise SaveError(f"damaged Java stream: {e!r}")
