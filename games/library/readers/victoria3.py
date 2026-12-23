"""Victoria 3 saves (.v3). The game stores field names as numeric ids and ships no table, so the fields used
here were identified from the values they hold in real 1.8.7 saves; the report says where that is inference."""
import io, os, zipfile

from lib import paradox as P
from lib.common import SaveError, bullets, table

NAME = "Victoria 3"
SUFFIXES = (".v3",)
_TAIL = "Paradox Interactive/Victoria 3/save games"
ROOTS = (f"~/.local/share/{_TAIL}", f"~/Documents/{_TAIL}", f"/mnt/*/Documents/{_TAIL}", f"/mnt/*/Backup/Documents/{_TAIL}")
# databases (manager id) and record fields
COUNTRIES, STATES, LAWS, INSTITUTIONS, GROUPS, TECH, JOURNAL, ARMIES, POPS, BUILDINGS, CHARACTERS, CULTURES = (
    0x31BF, 0x09CD, 0x5705, 0x4F43, 0x30A6, 0x31A9, 0x4F0F, 0x5A7D, 0x3160, 0x337C, 0x3247, 0x5326)
RECORDS, OWNER, TAG, ACTIVE, RELIGION = 0x05AB, 0x2840, 0x07DD, 0x2AB2, 0x27E3
SERIES = {0x3F16: "GDP (inferred from its size)", 0x2939: "Prestige (inferred from its size)",
          0x2FA7: "Recorded series 3 (meaning unknown)", 0x4F2F: "Recorded series 4 (meaning unknown)"}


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


def read(path):
    with open(path, "rb") as fh:
        raw = fh.read()
    if raw[:3] != b"SAV":
        raise SaveError("not a Victoria 3 save")
    start, zipped = raw.find(b"\n") + 1, raw.find(b"PK\x03\x04")
    if zipped < 0:
        raise SaveError("no packed game state (unsupported save layout)")
    head_doc = P.Binary(raw[:zipped], start=start)
    head = fields(head_doc, fields(head_doc, head_doc.root).get(0x55AD))
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            state = z.read("gamestate")
    except (KeyError, zipfile.BadZipFile) as e:
        raise SaveError(str(e))
    doc = P.Binary(state)
    root = fields(doc, doc.root)
    countries = records(doc, root, COUNTRIES)
    name = text(head.get(0x001B))
    tags = {int(k): text(r.get(TAG)) for k, r in countries}
    # the header names the country; the played record is the one tagged after it (Sweden -> SWE)
    played = next(((int(k), r) for k, r in countries if text(r.get(TAG)) == name[:3].upper()), None)
    if played is None:
        raise SaveError(f"could not find the played country {name!r}")
    pid, country = played
    mine = lambda manager: [r for _, r in records(doc, root, manager) if r.get(OWNER) == pid]
    states = {int(k): r for k, r in records(doc, root, STATES)}
    laws = mine(LAWS)
    tech = next(iter(mine(TECH)), {})
    pops = records(doc, root, POPS)
    hours = head.get(0x3245, 0)
    return {
        "file": os.path.basename(path), "date": P.date(hours) if hours else "unknown", "version": text(head.get(0x00EE)),
        "name": name, "tag": tags[pid], "rank": text(head.get(0x00DF)), "government": text(country.get(0x280F)).removeprefix("gov_"),
        "religion": text(country.get(RELIGION)), "recognition": text(country.get(0x31F7)),
        "dlc": [text(v) for v in flat(head_doc, head.get(0x55AF))], "mods": [text(v) for v in flat(head_doc, head.get(0x55B0))],
        "rules": [text(v) for v in flat(head_doc, fields(head_doc, head.get(0x0698)).get(0x2C4A))],
        "series": {label: s for code, label in SERIES.items() if (s := series(doc, country.get(code)))},
        "states": [text(states.get(i, {}).get(0x06BC)).removeprefix("STATE_").replace("_", " ").title() for i in flat(doc, country.get(STATES))],
        "laws": sorted((text(r.get(0x2B0A)).removeprefix("law_"), text(r.get(0x0632)).removeprefix("law_"),
                        P.date(r[0x2A86]) if r.get(0x2A86) else "") for r in laws if r.get(ACTIVE)),
        "institutions": [(text(r.get(0x4F3E)).removeprefix("institution_"), r.get(0x52D6)) for r in mine(INSTITUTIONS)],
        "groups": [(text(r.get(TAG)).removeprefix("ig_"), text(r.get(0x001B)).removeprefix("ig_"), len(flat(doc, r.get(POPS)))) for r in mine(GROUPS)],
        "technologies": [text(v) for v in flat(doc, tech.get(0x5BAD))], "researching": text(tech.get(0x53B1)),
        "queue": [text(v) for v in flat(doc, tech.get(0x5546))],
        "journal": sorted(text(r.get(0x00E1)).removeprefix("je_") for r in mine(JOURNAL) if r.get(ACTIVE)),
        "armies": [(text(r.get(0x03BA)).replace("_", " "), ", ".join(text(v).removeprefix("mobilization_option_") for v in flat(doc, r.get(0x5B65)))) for r in mine(ARMIES)],
        "countries": sorted((text(r.get(TAG)), text(r.get(0x280F)).removeprefix("gov_"), text(r.get(0x31F7)), text(r.get(RELIGION)),
                             len(flat(doc, r.get(STATES)))) for _, r in countries if flat(doc, r.get(STATES))),
        "counts": {"countries": len(countries), "states": len(states), "pops": len(pops),
                   "buildings": len(records(doc, root, BUILDINGS)), "characters": len(records(doc, root, CHARACTERS))},
    }


