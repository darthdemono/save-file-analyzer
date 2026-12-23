"""Binary layout of a GTA Vice City PC save (GTAMods wiki, "Saves (GTA VC)")."""
import struct

from lib.common import SaveError
from lib.gtavc_names import ACCENTS, GANGS, PEDTYPES, RADIO, VEHICLES, WEAPONS
from lib.gtavc_stats import FLOATS, INTS

SIZE = 201828

u32 = lambda d, p: struct.unpack_from("<I", d, p)[0]
i32 = lambda d, p: struct.unpack_from("<i", d, p)[0]
u16 = lambda d, p: struct.unpack_from("<H", d, p)[0]
f32 = lambda d, p: struct.unpack_from("<f", d, p)[0]


MODS = {}  # ids added by a vehicle loader, filled from the game folder of the save being read


def vehicle(model):
    if model in MODS:
        return f"{MODS[model]} (mod)"
    return VEHICLES[model - 130] if 130 <= model < 130 + len(VEHICLES) else f"model {model}"


def weapon(i):
    return WEAPONS[i] if 0 <= i < len(WEAPONS) and WEAPONS[i] else f"weapon {i}"


def gxt(raw):
    """UTF-16 text in the game's own character set."""
    out = ""
    for (c,) in struct.iter_unpack("<H", raw):
        if not c:
            break
        out += ACCENTS[c - 0x80] if 0x80 <= c < 0x80 + len(ACCENTS) else chr(c)
    return out


def blocks(d):
    if len(d) != SIZE or u32(d, len(d) - 4) != sum(d[:-4]) & 0xFFFFFFFF:
        raise SaveError("not a Vice City PC save, or its checksum does not match")
    out, p = [], 0
    while len(out) < 23:
        size = u32(d, p)
        out.append(d[p + 4 : p + 4 + size])
        p += 4 + size
    return out


def simple(b):
    y, mo, _, day, h, mi, s = struct.unpack_from("<7H", b, 0x30)
    k = 4 if u32(b, 0x54) != 1000 else 0  # the Steam build inserts one field here
    g = lambda off: b[off + k]
    script = 0xE8 + k
    globals_size = u32(b, script + 8)
    a = script + 12
    q = a + globals_size + 4 + 0x248
    running = [b[q + 4 + i * 0x88 + 8 : q + 4 + i * 0x88 + 16].split(b"\0")[0].decode("latin-1") for i in range(u32(b, q))]
    variables = struct.unpack_from(f"<{globals_size // 4}i", b, a)
    return {"mission": gxt(b[:0x30]), "saved": f"{day:02d}-{mo:02d}-{y} {h:02d}:{mi:02d}:{s:02d}",
            "steam": bool(k), "level": u32(b, 0x44), "camera": struct.unpack_from("<3f", b, 0x48),
            "clock": f"{g(0x5C):02d}:{g(0x60):02d}", "timer_ms": u32(b, 0x68 + k), "weather": u16(b, 0x88 + k),
            "interior": u32(b, 0xA4 + k), "radio": u32(b, 0xBC + k),
            "globals": len(variables), "globals_set": sum(1 for v in variables if v), "scripts": running}


def player(b):
    p = 8  # block: subblock size, player count, players
    ped = p + 0x0A
    slots = []
    for slot in range(10):
        at = ped + 0x408 + 0x18 * slot
        if u32(b, at):
            slots.append((slot, weapon(u32(b, at)), u32(b, at + 0xC)))
    return {"position": struct.unpack_from("<3f", b, ped + 0x34), "health": f32(b, ped + 0x354), "armour": f32(b, ped + 0x358),
            "weapons": slots, "stamina": f32(b, ped + 0x604), "max_wanted": u32(b, p + 0x6E2), "max_chaos": u32(b, p + 0x6E6),
            "model": b[p + 0x6EA : p + 0x6FF].split(b"\0")[0].decode("latin-1")}


