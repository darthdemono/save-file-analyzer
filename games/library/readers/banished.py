"""Banished saves (.sav): the whole game state, decoded with the object layouts from unbanished."""
import collections, gc
from pathlib import Path

from lib import banished as raw
from lib.banished_model import PEOPLE, SLOTS, Town, pretty
from lib.common import SaveError, blob, bullets, table

NAME = "Banished"
SUFFIXES = (".sav",)
ROOTS = ("/mnt/*/Backup/Documents/Banished/Save", "~/Documents/Banished/Save",
         "~/Games/Heroic/Prefixes/*/drive_c/users/*/Documents/Banished/Save")
SIZES = dict([(0, "small"), (1, "medium"), (2, "large")])


def read(path):
    collecting = gc.isenabled()
    gc.disable()
    try:
        meta, state = raw.payloads(blob(path))
        return dict(file=Path(path).name, meta=raw.metadata(meta), g=raw.state(state))
    finally:
        if collecting:
            gc.enable()


def date(g):
    entries = g.get("event_log", {}).get("entries", [])
    text = entries[-1]["text"] if entries else ""
    return text.split(":", 1)[0] if ":" in text else f"year {g.get('calendar', {}).get('value')}"


def overview(m, t):
    g, env = m["g"], m["g"].get("environment", {})
    people = t.people()
    L = [f"# Banished save: {m['file']}", "", "## At a glance", ""]
    L += bullets([
        ("Town", g["name"]), ("Year", g.get("calendar", {}).get("value")), ("Latest log date", date(g)),
        ("Citizens", len(people)), ("Map size", f"{SIZES.get(g['size'], g['size'])} ({g['map'][0]}x{g['map'][0]} cells)"),
        ("Map seed", g["seed"]), ("Climate", pretty(g["climate"])), ("Start condition", pretty(g["start"])),
        ("Terrain", pretty(g["terrain"])), ("Temperature (C)", round(env.get("temperature", 0), 1)),
        ("Weather month", pretty(env.get("month"))), ("Nomads ever admitted", g["town"].get("nomads_admitted")),
        ("Trade value", g["town"].get("trade_value")), ("Mods", ", ".join(x[0] for x in m["meta"]["mods"]) or "none")])
    return L


def people_md(m, t):
    people = t.people()
    if not people:
        return ["## Citizens", "", "_none_", ""]
    jobs = collections.Counter(pretty(c["profession"]) or "none" for _, c in people)
    n = len(people)
    L = ["## Population", ""] + bullets([
        ("Average age", round(sum(c["age"] for _, c in people) / n, 1)),
        ("Oldest", f"{max(people, key=lambda p: p[1]['age'])[1]['name']}, {max(c['age'] for _, c in people):.1f}"),
        ("Average health", round(sum(c["health"] for _, c in people) / n, 2)),
        ("Average happiness", round(sum(c["happiness"] for _, c in people) / n, 2)),
        ("Schooled", sum(c["schooled"] for _, c in people)), ("Married", sum(c["spouse"] is not None for _, c in people) ),
        ("Sick", sum(bool(c["disease"]) for _, c in people))])
    L += table(["Profession", "Citizens"], jobs.most_common())
    L += [f"## Every citizen ({n})", "", "Health, happiness, hunger and warmth are the game's own numbers.", ""]
    rows = []
    for _, c in sorted(people, key=lambda p: p[1]["name"]):
        rows.append((c["name"], "female" if c["sex"] == 0 else "male", round(c["age"], 1), pretty(c["profession"]), round(c["health"], 1),
                     round(c["happiness"], 1), round(c["hunger"], 1), round(c["cold"], 1), c["education"],
                     c["schooled"], t.name(c["spouse"]), t.place(c["home"]), t.place(c["workplace"]),
                     c["tool_uses"], c["clothing"], pretty(c["disease"])))
    return L + table(["Name", "Sex", "Age", "Profession", "Health", "Happiness", "Hunger", "Warmth",
                      "Education", "Schooled", "Spouse", "Home", "Workplace", "Tool uses", "Clothing", "Disease"], rows)


