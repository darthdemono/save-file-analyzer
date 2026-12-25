"""Victoria 3 saves (.v3). The game stores field names as numeric ids and ships no table, so the fields used
here were identified from the values they hold in real 1.8.7 saves; the report says where that is inference."""
import io, os, zipfile
from collections import Counter

from lib import paradox as P
from lib.common import SaveError, bullets, chart, table

NAME = "Victoria 3"
SCALE = 100000  # decimals are stored in hundred-thousandths; head counts are stored unscaled
SUFFIXES = (".v3",)
_TAIL = "Paradox Interactive/Victoria 3/save games"
ROOTS = (f"~/.local/share/{_TAIL}", f"~/Documents/{_TAIL}", f"/mnt/*/Documents/{_TAIL}", f"/mnt/*/Backup/Documents/{_TAIL}")
# databases (manager id) and record fields
PACTS, RELATIONS, WARS, ROUTES, UNITS, MOVEMENTS = 0x52FC, 0x52F9, 0x323D, 0x4EE9, 0x5A84, 0x555F
COUNTRIES, STATES, LAWS, INSTITUTIONS, GROUPS, TECH, JOURNAL, ARMIES, POPS, BUILDINGS, CHARACTERS, CULTURES = (
    0x31BF, 0x09CD, 0x5705, 0x4F43, 0x30A6, 0x31A9, 0x4F0F, 0x5A7D, 0x3160, 0x337C, 0x3247, 0x5326)
RECORDS, OWNER, TAG, ACTIVE, RELIGION = 0x05AB, 0x2840, 0x07DD, 0x2AB2, 0x27E3
# each checked against the pop records: GDP and prestige by size, the other two against pop averages
SERIES = {0x3F16: "GDP", 0x2939: "Prestige", 0x4F2F: "Average standard of living", 0x2FA7: "Literacy (inferred)"}
WORKFORCE, DEPENDENTS, JOB, CULTURE, HOME, WEALTH, LITERATE, ACCEPT = 0x2FD5, 0x573A, 0x00E1, 0x27DD, 0x2819, 0x5459, 0x573B, 0x57B8
CLASSES = (0x573C, 0x573D, 0x573E)  # lower, middle, upper class totals in a country's pop statistics


def fields(doc, block):
    """{field id: first value} of one block; unnamed ids are the keys."""
    out = {}
    if isinstance(block, P.Block):
        for k, v in doc.items(block):
            if k is not None:
                out.setdefault(int(k) if isinstance(k, P.Tok) else k, v)
    return out


def flat(doc, block):
    """All scalar values under a block, depth first."""
    out = []
    for _, v in doc.items(block) if isinstance(block, P.Block) else []:
        out += flat(doc, v) if isinstance(v, P.Block) else [v]
    return out


def records(doc, root, manager):
    db = fields(doc, root.get(manager)).get(RECORDS)
    if not isinstance(db, P.Block):
        return []
    return [(k, fields(doc, v)) for k, v in doc.items(db) if isinstance(v, P.Block)]


def text(v):
    return str(v) if v is not None else ""


def series(doc, block):
    """(first, last, one value per year) of a weekly country series."""
    values = [x for x in flat(doc, fields(doc, block).get(0x3F15)) if isinstance(x, float)]
    return {"points": len(values), "first": values[0], "last": values[-1], "yearly": values[::52]} if values else None


def heads(v):
    """A head count: stored unscaled, so it comes out of the parser divided like a decimal."""
    return round((v or 0) * SCALE)


def clean(v, *prefixes):
    s = text(v)
    for p in prefixes:
        s = s.removeprefix(p)
    return s.replace("_", " ").strip()


def nice(v, *prefixes):
    s = clean(v, *prefixes)
    return s[:1].upper() + s[1:]


def newest(doc, record, code):
    s = series(doc, record.get(code))
    return s["last"] if s else None


def population(doc, root, held):
    """One tuple per pop in your states: (size, workforce, literate, wealth, job, culture, religion, state, acceptance)."""
    cultures = {int(k): nice(r.get(0x00E1)) for k, r in records(doc, root, CULTURES)}
    people = []
    for _, p in records(doc, root, POPS):
        if p.get(HOME) in held:
            work = heads(p.get(WORKFORCE))
            status = fields(doc, p.get(ACCEPT)).get(0x57BF)
            people.append((work + heads(p.get(DEPENDENTS)), work, heads(p.get(LITERATE)), p.get(WEALTH, 0), nice(p.get(JOB)),
                           cultures.get(p.get(CULTURE), "?"), nice(p.get(RELIGION)), p.get(HOME), nice(status)))
    return people


