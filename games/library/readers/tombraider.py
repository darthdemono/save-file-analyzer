"""Tomb Raider (2013) PC saves (saveN.dat, lastcamp.dat): a zlib stream of one large block.

Sources, facts only (see notes/format.md): asilz/TombRaiderSaveEditor, written for the sequel, for the
header, chunk framing and objective states; DnitCopilot/Arsenal-TR2013 for the inventory, ammunition and
weapon upgrade layout and names. Only what agrees with this game's saves is reported."""
import os, re, struct, zlib

from lib.common import SaveError, base, blob, bullets, duration, find as files, table

NAME = "Tomb Raider (2013)"
SUFFIXES = (".dat",)
ROOTS = ("/mnt/*/Backup/Documents/Tomb Raider", "/mnt/*/Documents/Tomb Raider", "~/Documents/Tomb Raider",
         "~/Games/Heroic/Prefixes/default/*/pfx/drive_c/users/steamuser/Documents/Tomb Raider")
SIZE_AT, FIRST = 8520, 8524
KINDS = {4: "object zone", 5: "placed object", 7: "checkpoint", 8: "yes/no flags", 9: "counters", 10: "decimal values",
         11: "stream layers", 13: "customisation", 14: "action graph", 15: "player data", 16: "level", 17: "story objectives",
         18: "loaded areas", 19: "kind 19"}
# fixed places in the unpacked file, inside the checkpoint block
GUARD_AT, INVENTORY_AT, RESOURCES_AT = 0x24C0, 0x24D8, 0x2670
# weapon, models by item id, reserve ammunition id, upgrades as (name, lowest model level that takes it)
WEAPONS = (
    ("Bow", {15: "Makeshift Longbow", 66: "Recurve Bow", 275: "Jonah's Compound Bow", 276: "Competition Bow"}, 0x8863BA99,
     (("Napalm Arrows", 3), ("Penetrating Arrows", 4), ("Key Ring Trigger", 2), ("Stabilizing Weight", 4),
      ("Wrapped String", 1), ("Plaited String", 3), ("Reinforced Limbs", 1), ("Rope Arrows", 1), ("Fire Arrows", 1),
      ("Explosive Arrows", 4))),
    ("Pistol", {247: "Semi-Auto Pistol", 67: "Tactical Pistol", 277: "Magnum"}, 0xB62B6E6C,
     (("Muzzle Brake", 1), ("Vented Slide", 1), ("Rapid Fire", 1), ("Improved Magazine", 2), ("Ergonomic Grip", 2),
      ("Extended Mag", 1), ("High-Capacity Mag", 3), ("Polished Barrel", 3), ("Burst Fire", 1), ("Silencer", 2))),
    ("Rifle", {248: "WWII Submachine Gun", 272: "Assault Rifle", 70: "Commando Rifle"}, 0x5C522579,
     (("Grenade Launcher", 1), ("Muzzle Brake", 1), ("Polished Ejector", 1), ("Double Mag", 1), ("Padded Stock", 1),
      ("High-Capacity Mag", 1), ("Reinforced Barrel", 2), ("Match-Grade Barrel", 3), ("Scope", 3), ("Silencer", 3),
      ("Fragmentation Grenades", 2))),
    ("Shotgun", {68: "Trench Shotgun", 273: "Pump-Action Shotgun", 274: "Combat Shotgun"}, 0xA230E397,
     (("Polished Bolt", 1), ("Shell Mag", 2), ("Padded Grip", 1), ("Modified Receiver", 3), ("Reinforced Barrel", 1),
      ("Drum Mag", 3), ("Wrapped Stock", 2), ("Choke", 1), ("Incendiary Shells", 2))),
)
ROPE_ASCENDER = 704
SALVAGE = 0x8720EBCE  # inferred: the one unnamed resource that grows as the story goes on
# inferred from the internal names and the order of the story
PLACES = (("cine_chaos_beach", "Opening beach cutscene"), ("survival_den", "Survival Den (opening caves)"),
          ("oceanvista", "First view of the sea after the caves"), ("ac_", "Coastal Forest"),
          ("connector_acmain", "Passage from Coastal Forest to the mountain climb"), ("mountain_climb_to", "Passage from the climb to the village"),
          ("mountain_climb", "Mountain climb"), ("vh_", "Mountain Village"))
PASSED = 2


def find(roots):
    return [p for p in files(roots, SUFFIXES) if re.fullmatch(r"(save\d+|lastcamp)\.dat", os.path.basename(p))]


def names(data):
    return [m.decode() for m in re.findall(rb"[a-z][a-z0-9_]{3,60}(?=\x00)", data)]


def place(area):
    return next((label for prefix, label in PLACES if area and area.startswith(prefix)), "")