def buildings_md(m, t):
    nature = ("Natural Resource", "Raw Material", "Wild Animal", "Ambient", "Population", "Livestock")
    built, wild = collections.Counter(), collections.Counter()
    for reference in t.entities.values():
        target = wild if any(k.replace(" ", "") in reference for k in nature) or reference.startswith("Audio") else built
        target[pretty(reference)] += 1
    L = ["## Buildings and structures", ""] + table(["Structure", "Count"], built.most_common())
    L += ["## Land and wildlife", ""] + table(["Object", "Count"], wild.most_common())
    L += ["## Homes", ""]
    homes = []
    for entity, data in t.each("ResidenceComponent"):
        families = ["; ".join(t.name(x["citizen"]) for x in f["members"]) for f in data.get("families", [])]
        homes.append((f"{t.building(entity)} #{entity}", sum(len(f["members"]) for f in data.get("families", [])),
                      " / ".join(filter(None, families))))
    L += table(["Home", "People", "Families"], sorted(homes))
    L += ["## Workplaces", ""]
    work = [(f"{t.building(e)} #{e}", pretty(d.get("profession")), len(d.get("workers", [])), d.get("enabled"),
             ", ".join(filter(None, (t.name(w["worker"]) for w in d.get("workers", [])))))
            for e, d in t.each("WorkPlaceComponent") if d.get("profession") or d.get("workers")]
    L += table(["Workplace", "Profession", "Workers", "Enabled", "Who"], sorted(work, key=lambda r: (r[1], r[0])))
    building = dict(t.each("BuildComponent"))
    sites = [s["entity"] for s in m["g"]["town"].get("sites", [])]
    return L + ["## Under construction", ""] + table(["Site", "Progress", "Stages"], [
        (f"{t.building(e)} #{e}", building.get(e, {}).get("progress"), building.get(e, {}).get("stages"))
        for e in (t.o.get(s, {}).get("base", {}).get("entity", s) for s in sites)])


def production_md(m, t):
    """What each gathering building recorded for this year and the one before."""
    rows = []
    for entity, data in t.each("TrackerComponent"):
        for label, key in (("This year", "this_year"), ("Last year", "last_year")):
            rows += [(f"{t.building(entity)} #{entity}", label, pretty(x["material"]), x["amount"]) for x in data.get(key) or []]
    L = ["## Production by building", ""] + table(["Building", "When", "Material", "Amount"], sorted(rows))
    rows = [(f"{t.building(e)} #{e}", bool(d.get("plant")), bool(d.get("cut"))) for e, d in t.each("ForesterComponent")]
    return L + ["## Forester settings", ""] + table(["Lodge", "Plants trees", "Cuts trees"], rows)


def farming_md(m, t):
    L = ["## Fields, orchards, pastures and cemeteries", ""]
    rows = [(f"{t.building(e)} #{e}", pretty(d.get("crop")), len(d.get("cells", []))) for e, d in t.each("CropFieldComponent")]
    L += ["### Crop fields", ""] + table(["Field", "Crop", "Cells"], rows)
    rows = [(f"{t.building(e)} #{e}", pretty(d.get("tree")), len(d.get("trees", []))) for e, d in t.each("OrchardComponent")]
    L += ["### Orchards", ""] + table(["Orchard", "Tree", "Spots"], rows)
    rows = [(f"{t.building(e)} #{e}", pretty(d.get("kind")), len(d.get("animals", []))) for e, d in t.each("PastureComponent")]
    L += ["### Pastures", ""] + table(["Pasture", "Animal", "Animals"], rows)
    rows = [(f"{t.building(e)} #{e}", d.get("count"), len(d.get("graves") or []) if isinstance(d.get("graves"), list) else d.get("graves"))
            for e, d in t.each("CemeteryComponent")]
    return L + ["### Cemeteries", ""] + table(["Cemetery", "Buried", "Graves"], rows)


