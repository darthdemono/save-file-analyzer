"""Europa Universalis IV saves, text and binary (ironman style).
Binary saves need db/eu4_tokens.json, learned from your own saves by tools/eu4_tokens.py.
Reading a save takes a few seconds, so results are cached under ~/.cache/save-file-analyzer."""
import hashlib, json, os, re, zipfile
from pathlib import Path

from lib import eu4_loc as loc, eu4_timeline, eu4_world, paradox as P
from lib.common import SaveError, bullets, table


def wcol(rows, *idx, namer=loc.name):
    return [tuple(namer(v) if j in idx else v for j, v in enumerate(r)) for r in rows]


def units(kinds):
    """"western_infantry x3, galley x1" with the unit ids named."""
    return ", ".join(f"{loc.name(k)} x{n}" for k, _, n in (p.rpartition(" x") for p in kinds.split(", ") if p))

NAME = "Europa Universalis IV"
SUFFIXES = (".eu4",)
_TAIL = "Paradox Interactive/Europa Universalis IV*/save games"
ROOTS = (f"~/.local/share/{_TAIL}", f"~/Documents/{_TAIL}", f"~/Games/Heroic/Prefixes/*/drive_c/users/steamuser/Documents/{_TAIL}", f"/mnt/*/Documents/{_TAIL}", f"/mnt/*/Backup/Documents/{_TAIL}")
CACHE = Path(os.path.expanduser("~/.cache/save-file-analyzer/eu4"))
TOKENS = Path(__file__).resolve().parent.parent / "db" / "eu4_tokens.json"
VERSION = 5
_names = None
TAG = re.compile(r"^(---|[A-Z][A-Z0-9]{2})$")


def names():
    global _names
    if _names is None:
        _names = {int(k): v for k, v in json.loads(TOKENS.read_text()).items()} if TOKENS.exists() else {}
        _names.setdefault(0x284B, "yes")  # the engine's words for true and false when used as values
        _names.setdefault(0x284C, "no")
    return _names


def parts(path):
    try:
        with open(path, "rb") as fh:
            head = fh.read(2)
        if head == b"PK":
            with zipfile.ZipFile(path) as z:
                raw = {n: z.read(n) for n in z.namelist() if n in ("meta", "gamestate")}
        else:
            raw = {"gamestate": Path(path).read_bytes()}
    except zipfile.BadZipFile as e:
        raise SaveError(str(e))
    out = {}
    for name, data in raw.items():
        if data[:6] == b"EU4bin":
            if not names():
                raise SaveError("binary save: it needs db/eu4_tokens.json, built from your own saves by tools/eu4_tokens.py on the "
                                "command line (the web page has no such table)")
            out[name] = P.Binary(data, names(), 6)
        elif data[:6] == b"EU4txt":
            out[name] = P.Text(data, 6)
        else:
            raise SaveError("not an EU4 save")
    if "gamestate" not in out:
        raise SaveError("save has no gamestate")
    return out


def plain(doc, value, key=""):
    """A value ready to show: binary dates turned into calendar dates, booleans into yes/no."""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, int) and 43_000_000 < value < 80_000_000:
        return P.date(value)
    if isinstance(value, P.Tok):
        return str(value)
    if isinstance(value, float):
        return round(value, 3)
    return value


def dct(doc, block):
    """name -> first value, for one block."""
    out = {}
    if isinstance(block, P.Block):
        for k, v in doc.items(block):
            if k is not None:
                out.setdefault(str(k), v)
    return out


def values(doc, block):
    return [plain(doc, v) for k, v in doc.items(block) if k is None] if isinstance(block, P.Block) else []