def industries(doc, root, held):
    """building type -> [levels, states that have it, production methods] across your states."""
    out = {}
    for _, r in records(doc, root, BUILDINGS):
        state = r.get(0x01B7)
        if state in held and r.get(0x3A52):
            entry = out.setdefault(nice(r.get(0x27F8), "building_"), [0, set(), set()])
            entry[0] += r.get(0x3A52)
            entry[1].add(state)
            entry[2].update(nice(m, "pm_") for m in flat(doc, r.get(0x5925)))
    return out


def diplomacy(doc, root, pid, tags):
    pacts, relations, wars = [], [], []
    for _, r in records(doc, root, PACTS):
        ends = flat(doc, r.get(0x31FB))[:2]
        if len(ends) == 2 and pid in ends:
            pacts.append((nice(r.get(0x28D1)), tags.get(ends[1] if ends[0] == pid else ends[0], "?"), "yes" if ends[0] == pid else "no"))
    for _, r in records(doc, root, RELATIONS):
        a, b = fields(doc, r.get(0x2886)).get(OWNER), fields(doc, r.get(0x2887)).get(OWNER)
        if pid in (a, b) and r.get(0x52F9):
            relations.append((tags.get(b if a == pid else a, "?"), r.get(0x52F9)))
    for _, r in records(doc, root, WARS):
        side = r.get(0x3306)
        parts = [fields(doc, v).get(OWNER) for _, v in doc.items(side)] if isinstance(side, P.Block) else []
        if pid in parts:
            wars.append((", ".join(tags.get(c, "?") for c in parts), "yes" if r.get(0x3F13) else "no"))
    return {"pacts": pacts, "relations": relations, "wars": wars}


def person(chars, cultures, cid, today):
    """(name, born, age, culture, religion, ideology, traits) of a character record, or None."""
    r = chars.get(cid)
    if not r:
        return None
    born = P.date(r[0x3244]) if r.get(0x3244) else None
    age = None
    if born and today:
        (y, m, d), (by, bm, bd) = ([int(x) for x in s.split(".")] for s in (today, born))
        age = y - by - ((m, d) < (bm, bd))
    return (f"{clean(r.get(0x327A))} {clean(r.get(0x327B))}", born, age, cultures.get(r.get(0x27DD)), nice(r.get(0x27E3)),
            nice(r.get(0x2A0E), "ideology_"), r["traits"])


def people_of(doc, root, country, mine, cultures, today):
    """Who holds which post: ruler 5357 and heir 5394 on the country, leader 2856 of an interest group,
    commanders 06e3 of a formation or movement (checked on Sweden: Oscar and Charles Bernadotte)."""
    chars = {int(k): r for k, r in records(doc, root, CHARACTERS)}
    for r in chars.values():
        r["traits"] = ", ".join(clean(t, "trait_") for t in flat(doc, r.get(0x0648)))
    posts = [("Ruler", country.get(0x5357)), ("Heir", country.get(0x5394))]
    posts += [(f"Leader, {nice(r.get(0x001B), 'ig_')}", r.get(0x2856)) for r in mine(GROUPS)]
    posts += [(f"Commander, {clean(r.get(0x03BA))}", c) for r in mine(ARMIES) for c in flat(doc, r.get(0x06E3))]
    posts += [(f"Leader, movement {nice(fields(doc, r.get(0x00DB)).get(0x00E1), 'movement_')}", c)
              for r in mine(MOVEMENTS) for c in flat(doc, r.get(0x06E3))]
    return [(post, *who) for post, cid in posts if (who := person(chars, cultures, cid, today))], chars