def pairs(d, at, step, limit):
    """Count-prefixed list of (id, quantity): ids from at + step, quantities after them."""
    count = struct.unpack_from("<I", d, at)[0]
    if count > limit:
        return []
    if step == 4:  # inventory: one array of ids, one of quantities
        return [(struct.unpack_from("<I", d, at + 8 + 4 * i)[0], struct.unpack_from("<I", d, at + 208 + 4 * i)[0]) for i in range(count)]
    return [struct.unpack_from("<II", d, at + 4 + 8 * i) for i in range(count)]


def player(body):
    """The 40 weapon upgrade flags and the game's own upgrade counters, or None if the layout differs."""
    if len(body) != 0x22C:
        return None
    flags = body[0x4B : 0x4B + 40]
    total, *parts = (struct.unpack_from("<H", body, at)[0] for at in (0x21A, 0x21C, 0x222, 0x224))
    if max(flags) > 1 or total != sum(parts):
        return None
    return {"flags": [bool(f) for f in flags], "total": total, "bought": parts[-1]}


def objectives(body):
    if len(body) < 0x14 or 0x14 + 8 * struct.unpack_from("<I", body, 0x10)[0] != len(body):
        return []
    return [struct.unpack_from("<II", body, at) for at in range(0x14, len(body), 8)]


def read(path):
    try:
        d = zlib.decompressobj().decompress(blob(path))
    except zlib.error as e:
        raise SaveError(f"not a Tomb Raider save: {e}") from e
    if len(d) < FIRST + 16:
        raise SaveError("too short for a Tomb Raider save")
    year, _, month, _, day, hour, minute, second = struct.unpack_from("<HHBBBBBB", d, 8)
    seconds = struct.unpack_from("<I", d, 24)[0]
    percent = struct.unpack_from("<f", d, 36)[0]
    end = FIRST + struct.unpack_from("<I", d, SIZE_AT)[0]
    if not FIRST < end <= len(d) or not 0 <= percent <= 100:
        raise SaveError("not a Tomb Raider (2013) save layout")
    p, chunks = FIRST, []
    while p + 4 <= end:
        head = struct.unpack_from("<I", d, p)[0]
        size = head >> 6 & 0x3FFFFFC
        if size < 4:
            raise SaveError(f"broken block at byte {p}")
        chunks.append((head & 255, d[p : p + size]))
        p += size
    first = {}
    for kind, body in chunks:
        first.setdefault(kind, body)
    checkpoint = names(first.get(7, b""))
    levels = {s for kind, body in chunks if kind == 16 for s in names(body)}
    # some name buffers keep the tail of an earlier, longer name
    levels = sorted(s for s in levels if not any(o != s and o.endswith(s) for o in levels))
    items, resources = [], []
    if end > RESOURCES_AT + 4 + 8 * 64 and struct.unpack_from("<II", d, GUARD_AT) == (1, 18):
        items, resources = pairs(d, INVENTORY_AT, 4, 50), pairs(d, RESOURCES_AT, 8, 64)
    counts = {}
    for kind, body in chunks:
        c = counts.setdefault(kind, [0, 0])
        c[0] += 1
        c[1] += len(body)
    return {"path": str(path), "saved": f"{day:02d}-{month:02d}-{year} {hour:02d}:{minute:02d}:{second:02d}",
            "seconds": seconds, "percent": percent, "difficulty": d[40], "level": checkpoint[0] if checkpoint else None,  # the rest of the buffer is stale text
            "levels": levels, "items": items, "resources": resources, "player": player(first.get(15, b"")),
            "objectives": objectives(first.get(17, b"")),
            "blocks": [(k, KINDS.get(k, f"kind {k}"), c, b) for k, (c, b) in sorted(counts.items())]}


def arsenal(m):
    """Per weapon: name, held model or None, rounds loaded, reserve, [(upgrade, fitted, model needed)]."""
    items, resources, at, out = dict(m["items"]), dict(m["resources"]), 0, []
    flags = m["player"]["flags"] if m["player"] else [False] * 40
    for weapon, models, ammo, upgrades in WEAPONS:
        held = next((i for i in models if i in items), None)
        needed = list(models.values())
        out.append((weapon, models.get(held), items.get(held), resources.get(ammo),
                    [(name, flags[at + i], needed[level - 1]) for i, (name, level) in enumerate(upgrades)], needed))
        at += len(upgrades)
    return out


def details(summary, lines):
    return ["<details>", f"<summary>{summary}</summary>", "", *lines, "</details>", ""]