def stores_md(m, t):
    total, rows = collections.Counter(), []
    for entity, data in t.each("StorageComponent"):
        for item in data.get("items", []):
            if item["count"]:
                material = pretty(item["material"])
                total[material] += item["count"]
                if entity in t.persons:
                    rows.append((f"carried by {t.persons[entity]}", material, item["count"], item["reserved"]))
                elif t.building(entity) and "RawMaterial" not in str(t.entities.get(entity)):
                    rows.append((f"{t.building(entity)} #{entity}", material, item["count"], item["reserved"]))
    L = ["## Everything in storage", ""] + table(["Material", "Amount"], total.most_common())
    L += ["## Storage by building", ""] + table(["Building", "Material", "Amount", "Reserved"], sorted(rows))
    L += ["## Town stock and limits", ""] + table(["Stock", "In barns, yards and markets", "Limit", "Used lately", "Made lately"], t.stock())
    return L


def history_md(m, t):
    series = t.series()
    if len(series) < 71 or not series[0]:
        return []
    samples = len(series[0])
    L = ["## Town history", "", f"{samples} samples, one every 75 seconds of game time, oldest first.", ""]
    L += table(["#", *PEOPLE], [(i + 1, *[s[i] if s[i] > -2 ** 30 else "" for s in series[:8]]) for i in range(samples)])
    slots = [k for k in range(21) if any(series[8 + 3 * k]) or any(series[10 + 3 * k])]
    names = [SLOTS[k] if k < len(SLOTS) else f"mod slot {k}" for k in slots]
    L += ["## Stock history", ""] + table(["#", *names], [(i + 1, *[series[8 + 3 * k][i] for k in slots]) for i in range(samples)])
    L += ["## Made and used over the recorded history", ""]
    return L + table(["Stock", "Made", "Used", "Highest held"],
                     [(n, sum(series[10 + 3 * k]), sum(series[9 + 3 * k]), max(series[8 + 3 * k])) for n, k in zip(names, slots)])


def log_md(m, t):
    g = m["g"]
    entries = g.get("event_log", {}).get("entries", [])
    L = [f"## Event log ({len(entries)})", ""] + table(["#", "Severity", "Event"],
                                                   [(i + 1, e["severity"], e["text"]) for i, e in enumerate(entries)])
    goals = []
    for o in t.o.values():
        if o["type"] != "AchievementInstance":
            continue
        inst = o["instance"]
        parts = [t.o.get(x["goal"], {}) for x in inst["goals"]["goals"]]
        parts = [p.get("goal") if isinstance(p.get("goal"), dict) else p for p in parts]
        goals.append((pretty(inst["achievement"]),
                      sum(bool(p.get("value", 0) & 1) for p in parts),
                      sum(bool(p.get("value", 0) & 2) for p in parts), len(parts)))
    L += ["## Achievements", ""] + table(["Achievement", "Goals met", "Goals failed", "Goals"], sorted(goals))
    return L


def md(m):
    t = Town(m["g"])
    L = []
    for part in (overview, people_md, buildings_md, production_md, farming_md, stores_md, history_md, log_md):
        L += part(m, t)
    return L + ["## Not decoded", "", "Terrain, the sound scene and animation instances are not listed.", ""]


def row(m):
    t = Town(m["g"])
    g = m["g"]
    people = t.people()
    cols = {"Year": g.get("calendar", {}).get("value"), "Log date": date(g), "Citizens": len(people),
            "Schooled": sum(c["schooled"] for _, c in people)}
    stock = {r[0]: r[1] for r in t.stock()}
    cols.update({k.title(): stock.get(k) for k in SLOTS[:10]})
    return f"{g['name']} (seed {g['seed']})", cols


def seen(m):
    t = Town(m["g"])
    return dict([("Structures", sorted({pretty(r) for r in t.entities.values() if "Template" in r and "NaturalResource" not in r})),
                 ("Professions", sorted({pretty(c["profession"]) for _, c in t.people() if c["profession"]}))])


def latest(files):
    """Newest save of each town."""
    newest = {}
    for f in files:
        try:
            meta = raw.metadata(raw.payloads(blob(f))[0])
        except (SaveError, OSError, ValueError, IndexError):
            continue
        newest[meta["town"] if meta["town"] != "Auto Save" else str(f)] = f
    return list(newest.values())