def read(path):
    with open(path, "rb") as fh:
        raw = fh.read()
    if raw[:3] != b"SAV":
        raise SaveError("not a Victoria 3 save")
    start, zipped = raw.find(b"\n") + 1, raw.find(b"PK\x03\x04")
    if zipped < 0:
        raise SaveError("no packed game state (unsupported save layout)")
    head_doc = P.Binary(raw[:zipped], start=start, scale=SCALE)
    head = fields(head_doc, fields(head_doc, head_doc.root).get(0x55AD))
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            state = z.read("gamestate")
    except (KeyError, zipfile.BadZipFile) as e:
        raise SaveError(str(e))
    doc = P.Binary(state, scale=SCALE)
    root = fields(doc, doc.root)
    countries = records(doc, root, COUNTRIES)
    name = text(head.get(0x001B))
    tags = {int(k): text(r.get(TAG)) for k, r in countries}
    # the header names the country; the played record is the one tagged after it (Sweden -> SWE)
    played = next(((int(k), r) for k, r in countries if text(r.get(TAG)) == name[:3].upper()), None)
    if played is None:
        raise SaveError(f"could not find the played country {name!r}")
    pid, country = played

    def mine(manager):
        return [r for _, r in records(doc, root, manager) if r.get(OWNER) == pid]

    hours = head.get(0x3245, 0)
    today = P.date(hours) if hours else None
    cultures = {int(k): nice(r.get(0x00E1)) for k, r in records(doc, root, CULTURES)}
    notables, chars = people_of(doc, root, country, mine, cultures, today)

    def who(cid):
        r = chars.get(cid)
        return f"{clean(r.get(0x327A))} {clean(r.get(0x327B))}" if r else None

    states = {int(k): r for k, r in records(doc, root, STATES)}
    held = {i for i, s in states.items() if s.get(OWNER) == pid}
    world = []  # (tag, GDP, population, prestige, standard of living, states, government, recognition)
    for k, r in countries:
        if flat(doc, r.get(STATES)):
            stats = fields(doc, r.get(0x330D))
            world.append((tags[int(k)], newest(doc, r, 0x3F16) or 0, sum(heads(stats.get(c)) for c in CLASSES),
                          newest(doc, r, 0x2939) or 0, newest(doc, r, 0x4F2F), len(flat(doc, r.get(STATES))),
                          nice(r.get(0x280F), "gov_"), nice(r.get(0x31F7)), who(r.get(0x5357))))
    techs = records(doc, root, TECH)
    tech = next((r for _, r in techs if r.get(OWNER) == pid), {})
    have = {text(v) for v in flat(doc, tech.get(0x5BAD))}
    known = {text(v) for _, r in techs for v in flat(doc, r.get(0x5BAD))}
    units = {}
    for r in mine(UNITS):
        key = nice(r.get(0x00E1), "combat_unit_type_")
        units[key] = units.get(key, 0) + 1
    return {
        "file": os.path.basename(path), "date": today or "unknown", "notables": notables, "version": text(head.get(0x00EE)),
        "name": name, "tag": tags[pid], "rank": nice(head.get(0x00DF)), "government": nice(country.get(0x280F), "gov_"),
        "religion": nice(country.get(RELIGION)), "recognition": nice(country.get(0x31F7)),
        "dlc": [text(v) for v in flat(head_doc, head.get(0x55AF))], "mods": [text(v) for v in flat(head_doc, head.get(0x55B0))],
        "rules": [text(v) for v in flat(head_doc, fields(head_doc, head.get(0x0698)).get(0x2C4A))],
        "series": {label: s for code, label in SERIES.items() if (s := series(doc, country.get(code)))},
        "people": population(doc, root, held), "regions": {i: nice(states[i].get(0x06BC), "STATE_").title() for i in held},
        "industry": industries(doc, root, held), "world": world, **diplomacy(doc, root, pid, tags),
        "routes": [(nice(r.get(0x304F)), r.get(0x3126)) for _, r in records(doc, root, ROUTES) if r.get(0x0753) == pid],
        "laws": sorted((nice(r.get(0x2B0A), "law_"), nice(r.get(0x0632), "law_"), P.date(r[0x2A86]) if r.get(0x2A86) else "")
                       for r in mine(LAWS) if r.get(ACTIVE)),
        "institutions": [(nice(r.get(0x4F3E), "institution_"), r.get(0x52D6)) for r in mine(INSTITUTIONS)],
        "groups": sorted(((nice(r.get(0x001B), "ig_"), (r.get(0x4F3A) or 0) * 100, r.get(0x52DD), len(flat(doc, r.get(POPS))))
                          for r in mine(GROUPS)), key=lambda g: -g[1]),
        "movements": [nice(fields(doc, r.get(0x00DB)).get(0x00E1), "movement_") for r in mine(MOVEMENTS)],
        "technologies": sorted(nice(t) for t in have), "missing": sorted(nice(t) for t in known - have),
        "researching": nice(tech.get(0x53B1)), "queue": [nice(v) for v in flat(doc, tech.get(0x5546))],
        "journal": sorted(nice(r.get(0x00E1), "je_") for r in mine(JOURNAL) if r.get(ACTIVE)),
        "armies": [(clean(r.get(0x03BA)), ", ".join(clean(v, "mobilization_option_") for v in flat(doc, r.get(0x5B65))))
                   for r in mine(ARMIES)],
        "units": units,
        "counts": {"countries": len(countries), "states": len(states), "buildings": len(records(doc, root, BUILDINGS)),
                   "characters": len(records(doc, root, CHARACTERS))},
    }


