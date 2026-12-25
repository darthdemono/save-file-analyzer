"""Fallout Shelter (Vault1.sav): base64 text around AES-256-CBC encrypted JSON. The key is the game's fixed, public one.
Names come from db/falloutshelter.json (tools/falloutshelter_names.py); without it the game's ids are shown."""
import base64, json, re
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from lib.common import SaveError, blob, bullets, duration, n, table
from lib.common import find as files

NAME = "Fallout Shelter"
SUFFIXES = (".sav", ".sv2")
_TAIL = "AppData/Local/FalloutShelter"
_PFX = "drive_c/users/*/" + _TAIL
ROOTS = ("~/Games/SteamLibrary/steamapps/compatdata/588430/pfx/" + _PFX, "~/.steam/steam/steamapps/compatdata/588430/pfx/" + _PFX,
         "~/Games/Heroic/Prefixes/Fallout Shelter/" + _PFX, "~/Games/Heroic/Prefixes/default/Fallout Shelter/" + _PFX,
         f"/mnt/*/Backup/{_TAIL}", f"/mnt/*/{_TAIL}",
         "/mnt/*/Backup/Android/com.bethsoft.falloutshelter", "/mnt/*/Backup/Android/play-cloud/Fallout Shelter", "~/Android/data/com.bethsoft.falloutshelter/files")
KEY = bytes.fromhex("a7ca9f3366d892c2f0bef417341ca971b69ae9f7bacccffcf43c62d1d7d021f9")
IV = b"tu89geji340t89u2"
DB = Path(__file__).resolve().parents[1] / "db" / "falloutshelter.json"
SPECIAL = "SPECIAL"
RESOURCES = {"Nuka": "Caps", "Food": "Food", "Energy": "Power", "Water": "Water", "StimPack": "Stimpaks", "RadAway": "RadAway",
             "NukaColaQuantum": "Nuka-Cola Quantum", "Lunchbox": "Lunchboxes", "MrHandy": "Mr. Handy boxes", "PetCarrier": "Pet carriers",
             "DummyUltracite": "Ultracite", "PokerChip": "Poker chips"}
GENDER = {1: "F", 2: "M"}


def find(roots):
    # Vault1.sav on disk; Vault1_<id>_<time>.sv2 as the Play Games cloud copy
    return [f for f in files(roots, SUFFIXES) if re.search(r"(?i)vault\d*(_[0-9a-f_]+)?\.(sav|sv\d)$", f)]


def latest(paths):
    """The newest copy of each vault."""
    out = {}
    for path in paths:  # oldest first
        try:
            out[read(path)["vault"].get("VaultName")] = path
        except SaveError:
            continue
    if not out:
        raise SaveError("no readable vault")
    return list(out.values())


def decrypt(raw):
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    except ImportError:
        raise SaveError("reading Fallout Shelter saves needs the cryptography package")
    data = base64.b64decode(raw.strip(), validate=True)
    if not data or len(data) % 16:
        raise SaveError("not a Fallout Shelter save")
    d = Cipher(algorithms.AES(KEY), modes.CBC(IV)).decryptor()
    out = d.update(data) + d.finalize()
    return out[: -out[-1]]


def read(path):
    try:
        save = json.loads(decrypt(blob(path)).decode("utf-8-sig"))
    except ValueError as e:
        raise SaveError(f"not a Fallout Shelter save: {e}")
    if "vault" not in save or "dwellers" not in save:
        raise SaveError("no vault in this file")
    return save


def names():
    return json.loads(DB.read_text(encoding="utf-8")) if DB.is_file() else {}


def words(key):
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|(?<=[A-Za-z])(?=\d)", " ", str(key).replace("_", " ")).strip()


def label(db, kind, key):
    entry = db.get(kind, {}).get(key)
    if isinstance(entry, list):
        return entry[0]
    return entry or words(key)


def room_name(db, kind):
    shown = db.get("rooms", {}).get(kind)
    return shown.title().replace("'S", "'s") if shown else words(kind)


