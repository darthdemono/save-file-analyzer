"""The .NET BinaryFormatter stream ([MS-NRBF]) read into plain dicts and lists. Nothing is instantiated."""
import struct

from lib.common import SaveError

_FIXED = {1: "?", 2: "B", 7: "h", 8: "i", 9: "q", 10: "b", 11: "f", 6: "d", 12: "q", 13: "Q", 14: "H", 15: "I", 16: "Q"}
LIMIT = 5_000_000  # values; a real save is far below this


class _Ref:
    __slots__ = ("id",)

    def __init__(self, i):
        self.id = i


class _Nulls:
    def __init__(self, count):
        self.count = count


class _Stream:
    def __init__(self, data):
        self.d, self.p, self.objects, self.classes, self.budget = data, 0, {}, {}, LIMIT

    def take(self, n):
        if n < 0 or self.p + n > len(self.d):
            raise SaveError("truncated .NET stream")
        out = self.d[self.p:self.p + n]
        self.p += n
        return out

    def num(self, fmt):
        return struct.unpack("<" + fmt, self.take(struct.calcsize("<" + fmt)))[0]

    def text(self):
        size = shift = 0
        while True:
            b = self.num("B")
            size |= (b & 127) << shift
            shift += 7
            if b < 128:
                break
            if shift > 28:
                raise SaveError("bad string length")
        return self.take(size).decode("utf-8", "replace")

    def primitive(self, kind):
        if kind in _FIXED:
            return self.num(_FIXED[kind])
        if kind in (5, 18):
            return self.text()
        if kind == 17:
            return None
        if kind == 3:  # one UTF-8 character
            first = self.take(1)
            extra = 0 if first[0] < 128 else 1 if first[0] < 224 else 2
            return (first + self.take(extra)).decode("utf-8", "replace")
        raise SaveError(f"unknown primitive type {kind}")

    def spend(self, n=1):
        self.budget -= n
        if self.budget < 0:
            raise SaveError("save is implausibly large")

    def members(self, count):
        types = [self.num("B") for _ in range(count)]
        extra = []
        for t in types:
            if t in (0, 7):
                extra.append(self.num("B"))
            elif t == 3:
                extra.append(self.text())
            elif t == 4:
                extra.append((self.text(), self.num("i")))
            else:
                extra.append(None)
        return list(zip(types, extra))

    def body(self, oid, name, fields, types):
        obj = {"$class": name}
        self.objects[oid] = obj
        for i, field in enumerate(fields):
            self.spend()
            if types and types[i][0] == 0:
                obj[field] = self.primitive(types[i][1])
            else:
                obj[field] = self.record()
        return obj

    def items(self, count):
        out = []
        while len(out) < count:
            v = self.record()
            if isinstance(v, _Nulls):
                self.spend(v.count)
                out += [None] * v.count
            else:
                self.spend()
                out.append(v)
        return out

    def array(self, oid, count, kind, extra):
        if count < 0 or count > LIMIT:
            raise SaveError("bad array length")
        if kind == 0:
            self.spend(count)
            out = [self.primitive(extra) for _ in range(count)]
        else:
            out = self.items(count)
        self.objects[oid] = out
        return out

    def record(self):
        kind = self.num("B")
        if kind == 12:  # library declaration, then the value it was declared for
            self.num("i")
            self.text()
            return self.record()
        if kind in (2, 3, 4, 5):
            oid, name = self.num("i"), self.text()
            fields = [self.text() for _ in range(self.count())]
            types = self.members(len(fields)) if kind in (4, 5) else None
            if kind in (3, 5):
                self.num("i")
            self.classes[oid] = (name, fields, types)
            return self.body(oid, name, fields, types)
        if kind == 1:
            oid, meta = self.num("i"), self.num("i")
            if meta not in self.classes:
                raise SaveError("class used before it was declared")
            return self.body(oid, *self.classes[meta])
        if kind == 6:
            oid = self.num("i")
            self.objects[oid] = s = self.text()
            return s
        if kind == 8:
            return self.primitive(self.num("B"))
        if kind == 9:
            return _Ref(self.num("i"))
        if kind == 10:
            return None
        if kind in (13, 14):
            return _Nulls(self.num("B") if kind == 13 else self.count())
        if kind == 15:
            oid, count, ptype = self.num("i"), self.count(), self.num("B")
            return self.array(oid, count, 0, ptype)
        if kind in (16, 17):
            oid, count = self.num("i"), self.count()
            return self.array(oid, count, 2, None)
        if kind == 7:
            oid, shape, rank = self.num("i"), self.num("B"), self.count()
            count = 1
            for _ in range(rank):
                count *= self.num("i")
            if shape >= 3:
                self.take(4 * rank)
            (t, extra), = self.members(1)
            return self.array(oid, count, 0 if t == 0 else 2, extra)
        raise SaveError(f"unknown record type {kind}")

    def count(self):
        n = self.num("i")
        if not 0 <= n <= LIMIT:
            raise SaveError("bad count")
        return n


def _plain(v, objects, seen):
    if isinstance(v, _Ref):
        v = objects.get(v.id)
    if not isinstance(v, (dict, list)):
        return v
    if id(v) in seen:
        return seen[id(v)]
    if isinstance(v, list):
        out = seen[id(v)] = []
        out.extend(_plain(x, objects, seen) for x in v)
        return out
    name = v["$class"]
    if "_items" in v and "_size" in v:  # List<T>
        items = _plain(v["_items"], objects, seen) or []
        out = seen[id(v)] = items[: v["_size"]]
        return out
    if name.startswith("System.Collections.Generic.Dictionary"):
        pairs = _plain(v.get("KeyValuePairs"), objects, seen) or []
        out = seen[id(v)] = {}
        for pair in pairs:
            key = pair.get("key")
            out[key if isinstance(key, (str, int, float)) else repr(key)] = pair.get("value")
        return out
    if set(v) == {"$class", "value__"}:  # enum
        return v["value__"]
    out = seen[id(v)] = {}
    for k, x in v.items():
        if k != "$class":
            out[k] = _plain(x, objects, seen)
    return out


def load(data):
    s = _Stream(data)
    if s.num("B") != 0:
        raise SaveError("not a .NET serialised file")
    root = s.num("i")
    s.take(12)
    try:
        while s.p < len(s.d) and s.d[s.p] != 11:
            s.record()
        return _plain(_Ref(root), s.objects, {})
    except RecursionError:
        raise SaveError("objects nested too deeply")
