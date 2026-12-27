"""Item catalogue from Rebel Galaxy's own DATA.PAK: commodities, ships and equipment.

The save stores prices by commodity number only and no shop stock, so names and
what each kind of station sells come from the installed game. Optional: without
the game files the reports fall back to numbers."""
import glob, mmap, os, re, struct, zlib
from functools import lru_cache

PATHS = ("~/Games/RebelGalaxy/PAKS/DATA.PAK", "~/.steam/steam/steamapps/common/RebelGalaxy/PAKS/DATA.PAK",
         "/mnt/*/SteamLibrary/steamapps/common/RebelGalaxy/PAKS/DATA.PAK")


def tag(name):
    v = len(name)
    for c in name:
        v = (((v << 5) | (v >> 27)) ^ ord(c)) & 0xFFFFFFFF
    return v


EVENT = 242883988  # node tag of one station event
KEYS = {tag(k): k for k in ("NAME", "DISPLAY_NAME", "DESCRIPTION", "PRICE", "BASE_PRICE", "FACTION", "CLASS", "SPEED")}
ID, MAKER = 0x00000164, 0x24E657D2


def parse(b):
    """Root node of a version 6 DAT as (tag, properties, children)."""
    u32 = lambda o: struct.unpack_from("<I", b, o)[0]
    strings, o = {}, 5
    for _ in range(u32(1)):
        size = struct.unpack_from("<H", b, o + 4)[0]
        strings[u32(o)] = b[o + 6 : o + 6 + size].decode("utf-8", "replace")
        o += 6 + size

    def node(o):
        name, count = u32(o), u32(o + 4)
        o, props = o + 8, {}
        for _ in range(count):
            key, kind = u32(o), u32(o + 4)
            o += 8
            if kind in (3, 7):
                value = struct.unpack_from("<d" if kind == 3 else "<q", b, o)[0]
                o += 8
            else:
                value = struct.unpack_from("<f" if kind == 2 else "<i" if kind == 1 else "<I", b, o)[0]
                o += 4
                if kind in (5, 8):
                    value = strings.get(value, value)
            props[KEYS.get(key, key)] = value
        children, total, o = [], u32(o), o + 4
        for _ in range(total):
            child, o = node(o)
            children.append(child)
        return (name, props, children), o

    return node(o)[0]


def entries(path):
    """Every parsed DAT in the archive whose file name matters here."""
    with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
        tail = m[-12_000_000:]
        for hit in re.finditer(rb"(?:[A-Z0-9_ \-]\x00){3,}", tail):
            for k in (hit.start(), hit.start() + 2):
                size = struct.unpack_from("<H", tail, k - 2)[0] if k >= 2 else 0
                raw = tail[k : k + 2 * size]
                if not 0 < size < 200 or len(raw) != 2 * size:
                    continue
                name = raw.decode("utf-16le", "replace")
                if not re.fullmatch(r"[A-Z0-9_ \-]+\.DAT", name):
                    continue
                offset = struct.unpack_from("<I", tail, k + 2 * size)[0]
                try:
                    usize, csize = struct.unpack_from("<II", m, offset)
                    data = zlib.decompress(m[offset + 8 : offset + 8 + csize]) if csize else m[offset + 8 : offset + 8 + usize]
                    if data[:1] == b"\x06":
                        yield name, parse(data)
                except (zlib.error, struct.error, IndexError, RecursionError):
                    pass
                break


@lru_cache(maxsize=None)
def catalogue():
    """{"commodities": {number: (name, base price)}, "items": [...]} or None without the game."""
    path = next((p for pattern in PATHS for p in glob.glob(os.path.expanduser(pattern))), None)
    if not path:
        return None
    commodities, items = {}, {}
    names = {"government": {}, "economy": {}, "event": {}}
    for name, (_, _, children) in entries(path):
        for tag_, props, sub in children:
            kind = name[:-4].lower()
            if kind in ("government", "economy") or (name.startswith("EVENT") and tag_ == EVENT):
                if ID in props and "NAME" in props:
                    names["event" if tag_ == EVENT else kind].setdefault(props[ID], props["NAME"])
                continue
            if name == "COMMODITIES.DAT" and ID in props and "NAME" in props:
                commodities.setdefault(props[ID], (props["NAME"], props.get("BASE_PRICE")))
                continue
            factions = [c[1]["FACTION"] for c in sub if "FACTION" in c[1]]
            if factions and "PRICE" in props and "NAME" in props:
                items.setdefault((name, props["NAME"]), {
                    "group": name.rsplit(".", 1)[0].replace("_", " ").title(), "name": props["NAME"],
                    "maker": props.get(MAKER, ""), "id": props.get(ID), "price": props["PRICE"], "sellers": factions,
                    "about": str(props.get("DESCRIPTION", ""))})
    return {"commodities": commodities, "items": list(items.values()), **names}