def md(m):
    guns, goals = arsenal(m), m["objectives"]
    passed = sum(state == PASSED for _, state in goals)
    held = [(w, model) for w, model, *_ in guns if model]
    fitted = sum(done for *_, ups, _ in guns for _, done, _ in ups)
    difficulty = f"{m['difficulty']} (probably Normal; inferred from the menu order)" if m["difficulty"] == 1 else m["difficulty"]
    area = f"{place(m['level'])} (`{m['level']}`)" if place(m["level"]) else m["level"]
    salvage = dict(m["resources"]).get(SALVAGE)
    L = [f"# {NAME}: {base(m['path'])}", "", "## At a glance", ""]
    L += bullets([("Game completion", f"{m['percent']:.2f} %"), ("Play time", duration(m["seconds"])),
                  ("Saved (clock of the machine that played)", m["saved"]), ("Difficulty setting", difficulty), ("Current area", area),
                  ("Story objectives passed", f"{passed} of {len(goals)}" if goals else None),
                  ("Weapons carried", f"{len(held)} of {len(guns)}: " + ", ".join(model for _, model in held) if held else None),
                  ("Weapon upgrades fitted", f"{fitted} of {sum(len(g[4]) for g in guns)}" if m["player"] else None),
                  ("Salvage in hand (inferred)", salvage),
                  ("Rope ascender", ("carried" if ROPE_ASCENDER in dict(m["items"]) else "not yet") if m["items"] else None)])
    if m["items"]:
        L += ["## Weapons", ""]
        L += table(["Weapon", "Model carried", "Loaded", "In reserve", "Upgrades", "Later models"],
                   [(weapon, model or "not yet found", "-" if loaded is None else loaded, reserve if model and reserve is not None else "-",
                     f"{sum(done for _, done, _ in ups)} of {len(ups)}",
                     ", ".join(models[models.index(model) + 1 if model else 0 :]) or "none")
                    for weapon, model, loaded, reserve, ups, models in guns])
    else:
        L += ["## Weapons", "", "The inventory in this save is not laid out as expected, so it is left out.", ""]
    if m["player"]:
        L += ["## Weapon upgrades", ""]
        for weapon, _, _, _, ups, _ in guns:
            done = sum(fit for _, fit, _ in ups)
            L += [f"### {weapon}: {done} of {len(ups)}", ""]
            L += table(["Upgrade", "Fitted", "Needs at least"],
                       [(name, "yes" if fit else "no", model) for name, fit, model in sorted(ups, key=lambda u: not u[1])])
        L += [f"The save's own counter says {m['player']['total']} upgrades in all, {m['player']['bought']} of them paid for; "
              "that can include gear outside these four weapons. Pistol Burst Fire and Silencer are probably the two free "
              "bonus-content upgrades (inferred).", ""]
    if goals:
        L += [f"## Story objectives: {passed} of {len(goals)} passed", "",
              f"{sum(state == 1 for _, state in goals)} active, {sum(state == 0 for _, state in goals)} not started. "
              "The save keeps objectives as numbers only, so their names cannot be shown.", ""]
    L += [f"## Areas recorded in this save: {len(m['levels'])}", "",
          "The game's internal names. The place beside each is read from the name and the story order, so treat it as a guess.", ""]
    L += table(["Internal name", "Probably"], [[a, place(a) or "unclear"] for a in m["levels"]])
    L += ["## Not decoded", "",
          "Skills (Survivor, Hunter and Brawler trees), experience, relics, documents, GPS caches, challenges, optional tombs "
          "and base camps are not read. Finding them needs either the game's name tables or saves known to differ in just "
          "those things.", ""]
    unnamed = {ROPE_ASCENDER} | {i for _, models, _, _ in WEAPONS for i in models}
    known = {SALVAGE} | {ammo for _, _, ammo, _ in WEAPONS}
    extra = [("item", i, q if q != 0xFFFFFFFF else "unlimited") for i, q in m["items"] if i not in unnamed]
    extra += [("resource", f"{i:08x}", q) for i, q in m["resources"] if i not in known]
    if extra:
        L += details(f"{len(extra)} inventory entries with no known name", table(["Sort", "Number", "Quantity"], extra))
    L += details("What the save holds, block by block", table(["Block id", "Contents", "Blocks", "Bytes"], m["blocks"]))
    return L


def row(m):
    run = os.path.basename(os.path.dirname(m["path"]))
    run = f"Profile {run[:4]}" if re.fullmatch(r"[0-9a-f]{32}", run) else run
    guns, resources = arsenal(m), dict(m["resources"])
    return run, {
        "Completion %": round(m["percent"], 2), "Play minutes": m["seconds"] // 60,
        "Objectives passed": sum(state == PASSED for _, state in m["objectives"]),
        "Weapons": sum(bool(g[1]) for g in guns), "Weapon upgrades": sum(done for g in guns for _, done, _ in g[4]),
        "Salvage": resources.get(SALVAGE), "Arrows": resources.get(WEAPONS[0][2]), "Pistol rounds": resources.get(WEAPONS[1][2]),
        "Area": place(m["level"]) or m["level"]}


def seen(m):
    guns = arsenal(m)
    return {"Areas": [f"{place(a)} ({a})" if place(a) else a for a in m["levels"]], "Weapons": [g[1] for g in guns if g[1]],
            "Weapon upgrades": [f"{g[0]}: {name}" for g in guns for name, done, _ in g[4] if done]}