def garages(b):
    s = b[4:]
    cars = []
    for i in range(48):
        at = 0x2C + 0x28 * i
        model = u32(s, at)
        if model:
            x, y, z = struct.unpack_from("<3f", s, at + 4)
            cars.append((i // 4 + 1, vehicle(model), s[at + 0x20], s[at + 0x21], u32(s, at + 0x1C), s[at + 0x25],
                         f"{x:.0f}, {y:.0f}"))
    return {"count": u32(s, 0), "free_bombs": u32(s, 4), "free_resprays": u32(s, 8), "cars": cars}


def vehicles(b):
    """Vehicles that were standing in the world; the stride depends on the kind."""
    counts, p, out = struct.unpack_from("<3I", b, 4), 16, []
    sizes = {0: 0x5E6, 1: 0x4CA, 5: 0x4F6}
    for _ in range(sum(counts)):
        kind, model = u32(b, p), u16(b, p + 4)
        if kind not in sizes:
            break
        x, y = struct.unpack_from("<2f", b, p + 0x0A + 0x34)
        out.append((vehicle(model), {0: "car", 1: "boat", 5: "bike"}[kind], f"{x:.0f}, {y:.0f}"))
        p += sizes[kind]
    return out


def pickups(b):
    types = {}
    for i in range(336):
        at = 4 + 0x34 * i
        kind = b[at + 0x2E]
        if kind:
            types[kind] = types.get(kind, 0) + 1
    return types


def gangs(b):
    out = []
    for i, name in enumerate(GANGS):
        at = 12 + 0x18 * i
        car = i32(b, at)
        guns = [weapon(u32(b, at + o)) for o in (0x10, 0x14) if u32(b, at + o)]
        out.append((name, vehicle(car) if car > 0 else "none", ", ".join(guns)))
    return out


def generators(b):
    total = u32(b, 16)
    rows = []
    for i in range(185):
        at = 32 + 0x2C * i
        if at + 0x2C > len(b):
            break
        model = i32(b, at)
        if model > 0 and u16(b, at + 0x28):
            x, y = struct.unpack_from("<2f", b, at + 4)
            rows.append((vehicle(model), f"{x:.0f}, {y:.0f}"))
    return {"total": total, "rows": rows}


def info(b):
    s = b[4:]
    return {"money": i32(s, 0), "packages": u32(s, 0x13), "packages_total": u32(s, 0x17), "infinite_run": bool(s[0x1B]),
            "fast_reload": bool(s[0x1C]), "fireproof": bool(s[0x1D]), "max_health": s[0x1E], "max_armour": s[0x1F],
            "jail_free": bool(s[0x20]), "free_health": bool(s[0x21]), "drive_by": bool(s[0x22])}


def stats(b):
    s = b[4:]
    out = {name: i32(s, off) for off, name in INTS.items()}
    out.update({name: round(f32(s, off), 1) for off, name in FLOATS.items()})
    progress, total = f32(s, 0x78), f32(s, 0x7C)
    listen = struct.unpack_from("<10f", s, 0x22B)
    return {"progress": progress, "progress_total": total, "percent": round(100 * progress / total, 1) if total else 0,
            "figures": out,
            "kills": [(PEDTYPES[i], v) for i, v in enumerate(struct.unpack_from("<23i", s, 0x18)) if v],
            "owned": [i for i, v in enumerate(s[0x190:0x19F]) if v],
            "best": [(i, v) for i, v in enumerate(struct.unpack_from("<23i", s, 0x1A3)) if v],
            "minigames": [(i, v) for i, v in enumerate(struct.unpack_from("<5i", s, 0x1FF)) if v],
            "last_key": s[0x21F:0x227].split(b"\0")[0].decode("latin-1"),
            "radio": [(RADIO[i], v / 3600000) for i, v in enumerate(listen) if v > 0]}


def decode(d):
    b = blocks(d)
    return {"world": simple(b[0]), "player": player(b[1]), "garages": garages(b[2]),
            "vehicles": vehicles(b[4]), "objects": u32(b[5], 4), "pickups": pickups(b[8]), "gangs": gangs(b[13]),
            "generators": generators(b[14]), "info": info(b[18]), "stats": stats(b[19])}


