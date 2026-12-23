"""Adobe AMF3 (published specification) read into plain dicts and lists."""
import struct

from lib.common import SaveError


class _Reader:
    def __init__(self, data):
        self.d, self.p, self.strings, self.objects, self.traits = data, 0, [], [], []

    def take(self, n):
        if n < 0 or self.p + n > len(self.d):
            raise SaveError("truncated AMF data")
        out = self.d[self.p:self.p + n]
        self.p += n
        return out

    def u29(self):
        value = 0
        for i in range(4):
            b = self.take(1)[0]
            if i == 3:
                return value << 8 | b
            value = value << 7 | b & 127
            if b < 128:
                return value
        raise SaveError("bad AMF integer")

    def string(self):
        head = self.u29()
        if not head & 1:
            return self.strings[head >> 1]
        s = self.take(head >> 1).decode("utf-8", "replace")
        if s:
            self.strings.append(s)
        return s

    def double(self):
        return struct.unpack(">d", self.take(8))[0]

    def value(self):
        kind = self.take(1)[0]
        if kind in (0, 1):
            return None
        if kind in (2, 3):
            return kind == 3
        if kind == 4:
            v = self.u29()
            return v - (1 << 29) if v & 0x10000000 else v
        if kind == 5:
            return self.double()
        if kind == 6:
            return self.string()
        head = self.u29()
        if not head & 1:
            return self.objects[head >> 1]
        size = head >> 1
        if kind in (7, 11, 12):
            out = self.take(size)
            self.objects.append(out)
            return out
        if size > len(self.d):
            raise SaveError("bad AMF count")
        if kind == 8:
            when = self.double()
            self.objects.append(when)
            return when
        if kind == 9:
            out, at = {}, len(self.objects)
            self.objects.append(out)
            while key := self.string():
                out[key] = self.value()
            dense = [self.value() for _ in range(size)]
            if not out:
                self.objects[at] = dense
                return dense
            out.update(enumerate(dense))
            return out
        if kind == 10:
            if not head & 2:
                external, dynamic, names = self.traits[head >> 2]
            else:
                external, dynamic, count = bool(head & 4), bool(head & 8), head >> 4
                if count > len(self.d):
                    raise SaveError("bad AMF count")
                self.string()
                names = [self.string() for _ in range(count)]
                self.traits.append((external, dynamic, names))
            if external:
                raise SaveError("externalizable AMF objects are not supported")
            out = {}
            self.objects.append(out)
            for name in names:
                out[name] = self.value()
            while dynamic and (key := self.string()):
                out[key] = self.value()
            return out
        if kind in (13, 14, 15, 16):
            self.take(1)
            out = []
            self.objects.append(out)
            if kind == 16:
                self.string()
                out += [self.value() for _ in range(size)]
            else:
                fmt = {13: ">i", 14: ">I", 15: ">d"}[kind]
                out += [struct.unpack(fmt, self.take(struct.calcsize(fmt)))[0] for _ in range(size)]
            return out
        if kind == 17:
            self.take(1)
            out = {}
            self.objects.append(out)
            for _ in range(size):
                key = self.value()
                out[str(key)] = self.value()
            return out
        raise SaveError(f"unknown AMF type {kind}")


def load(data):
    r = _Reader(data)
    try:
        return r.value()
    except (IndexError, RecursionError) as e:
        raise SaveError(f"not AMF3 data: {e!r}")