def breakdown(people, index):
    """[(group, people, share %, standard of living, literacy %)], largest first."""
    out = {}
    for p in people:
        g = out.setdefault(p[index], [0, 0, 0, 0])
        g[0] += p[0]
        g[1] += p[0] * p[3]
        g[2] += p[1]
        g[3] += p[2]
    everyone = sum(g[0] for g in out.values()) or 1
    return [(k, size, round(100 * size / everyone, 1), round(sol / size, 1) if size else 0, round(100 * lit / work, 1) if work else 0)
            for k, (size, sol, work, lit) in sorted(out.items(), key=lambda kv: -kv[1][0]) if size]


def money(v):
    return f"{v / 1e6:,.2f} million" if v >= 1e6 else f"{v:,.0f}"


def md(m):
    last = {k: s["last"] for k, s in m["series"].items()}
    population_ = sum(p[0] for p in m["people"])
    workforce = sum(p[1] for p in m["people"])

    def rank(column):
        order = [c[0] for c in sorted(m["world"], key=lambda c: -c[column])]
        return f"{order.index(m['tag']) + 1} of {len(order)} countries" if m["tag"] in order else "unranked"

    L = [f"# Victoria 3: {m['name']}, {m['date']}", "", f"_Source: `{m['file']}`_", "", "## At a glance", ""]
    L += bullets([("Country", f"{m['name']} ({m['tag']}), {m['government']}, {m['recognition']}"), ("In-game date", m["date"]),
                  ("Standing in the game", m["rank"]), *[(p, f"{nm}, age {age}") for p, nm, _, age, *_ in m["notables"] if p in ("Ruler", "Heir")], ("GDP", f"£{money(last.get('GDP', 0))}, {rank(1)}"),
                  ("Population", f"{population_:,}, {rank(2)}"), ("Prestige", f"{last.get('Prestige', 0):,.0f}, {rank(3)}"),
                  ("Standard of living", f"{last.get('Average standard of living', 0):.2f}"),
                  ("Literacy", f"{100 * last.get('Literacy (inferred)', 0):.1f}%"), ("States", len(m["regions"])),
                  ("Technologies", f"{len(m['technologies'])} of {len(m['technologies']) + len(m['missing'])} seen in this world"),
                  ("Army and navy", f"{len(m['armies'])} formations, {sum(m['units'].values())} units"),
                  ("Researching now", m["researching"]), ("Research queue", ", ".join(m["queue"])),
                  ("State religion", m["religion"]), ("Game version", m["version"])])
    L += ["## Over the years", "", "The save keeps a weekly record of these from the start of the game; one point a year is drawn.", ""]
    year = int(m["date"].split(".")[0]) if m["date"] != "unknown" else 0
    for label, s in m["series"].items():
        values = [*s["yearly"], s["last"]]
        if "Literacy" in label:
            values = [v * 100 for v in values]
        L += chart(label, [year - (len(values) - 2) + i for i in range(len(values))], values, "year")
    columns = ["People", "Share %", "Standard of living", "Literacy %"]
    L += ["## Population", ""] + bullets([("People", population_), ("Working adults", workforce), ("Dependents", population_ - workforce)])
    for title, index in (("Profession", 4), ("Culture", 5), ("Religion", 6), ("Acceptance", 8)):
        L += [f"### By {title.lower()}", ""] + table([title, *columns], breakdown(m["people"], index))
    L += ["### By state", ""] + table(["State", *columns], [(m["regions"][k], *rest) for k, *rest in breakdown(m["people"], 7)])
    L += ["## Industry", ""] + table(["Building", "Levels", "States", "Production methods in use"],
          [(k, v[0], len(v[1]), ", ".join(sorted(v[2]))) for k, v in sorted(m["industry"].items(), key=lambda kv: (-kv[1][0], kv[0]))])
    L += ["## Politics", "", "### Interest groups", ""] + table(["Group", "Clout %", "Approval", "Pop groups following"],
          [(g, round(c, 1), a, count) for g, c, a, count in m["groups"]])
    L += [f"### Laws in force ({len(m['laws'])})", ""] + table(["Law", "Replaced", "Since"], m["laws"])
    L += ["### People in office", ""] + table(["Post", "Name", "Born", "Age", "Culture", "Religion", "Ideology", "Traits"], m["notables"])
    L += ["### Institutions", ""] + table(["Institution", "Level"], m["institutions"])
    L += ["### Political movements", "", ", ".join(f"{k} x{n}" if n > 1 else k for k, n in Counter(m["movements"]).most_common()) or "none", ""]
    L += [f"## Technology: {len(m['technologies'])} researched", "", ", ".join(m["technologies"]), ""]
    L += [f"### Researched by another country but not by you ({len(m['missing'])})", "", ", ".join(m["missing"]) or "none", ""]
    return L + military_and_world(m)


