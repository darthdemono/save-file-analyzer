"""Unreal Engine save files (GVAS), engine 5.4 and later property tags (full type names, flag byte)."""
import datetime, struct

from lib.common import SaveError

NATIVE = {"DateTime": "<q", "Timespan": "<q", "Guid": "16s", "Vector": "<3d", "Vector2D": "<2d", "Rotator": "<3d", "Quat": "<4d",
          "LinearColor": "<4f", "Color": "<4B", "IntPoint": "<2i", "IntVector": "<3i"}
NUMBERS = {"IntProperty": "<i", "Int64Property": "<q", "UInt32Property": "<I", "UInt64Property": "<Q", "Int16Property": "<h",
           "UInt16Property": "<H", "Int8Property": "<b", "FloatProperty": "<f", "DoubleProperty": "<d"}
TEXTUAL = ("StrProperty", "NameProperty", "ObjectProperty", "EnumProperty", "SoftObjectProperty")


class Gvas:
    raw_bytes, limit = False, 5000  # a reader that needs whole byte arrays or very long containers overrides these

    @classmethod
    def at(cls, data, pos):
        """A bare tagged-property stream with no save header, as found inside nested buffers."""
        g = cls.__new__(cls)
        g.d, g.p = data, pos
        return g

    def __init__(self, data):
        start = data.find(b"GVAS")
        if start < 0:
            raise SaveError("not an Unreal Engine save")
        self.d, self.p = data, start + 4
        try:
            self.save_version = self.take("<I")
            package = [self.take("<I") for _ in range(2 if self.save_version >= 3 else 1)]
            major, minor, patch, self.change = self.take("<H"), self.take("<H"), self.take("<H"), self.take("<I")
            self.engine, self.branch = f"{major}.{minor}.{patch}", self.string()
            self.take("<I")
            count = self.take("<I")  # not inline: `self.p +=` would read p before take() moves it
            self.p += count * 20
            self.class_name = self.string()
            if package[-1] >= 1012:
                self.p += 1  # serialization control byte
            elif package[-1] < 1000:
                raise SaveError("save from an older engine layout than this reader handles")
        except (struct.error, IndexError):
            raise SaveError("truncated Unreal save header")

    def take(self, fmt):
        v = struct.unpack_from(fmt, self.d, self.p)
        self.p += struct.calcsize(fmt)
        return v[0] if len(v) == 1 else v

    def string(self):
        size = self.take("<i")
        if not -100_000 < size < 100_000:
            raise SaveError("bad string length")
        raw = self.d[self.p : self.p + (size if size >= 0 else -size * 2)]
        self.p += len(raw)
        return raw.decode("utf-8" if size >= 0 else "utf-16-le", "replace").rstrip("\0")

    def type_name(self):
        name, count = self.string(), self.take("<i")
        if not 0 <= count < 8:
            raise SaveError("bad property type")
        return name, [self.type_name() for _ in range(count)]

    def properties(self, end=None):
        """{name: value} up to the None terminator. Stops quietly at anything it cannot follow."""
        out = {}
        end = end or len(self.d)
        try:
            while self.p < end - 4:
                name = self.string()
                if name in ("None", ""):
                    break
                kind = self.type_name()
                size, flags = self.take("<i"), self.take("<B")
                if flags & 0x01:
                    self.take("<i")
                if flags & 0x02:
                    self.p += 16
                stop = self.p + size
                if not 0 <= size <= len(self.d) - self.p:
                    raise SaveError("property runs past the file")
                out[name] = bool(flags & 0x10) if kind[0] == "BoolProperty" else self.value(kind, stop, flags)
                self.p = stop
        except (SaveError, struct.error, IndexError, RecursionError):
            out["(stopped)"] = f"parse stopped at byte {self.p}"
        return out

    def value(self, kind, stop, flags):
        name, inner = kind
        if name in NUMBERS:
            return self.take(NUMBERS[name])
        if name in TEXTUAL:
            return self.string()
        if name == "ByteProperty":
            return self.string() if inner else self.take("<B")
        if name == "StructProperty":
            return self.struct(inner[0][0] if inner else "", stop, flags & 0x08)
        if name in ("ArrayProperty", "SetProperty"):
            if name == "SetProperty":
                self.take("<i")
            count = self.take("<i")
            if inner[0][0] == "ByteProperty":
                return self.d[self.p : self.p + count] if self.raw_bytes else f"{count:,} bytes"
            return [self.element(inner[0], stop) for _ in range(min(count, self.limit))]
        if name == "MapProperty":
            self.take("<i")
            count = self.take("<i")
            return {str(self.element(inner[0], stop)): self.element(inner[1], stop) for _ in range(min(count, self.limit))}
        return f"{stop - self.p:,} bytes of {name}"

    def element(self, kind, stop):
        if kind[0] == "BoolProperty":
            return bool(self.take("<B"))
        if kind[0] == "ByteProperty":
            return self.take("<B")
        return self.value(kind, stop, 0)

    def struct(self, name, stop, native):
        if name in NATIVE:
            v = self.take(NATIVE[name])
            if name == "DateTime":
                return (datetime.datetime(1, 1, 1) + datetime.timedelta(microseconds=v // 10)).strftime("%d-%m-%Y %H:%M") if v else ""
            if name == "Guid":
                return v.hex()
            return list(v) if isinstance(v, tuple) else v
        if native:
            return f"{stop - self.p:,} bytes of {name}"
        return self.properties()


def flatten(value, prefix=""):
    """(path, scalar) pairs of nested properties."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield from flatten(v, f"{prefix}.{k}" if prefix else str(k))
    elif isinstance(value, list):
        if value and all(not isinstance(x, (dict, list)) for x in value):
            yield prefix, ", ".join(str(x) for x in value[:40])
        for i, v in enumerate(value if any(isinstance(x, (dict, list)) for x in value) else []):
            yield from flatten(v, f"{prefix}[{i}]")
    else:
        yield prefix, value