def date(ticks):
    """.NET ticks: 100 ns steps since year 1."""
    return (datetime(1, 1, 1) + timedelta(microseconds=ticks // 10)).strftime("%d-%m-%Y %H:%M") if ticks else None


def person(d):
    return f"{d.get('name', '')} {d.get('lastName', '')}".strip()


def stats(d):
    return [s.get("value", 0) for s in d.get("stats", {}).get("stats", [])[1:8]]


def level(d):
    return d.get("experience", {}).get("currentLevel", 0)


def pet_text(db, pet):
    if not pet:
        return ""
    extra = pet.get("extraData") or {}
    bonus = f", {words(extra['bonus'])} {extra.get('bonusValue', 0):g}" if extra.get("bonus") else ""
    return f"{extra.get('uniqueName') or label(db, 'pets', pet['id'])} ({label(db, 'pets', pet['id'])}{bonus})"


def places(m, db):
    out = {}
    for r in m["vault"]["rooms"]:
        for who in r.get("dwellers", []) + r.get("deadDwellers", []):
            out[who] = f"{room_name(db, r['type'])} ({r['row']},{r['col']})"
    for team in m["vault"].get("wasteland", {}).get("teams", []):
        for who in team.get("dwellers", []):
            out[who] = "Wasteland"
    return out


def quests_done(m):
    return m.get("completedQuestDataManager", {}).get("completedQuests", [])


def dweller_rows(m, db):
    where = places(m, db)
    by_id = {d["serializeId"]: person(d) for d in m["dwellers"]["dwellers"]}
    rows = []
    for d in sorted(m["dwellers"]["dwellers"], key=lambda d: (-level(d), person(d))):
        health = d.get("health", {})
        flags = [f for f, on in (("pregnant", d.get("pregnant")), ("baby ready", d.get("babyReady")),
                                 ("dead", health.get("healthValue", 1) <= 0), ("being evicted", d.get("WillBeEvicted"))) if on]
        partner = by_id.get(d.get("relations", {}).get("partner"))
        if partner:
            flags.append(f"partner {partner}")
        rows.append((person(d), level(d), d.get("rarity"), GENDER.get(d.get("gender")), *stats(d),
                     f"{health.get('healthValue', 0):.0f}/{health.get('maxHealth', 0):.0f}",
                     f"{health.get('radiationValue', 0):.0f}", f"{d.get('happiness', {}).get('happinessValue', 0):.0f}%",
                     label(db, "weapons", d.get("equipedWeapon", {}).get("id", "")),
                     label(db, "outfits", d.get("equipedOutfit", {}).get("id", "")),
                     pet_text(db, d.get("equippedPet")), where.get(d["serializeId"], ""), ", ".join(flags)))
    return rows


def checklist(title, have, everything, shown):
    """Done and missing against a fixed list; everything maps key -> name."""
    def listed(keys):  # the game reuses names across variants
        return ", ".join(k if c == 1 else f"{k} x{c}" for k, c in sorted(Counter(map(shown, keys)).items())) or "none"

    done = [k for k in everything if k in have]
    missing = [k for k in everything if k not in have]
    return [f"### {title}: {len(done)} of {len(everything)}", "", f"**Have:** {listed(done)}", "",
            f"**Missing:** {listed(missing)}", ""]


def collections(m, db):
    w = m.get("survivalW", {})
    L = ["## Collection", ""]
    if not db:
        return L + [f"{k.title()}: {len(set(w.get(k, [])))} entries. The names table is not built, so no checklist is shown." for k in
                    ("weapons", "outfits", "pets", "breeds", "junk", "dwellers", "recipes")] + [""]
    for kind, title in (("weapons", "Weapons"), ("outfits", "Outfits"), ("pets", "Pets"), ("junk", "Junk")):
        have = {e[1:] for e in w.get(kind, [])}  # one flag letter, then the item's code
        by_code = {v[1]: f"{v[0]} ({v[2]})" if kind == "pets" else v[0] for v in db[kind].values()}
        L += checklist(title, have, by_code, by_code.get)
    L += checklist("Pet breeds", {e[1:] for e in w.get("breeds", [])}, db["breeds"], lambda k: words(db["breeds"][k]))
    L += checklist("Unique dwellers", {e[1:] for e in w.get("dwellers", [])},
                   {k: v for k, v in db["unique"].items() if k.startswith("L_")}, db["unique"].get)

    def item(key):
        return label(db, "weapons" if key in db["weapons"] else "outfits", key)

    L += checklist("Crafting recipes", set(w.get("recipes", [])), {k: 1 for k in db["recipes"]}, item)
    return L


def quest_report(m, db):
    data = m.get("completedQuestDataManager", {})
    done = quests_done(m)
    L = ["## Quests", ""]
    L += bullets([("Quests completed", len(done)), ("Clues found", len(data.get("foundClues", []))),
                  ("Daily quests open now", len(data.get("dailyQuestPicker", {}).get("currentDailies", [])))])
    lines = db.get("questlines", [])
    if lines:
        have = set(done)
        L += ["### Questlines", ""] + table(["Questline", "Done", "Of", "Next not done"], [
            (title, sum(q in have for q in qs), len(qs), next((label(db, "quests", q) for q in qs if q not in have), "complete"))
            for title, qs in sorted(lines)])
    titles = Counter(label(db, "quests", q) for q in done)
    L += ["### Completed quests", "", "A title with several difficulty stages is counted once per stage.", "",
          ", ".join(t if c == 1 else f"{t} x{c}" for t, c in titles.items()) or "none", ""]
    return L


def us_date(text):
    """'4/10/2026 2:34:54 PM' as DD-MM-YYYY HH:MM."""
    try:
        return datetime.strptime(text, "%m/%d/%Y %I:%M:%S %p").strftime("%d-%m-%Y %H:%M")
    except (TypeError, ValueError):
        return text


def colour(argb):
    return f"#{argb & 0xFFFFFF:06X}" if isinstance(argb, int) else None


def performance(figures):
    return [(words(k).removeprefix("number ").removeprefix("Of ").capitalize(), v) for k, v in (figures or {}).items()]


def activity(m, db):
    """Ratings, the quests on offer and their dates, and what the last and current quest teams did."""
    data, L = m.get("completedQuestDataManager", {}), []
    ratings = m.get("ratingMgr", {}).get("ratings", [])
    if ratings:
        L += ["## Daily vault ratings", ""] + table(["Vault day", "Rating", "Collected"], [
            (int(r.get("time", 0) // 86400), r.get("rating"), bool(r.get("collected"))) for r in ratings])
    offered = [(kind, label(db, "quests", q.get("questName")), us_date(q.get("startDate")), us_date(q.get("endDate")), now)
               for kind, key, tail in (("Daily", "dailyQuestPicker", "Dailies"), ("Weekly", "weeklyQuestPicker", "Weeklies"))
               for now, group in (("open", "current"), ("past", "history"))
               for q in data.get(key, {}).get(group + tail, [])]
    if offered:
        L += ["## Daily and weekly quests offered", ""] + table(["Kind", "Quest", "From", "Until", "State"], offered)
    times = data.get("eventQuestCompletedTimes", {})
    if times:
        L += ["## When quests were finished", ""] + table(["Quest", "Finished"], [
            (label(db, "quests", q), date(t)) for q, t in sorted(times.items(), key=lambda kv: kv[1])])
    last = m.get("questDataManager", {})
    team = last.get("questTeam", {})
    if team.get("CurrentQuestID"):
        L += ["## Last quest played", ""] + bullets([
            ("Quest", label(db, "quests", team["CurrentQuestID"])), ("Difficulty", last.get("questDifficulty")),
            ("Succeeded", last.get("questSucceeded")), ("Time spent", duration(team.get("questSpentTime", 0))),
            ("Stimpaks", f"{team.get('initialStimpakCount')} taken, {team.get('currentStimpakCount')} at the end"),
            ("RadAway", f"{team.get('initialRadawayCount')} taken, {team.get('currentRadawayCount')} at the end"),
            ("Retries", last.get("retryCount"))])
        L += table(["Figure", "Value"], performance(team.get("questCurrentPerfomance")))
    by_id = {d["serializeId"]: person(d) for d in m["dwellers"]["dwellers"]}
    for i, t in enumerate(m["vault"].get("wasteland", {}).get("teams", []), 1):
        L += [f"## Team {i} in the wasteland", ""] + bullets([
            ("Members", ", ".join(by_id.get(x, f"dweller {x}") for x in t.get("dwellers", []))),
            ("Quest", t.get("questName") and label(db, "quests", t["questName"])),
            ("Time exploring", duration(t.get("elapsedTimeAliveExploring", 0))),
            ("Stimpaks carried", t.get("teamEquipment", {}).get("storage", {}).get("resources", {}).get("StimPack"))])
    return L


def objective(db, o):
    text = db.get("objectives", {}).get(o.get("objectiveID"))
    text = re.sub(r"\{\d\}", "...", text) if text else words(o.get("objectiveID"))
    count = [f"{words(k)} {v}" for r in o.get("requirements", []) for k, v in r.items()
             if isinstance(v, (int, float)) and not isinstance(v, bool) and k.startswith(("current", "numberOf", "rush")) and v]
    return text, ", ".join(count)


def md(m):
    db = names()
    v, people = m["vault"], m["dwellers"]["dwellers"]
    res = v["storage"]["resources"]
    levels = [level(d) for d in people]
    stat = m.get("StatsWindow", {}).get("vaultData", {})
    L = [f"# {NAME}: Vault {v.get('VaultName', '?')}", "", "## At a glance", ""]
    L += bullets([("Game mode", v.get("VaultMode")), ("Game version", str(m.get("appVersion", "")).strip()),
                  ("Vault started", date(m.get("timeMgr", {}).get("timeGameBegin"))),
                  ("Saved", date(m.get("timeMgr", {}).get("timeSaveDate"))),
                  ("Play time", duration(m.get("timeMgr", {}).get("gameTime", 0))),
                  ("Dwellers", f"{len(people)}, average level {sum(levels) / len(levels):.1f}" if people else 0),
                  ("Legendary dwellers", sum(d.get("rarity") == "Legendary" for d in people)),
                  ("Rooms", len(v["rooms"])), ("Caps", f"{res.get('Nuka', 0):,.0f}"), ("Nuka-Cola Quantum", f"{res.get('NukaColaQuantum', 0):,.0f}"),
                  ("Food / water / power", " / ".join(f"{res.get(k, 0):,.0f}" for k in ("Food", "Water", "Energy"))),
                  ("Stimpaks / RadAway", f"{res.get('StimPack', 0):,.0f} / {res.get('RadAway', 0):,.0f}"),
                  ("Unopened lunchboxes and crates", v.get("LunchBoxesCount")), ("Quests completed", len(quests_done(m)))])
    if not db:
        L += ["Item, room and quest names are the game's ids: build the names table with tools/falloutshelter_names.py.", ""]
    L += ["## Resources", ""] + table(["Resource", "In storage", "Collected in total"], [
        (title, res.get(k, 0), stat.get("collectedRes", {}).get(k)) for k, title in RESOURCES.items() if k in res])

    head = ["Name", "Level", "Rarity", "Sex", *SPECIAL, "HP", "Rad", "Happy", "Weapon", "Outfit", "Pet", "Where", "Notes"]
    L += [f"## Dwellers ({len(people)})", "", "S P E C I A L are the dweller's own points; outfit bonuses are listed under Outfits.", ""]
    L += table(head, dweller_rows(m, db))
    L += ["## Looks", ""] + table(["Name", "Hair", "Face piece", "Skin colour", "Hair colour", "Outfit colour"], [
        (person(d), d.get("hair"), words(d.get("faceMask") or ""), colour(d.get("skinColor")), colour(d.get("hairColor")),
         colour(d.get("outfitColor"))) for d in sorted(people, key=person)])
    robots = m["dwellers"].get("actors", [])
    if robots:
        at = {r.get("deserializeID"): f"{room_name(db, r['type'])} ({r['row']},{r['col']})" for r in v["rooms"]}
        L += ["## Mr. Handy and other helpers", ""] + table(["Name", "Kind", "Health", "Room"], [
            (a.get("name"), label(db, "pets", a["actorDataId"]) if a.get("actorDataId") else
             words(a.get("MrHandyVariantID") or ("Mr. Handy" if a.get("characterType") == 2 else "")),
             f"{a.get('health', 0):.0f}", at.get(a.get("savedRoom"))) for a in robots])
    waiting = m.get("dwellerSpawner", {}).get("dwellersWaiting", [])
    teams = v.get("wasteland", {}).get("teams", [])
    L += bullets([("Waiting at the vault door", len(waiting)), ("Teams out in the wasteland", len(teams))])
    if teams:
        by_id = {d["serializeId"]: person(d) for d in people}
        L += table(["Team", "Who", "State"], [(i + 1, ", ".join(by_id.get(x, f"dweller {x}") for x in t.get("dwellers", [])),
                                               words(t.get("status", ""))) for i, t in enumerate(teams)])

    L += [f"## Rooms ({len(v['rooms'])})", ""]
    L += table(["Floor", "Column", "Room", "Size", "Level", "Dwellers", "Powered", "State"], [
        (r["row"], r["col"], room_name(db, r["type"]), r.get("mergeLevel"), r.get("level"), len(r.get("dwellers", [])),
         "yes" if r.get("power") else "no", "broken" if r.get("broken") else r.get("currentStateName"))
        for r in sorted(v["rooms"], key=lambda r: (r["row"], r["col"]))])
    built = Counter(r["type"] for r in v["rooms"])
    buildable = [k for k in db.get("rooms", {}) if not k.startswith("Quest")]
    if buildable:
        L += checklist("Room types built", set(built), {k: 1 for k in buildable}, lambda k: room_name(db, k))
    opened = set(m.get("unlockableMgr", {}).get("claimed", [])) | set(m.get("unlockableMgr", {}).get("completed", []))
    if db.get("unlocks"):
        L += checklist("Room unlocks", opened, {k: 1 for k in db["unlocks"]}, lambda k: words(k.removesuffix("Unlock")))
    else:
        L += ["### Room unlocks", "", ", ".join(words(k) for k in sorted(opened)) or "none", ""]
    L += ["## Rocks left to clear", "", f"{len(v.get('rocks', [])):,} rock cells.", ""]

    items = v.get("inventory", {}).get("items", [])
    L += [f"## Storage ({len(items)} items)", ""]
    for kind, title, extra in (("Weapon", "Weapons", "Damage"), ("Outfit", "Outfits", "Bonus"), ("Junk", "Junk", None)):
        table_key = title.lower()
        count = Counter(i["id"] for i in items if i.get("type") == kind)
        rows = []
        for key, c in sorted(count.items(), key=lambda kv: label(db, table_key, kv[0])):
            entry = db.get(table_key, {}).get(key, [None, None, None, None])
            rows.append((label(db, table_key, key), c, entry[2]) + ((entry[3],) if extra else ()))
        L += [f"### {title} ({sum(count.values())})", ""] + table(["Item", "Count", "Rarity"] + ([extra] if extra else []), rows)
    pets = [pet_text(db, i) for i in items if i.get("type") == "Pet"]
    L += [f"### Pets in storage ({len(pets)})", "", ", ".join(sorted(pets)) or "none", ""]
    other = Counter(i.get("type") for i in items if i.get("type") not in ("Weapon", "Outfit", "Junk", "Pet"))
    if other:
        L += table(["Other item type", "Count"], other.most_common())

    L += collections(m, db)
    themes = m.get("survivalW", {}).get("collectedThemes", {}).get("themeList", [])
    L += ["### Room themes", ""] + table(["Theme", "Parts", "Crafted"], [
        (words(t["id"]), (t.get("extraData") or {}).get("partsCollectedCount"), bool((t.get("extraData") or {}).get("IsCrafted"))) for t in themes])
    L += quest_report(m, db) + activity(m, db)

    slots = [s.get("objective", {}) for s in m.get("objectiveMgr", {}).get("slotArray", [])]
    ach = v.get("Achievements", {})
    L += ["## Objectives", "", "### Open now", ""] + table(["Objective", "Counted so far"], [objective(db, o) for o in slots if o.get("objectiveID")])
    L += [f"### Long term, completed ({len(ach.get('completed', []))})", "",
          ", ".join(objective(db, {"objectiveID": a})[0] for a in ach.get("completed", [])) or "none", ""]
    L += [f"### Long term, in progress ({len(ach.get('objectivesInProgress', []))})", ""]
    L += table(["Objective id", "Counted so far"], [(words(o.get("objectiveID")), objective(db, o)[1]) for o in ach.get("objectivesInProgress", []) if o.get("objectiveID")])

    L += ["## Statistics", ""] + table(["Figure", "Value"], [
        (words(k)[:1].upper() + words(k)[1:], date(value) if k == "measuringSince" else value) for k, value in stat.items() if isinstance(value, (int, float))])
    L += ["## Not read", "", "Season pass (spd.dat, a separate file), room timers and tasks (ids only), incident state, tutorial flags "
          "and room decorations.", ""]
    return L


def row(m):
    v, people = m["vault"], m["dwellers"]["dwellers"]
    res, stat = v["storage"]["resources"], m.get("StatsWindow", {}).get("vaultData", {})
    return f"Vault {v.get('VaultName', '?')}", {
        "Dwellers": len(people), "Levels": sum(map(level, people)), "Rooms": len(v["rooms"]), "Caps": round(res.get("Nuka", 0)),
        "Quantum": round(res.get("NukaColaQuantum", 0)), "Quests done": len(quests_done(m)), "Stored items": len(v.get("inventory", {}).get("items", [])),
        "Babies born": stat.get("babiesBorn"), "Lunchboxes opened": stat.get("lunchBoxesOpened")}


def seen(m):
    db = names()
    return {"Dwellers": sorted({person(d) for d in m["dwellers"]["dwellers"]}),
            "Room types": sorted({room_name(db, r["type"]) for r in m["vault"]["rooms"]}),
            "Quests": [label(db, "quests", q) for q in quests_done(m)]}