def military_and_world(m):
    L = ["## Military", ""] + table(["Unit type", "Units"], sorted(m["units"].items(), key=lambda kv: -kv[1]))
    L += table(["Formation", "Mobilisation options"], m["armies"])
    L += ["## Diplomacy", "", "Other countries are shown by the game's three-letter tags.", "", "### Agreements and rivalries", ""]
    L += table(["Kind", "With", "You started it"], sorted(m["pacts"]))
    L += ["### Relations", ""] + table(["Country", "Relation"], sorted(m["relations"], key=lambda r: -r[1]))
    L += ["### Wars on record that name you", ""] + table(["Participants", "Over (inferred)"], m["wars"])
    L += ["### Trade routes", ""] + table(["Goods", "Level"], sorted(m["routes"]))
    L += ["## The world", "", "Every country that holds a state, largest economy first.", ""]
    top = sorted(m["world"], key=lambda c: -c[1])
    L += table(["#", "Country", "GDP", "Population", "Prestige", "Standard of living", "States", "Government", "Recognition", "Ruler"],
               [(i + 1, c[0] + (" (you)" if c[0] == m["tag"] else ""), money(c[1]), c[2], round(c[3]),
                 None if c[4] is None else round(c[4], 1), c[5], c[6], c[7], c[8]) for i, c in enumerate(top)])
    L += [f"## Active journal entries ({len(m['journal'])})", "", ", ".join(m["journal"]) or "none", ""]
    L += ["## World totals", ""] + table(["What", "Records"], list(m["counts"].items()))
    L += ["## Settings, DLC and mods", "", "Game rules: " + ", ".join(m["rules"]), "", "DLC: " + ", ".join(m["dlc"]), "",
          "Mods: " + (", ".join(m["mods"]) or "none"), ""]
    L += ["## How far to trust this", "", "The save names its fields by number and ships no table, so each field used here was "
          "identified from its values and cross-checked: population against the country totals, standard of living and literacy "
          "against the recorded series. Treasury, debt, budget lines, market prices are not decoded. "
          "Names are the game's text keys, so accented letters can look odd.", ""]
    return L


def row(m):
    last = {k: s["last"] for k, s in m["series"].items()}
    return m["name"], {"In-game date": m["date"], "GDP": round(last.get("GDP", 0)), "Population": sum(p[0] for p in m["people"]),
                       "Standard of living": round(last.get("Average standard of living", 0), 2),
                       "Prestige": round(last.get("Prestige", 0)), "States": len(m["regions"]),
                       "Technologies": len(m["technologies"]), "Military units": sum(m["units"].values())}


def seen(m):
    return {"Technology": m["technologies"], "Law": [a for a, _, _ in m["laws"]], "State": list(m["regions"].values()),
            "Journal entry": m["journal"], "Building type": list(m["industry"])}
