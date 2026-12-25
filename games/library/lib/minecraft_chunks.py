"""What the Anvil region files hold: blocks, biomes, structures, containers and creatures, per dimension.
Chunks in the 1.16+ paletted layout are counted; older numeric-id chunks and LZ4 chunks are reported as skipped."""
import glob, gzip, json, os, struct, zlib
from collections import Counter

from lib import nbt
from lib.common import SaveError

AIR = {"minecraft:air", "minecraft:cave_air", "minecraft:void_air"}


def chunks(path, skipped):
    """Every chunk of one region file as parsed NBT."""
    with open(path, "rb") as fh:
        data = fh.read()
    for i in range(0, 4096, 4):
        offset = int.from_bytes(data[i : i + 3], "big") * 4096
        if not offset:
            continue
        try:
            size, how = struct.unpack_from(">IB", data, offset)
            body = data[offset + 5 : offset + 4 + size]
            if how & 128:  # too big for the region file
                x, z = (int(v) for v in os.path.basename(path).split(".")[1:3])
                slot = i // 4
                with open(os.path.join(os.path.dirname(path), f"c.{x * 32 + slot % 32}.{z * 32 + slot // 32}.mcc"), "rb") as fh:
                    body = fh.read()
                how &= 127
            if how not in (1, 2, 3):
                skipped["unknown compression"] += 1
                continue
            yield nbt.load(gzip.decompress(body) if how == 1 else zlib.decompress(body) if how == 2 else body)
        except (SaveError, OSError, EOFError, ValueError, struct.error, zlib.error, IndexError):
            skipped["unreadable"] += 1


def paletted(box, size, floor):
    """{palette index: how many of the `size` cells use it}."""
    palette, data = box.get("palette") or [], box.get("data")
    if len(palette) == 1 or not data:
        return {0: size} if palette else {}
    bits = max(floor, (len(palette) - 1).bit_length())
    mask, shifts = (1 << bits) - 1, range(0, 64 // bits * bits, bits)
    out = [0] * (mask + 1)
    left = size
    for long in data:
        long &= 0xFFFFFFFFFFFFFFFF
        for s in shifts[:left]:
            out[long >> s & mask] += 1
        left -= len(shifts)
        if left <= 0:
            break
    return {i: n for i, n in enumerate(out[: len(palette)]) if n}


def _stacks(items, into):
    for s in items if isinstance(items, list) else []:  # mods store other shapes under the same names
        if not isinstance(s, dict):
            continue
        s = s["item"] if isinstance(s.get("item"), dict) else s
        count = s.get("count", s.get("Count", 1))
        if isinstance(s.get("id"), str) and isinstance(count, int):
            into[s["id"]] += count


def _text(value):
    """A sign line or custom name: plain string, or the JSON text component older versions stored."""
    if isinstance(value, str) and value[:1] in '{"[':
        try:
            value = json.loads(value)
        except ValueError:
            return value
    if isinstance(value, dict):
        return value.get("text", value.get("", "")) + "".join(map(_text, value.get("extra", [])))
    return "".join(map(_text, value)) if isinstance(value, list) else str(value or "")


def _empty():
    return {"full": 0, "partial": 0, "inhabited": 0, "blocks": Counter(), "biomes": Counter(), "structures": Counter(),
            "structureAt": [], "blockEntities": Counter(), "stored": Counter(), "unopened": Counter(), "spawners": Counter(),
            "signs": [], "entities": Counter(), "named": [], "villagers": Counter()}


def _chunk(c, d):
    level = c.get("Level", c)
    if not str(level.get("Status", "full")).endswith("full"):
        d["partial"] += 1
        return
    d["full"] += 1
    d["inhabited"] += level.get("InhabitedTime", 0)
    for sec in level.get("sections") or level.get("Sections") or []:
        states = sec.get("block_states") or {"palette": sec.get("Palette"), "data": sec.get("BlockStates")}
        palette = states.get("palette") or []
        if palette and not (len(palette) == 1 and palette[0]["Name"] in AIR):
            for i, n in paletted(states, 4096, 4).items():
                if palette[i]["Name"] not in AIR:
                    d["blocks"][palette[i]["Name"]] += n
        biomes = sec.get("biomes") or {}
        for i, n in paletted(biomes, 64, 1).items():
            d["biomes"][biomes["palette"][i]] += n
    structures = level.get("structures") or level.get("Structures") or {}
    for name, start in (structures.get("starts") or structures.get("Starts") or {}).items():
        if start.get("id") != "INVALID":
            d["structures"][name] += 1
            d["structureAt"].append((name, start.get("ChunkX", level.get("xPos", 0)) * 16, start.get("ChunkZ", level.get("zPos", 0)) * 16))
    for e in level.get("block_entities") or level.get("TileEntities") or []:
        kind = e.get("id", "?")
        d["blockEntities"][kind] += 1
        if e.get("LootTable"):
            d["unopened"][e["LootTable"]] += 1
        _stacks(e.get("Items"), d["stored"])
        _stacks([e["item"]] if isinstance(e.get("item"), dict) else [], d["stored"])
        spawn = e.get("SpawnData")
        spawned = (spawn.get("entity") or spawn).get("id") if isinstance(spawn, dict) else None
        if spawned:
            d["spawners"][spawned] += 1
        lines = [_text(t) for side in ("front_text", "back_text") for t in (e.get(side) or {}).get("messages", [])]
        lines += [_text(e.get(f"Text{n}")) for n in range(1, 5)]
        if any(lines):
            d["signs"].append((" / ".join(x for x in lines if x), e.get("x"), e.get("y"), e.get("z")))


def _entity(e, d):
    d["entities"][e.get("id", "?")] += 1
    if e.get("CustomName"):
        pos = e.get("Pos") or [0, 0, 0]
        d["named"].append((_text(e["CustomName"]), e.get("id"), *(round(v) for v in pos)))
    villager = e.get("VillagerData")
    if villager and e.get("id") == "minecraft:villager":
        d["villagers"][(villager.get("profession", "?"), villager.get("level", 1))] += 1
    for rider in e.get("Passengers") or []:
        _entity(rider, d)


def scan(world):
    """({dimension folder: figures}, {why: chunks skipped})."""
    out, skipped = {}, Counter()
    for path in sorted(glob.glob(os.path.join(glob.escape(str(world)), "**", "r.*.mca"), recursive=True)):
        folder = os.path.dirname(path)
        kind, dim = os.path.basename(folder), os.path.relpath(os.path.dirname(folder), world)
        if kind not in ("region", "entities"):
            continue
        d = out.setdefault("overworld" if dim == "." else dim, _empty())
        for c in chunks(path, skipped):
            if kind == "region":
                _chunk(c, d)
            for e in c.get("Entities") or c.get("Level", {}).get("Entities") or []:
                _entity(e, d)
    return out, dict(skipped)
