"""Shadow of the Tomb Raider PC saves (saveN.dat): zlib stream of a 4 MiB block, same family as the 2013 game.

Header and block framing follow asilz/TombRaiderSaveEditor (written for Rise; facts only, see notes/format.md).
The offsets and the collectible columns were identified here from public saves: the found count never passes the
total, totals agree between players, and region by region they match published collectible lists."""
import hashlib, os, re, struct, zlib

from lib.common import SaveError, base, blob, bullets, duration, find as files, table

NAME = "Shadow of the Tomb Raider"
SUFFIXES = (".dat",)
_TAIL = "Documents/Shadow of the Tomb Raider"
ROOTS = (f"/mnt/*/Backup/{_TAIL}", f"/mnt/*/{_TAIL}", f"~/{_TAIL}",
         f"~/Games/Heroic/Prefixes/*/drive_c/users/*/{_TAIL}", f"~/Games/Heroic/Prefixes/default/*/drive_c/users/*/{_TAIL}",
         f"~/Games/Heroic/Prefixes/default/*/pfx/drive_c/users/*/{_TAIL}",
         f"~/Games/SteamLibrary/steamapps/compatdata/750920/pfx/drive_c/users/steamuser/{_TAIL}",
         f"~/.local/share/Steam/steamapps/compatdata/750920/pfx/drive_c/users/steamuser/{_TAIL}")
SIZE = 0x400000
INFO_AT = 49104
REGIONS_AT, REGION_SIZE = 33896, 272  # inside block 16: a count, then one record per region
FOUND, TOTAL = 11, 31  # word numbers inside a region record, 20 counters each
CATEGORIES = {0: "Relics", 1: "Documents", 2: "Survival caches", 3: "Murals", 4: "Monoliths", 6: "Crypts",
              8: "Treasure chests", 11: "Challenge tombs", 7: "Archivist maps", 5: "Explorer backpacks"}
REGIONS = {0xB02CF2FD: "Cozumel", 0xD65AE5D8: "Peruvian Jungle", 0x838BAE8C: "Kuwaq Yaku", 0x8C0D7019: "Trial of the Eagle",
           0x96135833: "Head of the Serpent", 0xC5B30CDB: "Paititi (the Hidden City)", 0xB06345B4: "Cenote",
           0xC92877A7: "Porvenir Oil Fields", 0x8D2E7B5C: "Mission of San Juan"}
NOT_A_PLACE = 0x26694CD8  # holds counters of its own that do not behave like a region
STATES = ("not started", "active", "passed", "failed")


def find(roots):
    return [p for p in files(roots, SUFFIXES) if re.fullmatch(r"save\d+\.dat", os.path.basename(p))]


def blocks(d):
    """(kind, bytes including the 4-byte head) of every block after the size word."""
    size = struct.unpack_from("<I", d, INFO_AT)[0] & 0xFFFFFF
    p, end = INFO_AT + 4, INFO_AT + 4 + size
    if not size or end > len(d):
        raise SaveError("not a Shadow of the Tomb Raider save layout")
    while p + 4 <= end:
        head = struct.unpack_from("<I", d, p)[0]
        length = head >> 6 & 0x3FFFFFC
        if length < 4 or p + length > end:
            raise SaveError(f"broken block at byte {p}")
        yield head & 255, d[p : p + length]
        p += length


def regions(body):
    if len(body) < REGIONS_AT + 4:
        raise SaveError("region block is too short")
    count = struct.unpack_from("<I", body, REGIONS_AT)[0]
    if count > 64 or REGIONS_AT + 4 + count * REGION_SIZE > len(body):
        raise SaveError("region block is not laid out as expected")
    out = []
    for i in range(count):
        w = struct.unpack_from(f"<{REGION_SIZE // 4}I", body, REGIONS_AT + 4 + i * REGION_SIZE)
        found = {name: w[FOUND + slot] for slot, name in CATEGORIES.items()}
        total = {name: w[TOTAL + slot] for slot, name in CATEGORIES.items()}
        if w[1] != NOT_A_PLACE and any(total.values()):
            if any(found[k] > total[k] for k in total):
                raise SaveError("collectible counters are not laid out as expected")
            out.append({"id": w[1], "name": REGIONS.get(w[1], f"region with no known name ({w[1]:08x})"),
                        "found": found, "total": total})
    return out


def objectives(body):
    """[state] of every mission objective; names are not in the save."""
    if len(body) < 24:
        return []
    count = struct.unpack_from("<I", body, 16)[0]
    if 24 + 28 * count > len(body):
        return []
    states = [struct.unpack_from("<I", body, 28 + 28 * i)[0] for i in range(count)]
    return states if all(s < len(STATES) for s in states) else []


def unlocks(body):
    """Numbers of the trait flags that are on (value 3); skills, upgrades and other unlocks share this list."""
    if len(body) < 32 + 1024 or struct.unpack_from("<I", body, 16)[0] != 1:
        return None
    flags = body[32 : 32 + 1024]
    return [i for i, v in enumerate(flags) if v == 3] if max(flags) <= 3 else None