def md(m):
    L = [f"# Victoria 3: {m['name']}, {m['date']}", "", f"_Source: `{m['file']}`_", ""]
    L += bullets([("Game version", m["version"]), ("Rank", m["rank"].replace("_", " ")), ("Government", m["government"].replace("_", " ")),
                  ("State religion", m["religion"]), ("Recognition", m["recognition"]), ("States held", len(m["states"])),
                  ("Technologies researched", len(m["technologies"])), ("Researching now", m["researching"]),
                  ("Research queue", ", ".join(m["queue"]))])
    for label, s in m["series"].items():
        L += [f"## {label}", ""] + bullets([("Weekly points recorded", s["points"]), ("First", s["first"]), ("Latest", s["last"])])
        if "unknown" not in label:
            L += table(["Year of the series", "Value"], [(i + 1, v) for i, v in enumerate(s["yearly"])])
    L += ["## States", "", ", ".join(m["states"]) or "_none_", ""]
    L += [f"## Laws in force ({len(m['laws'])})", ""] + table(["Law", "Replaced", "Since"], m["laws"])
    L += ["## Institutions", ""] + table(["Institution", "Level"], m["institutions"])
    L += ["## Interest groups", ""] + table(["Group", "Name in game", "Pops following"], m["groups"])
    L += [f"## Technologies ({len(m['technologies'])})", "", ", ".join(m["technologies"]).replace("_", " "), ""]
    L += [f"## Active journal entries ({len(m['journal'])})", "", ", ".join(m["journal"]).replace("_", " ") or "_none_", ""]
    L += ["## Military formations", ""] + table(["Formation", "Mobilisation options"], m["armies"])
    L += [f"## Countries holding land ({len(m['countries'])})", ""] + table(["Tag", "Government", "Recognition", "Religion", "States"], m["countries"])
    L += ["## World totals", ""] + table(["What", "Records"], list(m["counts"].items()))
    L += ["## Settings, DLC and mods", "", "Game rules: " + ", ".join(m["rules"]), "", "DLC: " + ", ".join(m["dlc"]), "",
          "Mods: " + (", ".join(m["mods"]) or "none"), ""]
    L += ["## Not decoded", "", "Population figures, which state each pop and building belongs to, the treasury and debt, diplomacy and trade are not "
          "decoded. Field names are numeric in the save; those used here were identified from their values.", ""]
    return L


def row(m):
    last = lambda prefix: next((s["last"] for k, s in m["series"].items() if k.startswith(prefix)), None)
    return f"{m['name']}", {"In-game date": m["date"], "GDP (inferred)": last("GDP"), "Prestige (inferred)": last("Prestige"),
                            "States": len(m["states"]), "Technologies": len(m["technologies"]), "Laws": len(m["laws"])}


def seen(m):
    return {"Technology": m["technologies"], "Law": [a for a, _, _ in m["laws"]], "State": m["states"], "Journal entry": m["journal"]}