def num(v, default=0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def scalars(doc, block):
    """Every named single value of a block, plus lists joined; unnamed binary fields are counted, not shown."""
    rows, unknown = {}, 0
    for k, v in doc.items(block):
        if k is None:
            continue
        if isinstance(k, P.Tok):
            unknown += 1
            continue
        key = str(plain(doc, k))
        if isinstance(v, P.Block):
            listed = values(doc, v)
            if listed and len(listed) == len(doc.items(v)) and not any(isinstance(x, tuple) for x in listed):
                v = ", ".join(str(x) for x in listed[:30]) + (f" (+{len(listed) - 30})" if len(listed) > 30 else "")
            else:
                continue
        else:
            v = plain(doc, v)
        rows[key] = f"{rows[key]}, {v}" if key in rows else v
    return rows, unknown


def _history(doc, block):
    """Dated entries of a history block, one line each."""
    out = []
    for k, v in doc.items(block) if isinstance(block, P.Block) else []:
        stamp = str(plain(doc, k))
        if not re.match(r"^-?\d+\.\d+\.\d+$", stamp) or not isinstance(v, P.Block):
            continue
        for what, x in doc.items(v):
            if isinstance(what, P.Tok) or what is None:
                continue
            if isinstance(x, P.Block):
                d = dct(doc, x)
                x = d.get("name", "")
                if "ADM" in d:
                    x = f"{x} ({plain(doc, d['ADM'])}/{plain(doc, d.get('DIP'))}/{plain(doc, d.get('MIL'))})"
                if "dynasty" in d:
                    x = f"{x}, {plain(doc, d['dynasty'])}"
            out.append((stamp, str(what), plain(doc, x)))
    return out


def _units(doc, block, unit):
    """Armies or navies: name, size and unit types."""
    out = []
    for k, v in doc.items(block):
        if str(k) != ("army" if unit == "regiment" else "navy") or not isinstance(v, P.Block):
            continue
        items = doc.items(v)
        kinds = {}
        for key, x in items:
            if str(key) == unit:
                kind = str(plain(doc, dct(doc, x).get("type", "?")))
                kinds[kind] = kinds.get(kind, 0) + 1
        name = next((plain(doc, x) for key, x in items if str(key) == "name"), "")
        out.append((name, sum(kinds.values()), ", ".join(f"{a} x{b}" for a, b in sorted(kinds.items()))))
    return out


def _regiments(doc, block, provinces):
    """Every regiment and ship: (army or navy, where it is, name, type, home province, morale)."""
    names = {}
    for k, v in doc.items(provinces) if isinstance(provinces, P.Block) else []:
        names[str(k).lstrip("-")] = v

    def place(value):
        number = str(int(num(value))) if value not in (None, "") else ""
        found = dct(doc, names[number]).get("name") if number in names else None
        return str(plain(doc, found)) if found is not None else number

    out = []
    for k, v in doc.items(block):
        if str(k) not in ("army", "navy") or not isinstance(v, P.Block):
            continue
        items = doc.items(v)
        first = {str(key): x for key, x in reversed(items)}
        for key, x in items:
            if str(key) in ("regiment", "ship"):
                d = dct(doc, x)
                out.append((str(plain(doc, first.get("name", ""))), place(first.get("location")), str(plain(doc, d.get("name", ""))),
                            str(plain(doc, d.get("type", "?"))), place(d.get("home")),
                            num(d["morale"]) if "morale" in d else None))
    return out


def _development(doc, d):
    return num(plain(doc, d.get("development", d.get("realm_development", d.get("raw_development")))))


def _country(doc, block):
    d = dct(doc, block)
    tech = dct(doc, d.get("technology"))
    return {"development": _development(doc, d), "realm": num(d.get("realm_development")),
            "income": num(d.get("estimated_monthly_income")), "treasury": num(d.get("treasury")), "prestige": num(d.get("prestige")),
            "tech": "/".join(str(plain(doc, tech.get(x, "-"))) for x in ("adm_tech", "dip_tech", "mil_tech")),
            "rank": plain(doc, d.get("score_place", d.get("great_power_rank"))), "religion": plain(doc, d.get("religion"))}


def _extract(path):
    docs = parts(path)
    game = docs["gamestate"]
    meta_doc = docs.get("meta", game)
    meta = dct(meta_doc, meta_doc.root)
    root = game.items(game.root)
    top = {}
    for k, v in root:
        top.setdefault(str(k), v)
    player = str(meta.get("player", top.get("player", "")))
    date = plain(game, meta.get("date", top.get("date")))
    countries = dct(game, top.get("countries"))
    if player not in countries:
        raise SaveError(f"player country {player!r} not found; the field name table may not cover this version")
    block = countries[player]
    d = dct(game, block)
    fields, unknown = scalars(game, block)
    version = dct(meta_doc, meta.get("savegame_version"))
    m = {"file": os.path.basename(path), "date": str(date), "player": player,
         "countryName": plain(meta_doc, meta.get("displayed_country_name", player)),
         "version": ".".join(str(version.get(x)) for x in ("first", "second", "third", "forth")) + f" {version.get('name', '')}",
         "campaign": str(meta.get("campaign_id", top.get("campaign_id", ""))), "binary": game.binary,
         "multiplayer": plain(meta_doc, meta.get("multi_player")), "dlc": values(meta_doc, meta.get("dlc_enabled")),
         "mods": [str(plain(meta_doc, dct(meta_doc, v).get("name"))) for k, v in meta_doc.items(meta["mods_enabled_names"])] if isinstance(meta.get("mods_enabled_names"), P.Block) else [],
         "fields": fields, "unknownFields": unknown, "summary": _country(game, block)}
    m["ideas"] = [(k, plain(game, v)) for k, v in dct(game, d.get("active_idea_groups")).items()]
    m["technology"] = {k: plain(game, v) for k, v in dct(game, d.get("technology")).items()}
    government = dct(game, d.get("government"))
    reforms = dct(game, government.get("reform_stack")).get("reforms")
    m["government"] = plain(game, government.get("government", "")) if government else ""
    m["reforms"] = values(game, reforms)
    ledger = dct(game, d.get("ledger"))
    m["ledger"] = {k: values(game, v) for k, v in ledger.items() if isinstance(v, P.Block)}
    m["powers"] = values(game, d.get("powers"))
    m["history"] = _history(game, d.get("history"))
    m["armies"], m["navies"] = _units(game, block, "regiment"), _units(game, block, "ship")
    m["regiments"] = _regiments(game, block, top.get("provinces"))
    m["missions"] = values(game, d.get("completed_missions"))
    m["timeline"] = eu4_timeline.extract(game, root, top, block, player, str(date))
    m["wars"] = m["timeline"]["wars"]
    provinces = []
    for k, v in game.items(top["provinces"]) if isinstance(top.get("provinces"), P.Block) else []:
        p = dct(game, v)
        if str(p.get("owner")) == player:
            dev = [num(p.get(x)) for x in ("base_tax", "base_production", "base_manpower")]
            provinces.append([plain(game, p.get("name")), *dev, sum(dev), plain(game, p.get("trade_goods", "")),
                              plain(game, p.get("religion", "")), plain(game, p.get("culture", ""))])
    m["provinces"] = sorted(provinces, key=lambda r: -r[4])
    m["world"] = eu4_world.extract(game, top, block, player, str(date), plain, dct(game, top.get("provinces")))
    others, m["tagNames"] = [], {}
    for tag, v in countries.items():
        if isinstance(v, P.Block) and TAG.match(tag):
            own = dct(game, v).get("name")  # custom and colonial nations carry their own name
            if own and str(own) != tag:
                m["tagNames"][tag] = str(own)
    for tag, v in countries.items():
        if isinstance(v, P.Block) and TAG.match(tag):
            dev = _development(game, dct(game, v))
            if dev > 0:
                others.append((dev, tag, v))
    m["alive"] = len(others)
    m["top"] = [dict(_country(game, v), tag=tag) for _, tag, v in sorted(others, key=lambda x: -x[0])[:20]]
    return m


def read(path):
    st = os.stat(path)
    key = hashlib.sha1(f"{VERSION}|{os.path.abspath(path)}|{st.st_size}|{st.st_mtime_ns}|{sorted(names().items())}".encode()).hexdigest()
    cached = CACHE / f"{key}.json"
    if cached.exists():
        return json.loads(cached.read_text())
    try:
        m = _extract(path)
    except (KeyError, IndexError, TypeError, AttributeError, UnicodeError, P.struct.error) as e:
        raise SaveError(f"could not parse: {type(e).__name__}: {e}")
    CACHE.mkdir(parents=True, exist_ok=True)
    cached.write_text(json.dumps(m, ensure_ascii=False, default=str))
    return json.loads(cached.read_text())


SHARED = ("DLC and mods", "Not decoded", "Largest countries in the world")


def md(m):
    s = m["summary"]

    def tag(t):
        return loc.country(t, m["tagNames"])

    title = m["countryName"] if m["countryName"] != m["player"] else loc.text(m["player"]) or m["player"]
    L = [f"# EU4: {title} ({m['player']}), {m['date']}", "", f"_Source: `{m['file']}`_", "", "## At a glance", ""]
    dev = [c["development"] for c in m["top"]]
    wars = [w for w in m["wars"] if w["active"]]
    L += bullets([("Provinces", len(m["provinces"])), ("Armies", f"{len(m['armies'])}, {sum(a[1] for a in m['armies'])} regiments"),
                  ("Navies", f"{len(m['navies'])}, {sum(n[1] for n in m['navies'])} ships"),
                  ("Wars being fought", ", ".join(w["name"] for w in wars) or "none"),
                  ("Countries with more development", sum(d > s["development"] for d in dev) if dev and min(dev) < s["development"] else None)])
    L += bullets([("Game version", m["version"]), ("Save encoding", "binary" if m["binary"] else "text"), ("Development", s["development"]),
                  ("Realm development", s["realm"]), ("Monthly income (estimate)", s["income"]), ("Treasury", s["treasury"]),
                  ("Prestige", s["prestige"]), ("Technology adm/dip/mil", s["tech"]), ("Score place", s["rank"]),
                  ("Religion", loc.name(s["religion"])), ("Government", loc.name(m["government"])), ("Monarch points adm/dip/mil", ", ".join(map(str, m["powers"]))),
                  ("Countries alive", m["alive"]), ("Multiplayer", m["multiplayer"])])
    L += eu4_timeline.md(m["timeline"], m["ledger"], loc.name, tag)
    L += eu4_world.md(m["world"], m["player"], m["tagNames"])
    if m["reforms"]:
        L += ["## Government reforms", "", ", ".join(str(loc.name(r)) for r in m["reforms"]), ""]
    L += [f"## Idea groups ({len(m['ideas'])})", ""] + table(["Group", "Ideas unlocked"], wcol(m["ideas"], 0))
    L += [f"## Provinces owned ({len(m['provinces'])})", ""]
    provinces = wcol(m["provinces"], 5, 6, 7)
    L += table(["Province", "Tax", "Production", "Manpower", "Total", "Trade good", "Religion", "Culture"], provinces)
    for title, column in (("trade good", 5), ("religion", 6), ("culture", 7)):
        groups = {}
        for p in provinces:
            entry = groups.setdefault(p[column], [0, 0])
            entry[0] += 1
            entry[1] += num(p[4])
        L += [f"### Provinces by {title}", ""]
        L += table([title.capitalize(), "Provinces", "Development"], [(k, n, round(d, 1)) for k, (n, d) in sorted(groups.items(), key=lambda kv: -kv[1][1])])
    L += [f"## Armies ({len(m['armies'])})", ""] + table(["Army", "Regiments", "Types"], wcol(m["armies"], 2, namer=units))
    L += [f"## Navies ({len(m['navies'])})", ""] + table(["Navy", "Ships", "Types"], wcol(m["navies"], 2, namer=units))
    L += [f"## Every regiment and ship ({len(m['regiments'])})", ""]
    L += table(["Army or navy", "Stationed in", "Name", "Type", "Home province", "Morale"],
               [(a, b, c, k.replace("_", " ").title(), h, mo) for a, b, c, k, h, mo in m["regiments"]])
    if m["missions"]:
        L += [f"## Missions completed ({len(m['missions'])})", "", ", ".join(map(str, m["missions"])), ""]
    L += [f"## Country history ({len(m['history'])})", ""] + table(["Date", "Event", "Detail"], [(d, loc.name(what), tag(x) if what == "changed_tag_from" else loc.known(x))
                                                  for d, what, x in m["history"]])
    L += ["## Largest countries in the world", ""]
    L += table(["Country", "Development", "Income", "Treasury", "Prestige", "Tech", "Religion"],
               wcol([(tag(c["tag"]), c["development"], c["income"], c["treasury"], c["prestige"], c["tech"], c["religion"]) for c in m["top"]], 6))
    L += [f"## Every recorded value of {m['player']}", ""] + table(["Field", "Value"], [(k, loc.known(v)) for k, v in sorted(m["fields"].items())])
    L += ["## DLC and mods", "", ", ".join(map(str, m["dlc"])) or "_no DLC_", "", ", ".join(m["mods"]) or "_no mods_", ""]
    L += ["## Not decoded", "",
          (f"{m['unknownFields']} fields of the country block have no known name in this binary save and are left out. " if m["binary"] else "")
          + "Armies and navies are placed by province only.", ""]
    return L


def row(m):
    s = m["summary"]
    return f"{m['player']} campaign {m['campaign'][:8]}", {
        "In-game date": m["date"], "Development": s["development"], "Provinces": len(m["provinces"]), "Income": s["income"],
        "Treasury": s["treasury"], "Prestige": s["prestige"], "Tech": s["tech"], "Regiments": sum(a[1] for a in m["armies"]),
        "Ships": sum(n[1] for n in m["navies"]), "Ideas": sum(int(num(i[1])) for i in m["ideas"])}


def seen(m):
    return {"Idea group": [loc.name(i[0]) for i in m["ideas"]], "War": [w["name"] for w in m["wars"]], "Mission": m["missions"]}