def read(path):
    try:
        d = zlib.decompressobj().decompress(blob(path), SIZE)
    except zlib.error as e:
        raise SaveError(f"not a Shadow of the Tomb Raider save: {e}") from e
    if len(d) != SIZE:
        raise SaveError("not a Shadow of the Tomb Raider save (wrong unpacked size)")
    year, _, month, _, day, hour, minute, second = struct.unpack_from("<HHBBBBBB", d, 8)
    seconds, area = struct.unpack_from("<II", d, 24)
    percent = struct.unpack_from("<f", d, 40)[0]
    if not (1 <= month <= 12 and 0 <= percent <= 100):
        raise SaveError("not a Shadow of the Tomb Raider save header")
    first = {}
    for kind, body in blocks(d):
        first.setdefault(kind, body)
    if 16 not in first:
        raise SaveError("save has no region block")
    checkpoint = re.findall(rb"[a-z][a-z0-9_]{3,60}(?=\x00)", first.get(7, b""))
    return {"path": str(path), "saved": f"{day:02d}-{month:02d}-{year} {hour:02d}:{minute:02d}:{second:02d}",
            "seconds": seconds, "percent": percent, "difficulty": d[48], "region": REGIONS.get(area),
            "area": checkpoint[0].decode() if checkpoint else None, "regions": regions(first[16]),
            "objectives": objectives(first.get(15, b"")), "unlocks": unlocks(first.get(17, b""))}


def totals(m):
    return {name: (sum(r["found"][name] for r in m["regions"]), sum(r["total"][name] for r in m["regions"]))
            for name in CATEGORIES.values()}


def md(m):
    sums, goals = totals(m), m["objectives"]
    L = [f"# {NAME}: {base(m['path'])}", "", "## At a glance", ""]
    L += bullets([("Game completion", f"{m['percent']:.2f} %"), ("Play time", duration(m["seconds"])),
                  ("Saved (clock of the machine that played)", m["saved"]),
                  ("Current place", " ".join(filter(None, (m["region"], f"(`{m['area']}`)" if m["area"] else None))) or None),
                  ("Difficulty setting", f"number {m['difficulty']} (which name it stands for is not verified)"),
                  ("Story and side objectives passed", f"{goals.count(2):,} of {len(goals):,} entries" if goals else None),
                  ("Skill, upgrade and unlock flags on", len(m["unlocks"]) if m["unlocks"] is not None else None)]
                 + [(name, f"{found} of {total}") for name, (found, total) in sums.items()])
    L += ["## Collectibles by region", "", "Found of total, as the save itself counts them. A dash means the region has none.", ""]
    names = list(CATEGORIES.values())
    L += table(["Region", *names], [[r["name"], *[f"{r['found'][n]}/{r['total'][n]}" if r["total"][n] else "-" for n in names]]
                                   for r in m["regions"]])
    missing = [(r["name"], n, r["total"][n] - r["found"][n]) for r in m["regions"] for n in names if r["total"][n] > r["found"][n]]
    done = [r["name"] for r in m["regions"] if r["found"] == r["total"]]
    L += ["## Still to find", ""] + table(["Region", "Kind", "Left"], missing)
    L += ["## Finished regions", "", ", ".join(done) or "none yet", ""]
    if goals:
        L += ["## Objectives", "", "The save keeps objectives as numbered entries with a state; their names are not in it.", ""]
        L += table(["State", "Entries"], [(name, goals.count(i)) for i, name in enumerate(STATES)])
    L += ["## Not decoded", "",
          "Weapons, weapon upgrades by name, ammunition, resources, outfits, skill names, document and relic names, "
          "challenges, side mission names. The skill and upgrade flags are counted but cannot be named without the game's "
          "tables. Challenge tombs are labelled from their total of nine; their split between regions differs from "
          "published lists, so treat that column as probable.", ""]
    if m["unlocks"]:
        L += ["<details>", "<summary>Numbers of the flags that are on</summary>", "", ", ".join(map(str, m["unlocks"])), "",
              "</details>", ""]
    return L


def row(m):
    folder = os.path.basename(os.path.dirname(m["path"]))  # an account id: hashed, never printed
    run = "Profile " + hashlib.sha1(folder.encode()).hexdigest()[:4]
    cols = {"Completion %": round(m["percent"], 2), "Play minutes": m["seconds"] // 60}
    cols.update({name: found for name, (found, _) in totals(m).items()})
    cols.update({"Objectives passed": m["objectives"].count(2), "Unlock flags": len(m["unlocks"] or []),
                 "Place": m["region"] or m["area"]})
    return run, cols


def seen(m):
    return {"Places": [p for p in [m["region"] or m["area"]] if p],
            "Finished regions": [r["name"] for r in m["regions"] if r["found"] == r["total"]]}
