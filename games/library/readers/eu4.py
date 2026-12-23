"""Europa Universalis IV saves, text and binary (ironman style).
Binary saves need db/eu4_tokens.json, learned from your own saves by tools/eu4_tokens.py.
Reading a save takes a few seconds, so results are cached under ~/.cache/save-file-analyzer."""
import hashlib, json, os, re, zipfile
from pathlib import Path

from lib import paradox as P
from lib.common import SaveError, bullets, table


def words(v):
    """Game ids as words, comma lists piece by piece: naval_supplies -> Naval supplies. Other values pass through."""
    if not isinstance(v, str):
        return v
    return ", ".join(p.replace("_", " ")[:1].upper() + p.replace("_", " ")[1:] for p in v.split(", "))


def wcol(rows, *idx):
    return [tuple(words(v) if j in idx else v for j, v in enumerate(r)) for r in rows]

NAME = "Europa Universalis IV"
SUFFIXES = (".eu4",)
_TAIL = "Paradox Interactive/Europa Universalis IV*/save games"
ROOTS = (f"~/.local/share/{_TAIL}", f"~/Documents/{_TAIL}", f"/mnt/*/Documents/{_TAIL}", f"/mnt/*/Backup/Documents/{_TAIL}")
CACHE = Path(os.path.expanduser("~/.cache/save-file-analyzer/eu4"))
TOKENS = Path(__file__).resolve().parent.parent / "db" / "eu4_tokens.json"
VERSION = 2
_names = None
TAG = re.compile(r"^(---|[A-Z][A-Z0-9]{2})$")


def names():
    global _names
    if _names is None:
        _names = {int(k): v for k, v in json.loads(TOKENS.read_text()).items()} if TOKENS.exists() else {}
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


def _wars(doc, root, player):
    out = []
    for k, v in root:
        if str(k) not in ("active_war", "previous_war") or not isinstance(v, P.Block):
            continue
        war, sides = {}, {"attackers": [], "defenders": []}
        for key, x in doc.items(v):
            key = str(key)
            if key in sides:
                sides[key] += values(doc, x) if isinstance(x, P.Block) else [plain(doc, x)]
            else:
                war.setdefault(key, x)
        history = _history(doc, war.get("history"))
        dates = sorted((stamp for stamp, _, _ in history), key=lambda s: [int(p) for p in s.split(".")])
        joined = [x for _, what, x in history if what in ("add_attacker", "add_defender")]
        if player not in sides["attackers"] + sides["defenders"] + joined:
            continue
        out.append({"name": plain(doc, war.get("name", "")), "active": str(k) == "active_war",
                    "side": "attacker" if player in sides["attackers"] or ("add_attacker", player) in [(w, x) for _, w, x in history] else "defender",
                    "from": dates[0] if dates else "", "to": "" if str(k) == "active_war" else (dates[-1] if dates else ""),
                    "attackers": sides["attackers"] or [x for _, w, x in history if w == "add_attacker"],
                    "defenders": sides["defenders"] or [x for _, w, x in history if w == "add_defender"]})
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
    m["rivals"] = [plain(game, dct(game, v).get("country")) for k, v in game.items(block) if str(k) == "rival"]
    m["missions"] = values(game, d.get("completed_missions"))
    m["wars"] = _wars(game, root, player)
    provinces = []
    for k, v in game.items(top["provinces"]) if isinstance(top.get("provinces"), P.Block) else []:
        p = dct(game, v)
        if str(p.get("owner")) == player:
            dev = [num(p.get(x)) for x in ("base_tax", "base_production", "base_manpower")]
            provinces.append([plain(game, p.get("name")), *dev, sum(dev), plain(game, p.get("trade_goods", "")),
                              plain(game, p.get("religion", "")), plain(game, p.get("culture", ""))])
    m["provinces"] = sorted(provinces, key=lambda r: -r[4])
    others = []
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
    key = hashlib.sha1(f"{VERSION}|{os.path.abspath(path)}|{st.st_size}|{st.st_mtime_ns}|{len(names())}".encode()).hexdigest()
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
    L = [f"# EU4: {m['countryName']} ({m['player']}), {m['date']}", "", f"_Source: `{m['file']}`_", "", "## At a glance", ""]
    dev = [c["development"] for c in m["top"]]
    wars = [w for w in m["wars"] if w["active"]]
    L += bullets([("Provinces", len(m["provinces"])), ("Armies", f"{len(m['armies'])}, {sum(a[1] for a in m['armies'])} regiments"),
                  ("Navies", f"{len(m['navies'])}, {sum(n[1] for n in m['navies'])} ships"),
                  ("Wars being fought", ", ".join(w["name"] for w in wars) or "none"),
                  ("Countries with more development", sum(d > s["development"] for d in dev) if dev and min(dev) < s["development"] else None)])
    L += bullets([("Game version", m["version"]), ("Save encoding", "binary" if m["binary"] else "text"), ("Development", s["development"]),
                  ("Realm development", s["realm"]), ("Monthly income (estimate)", s["income"]), ("Treasury", s["treasury"]),
                  ("Prestige", s["prestige"]), ("Technology adm/dip/mil", s["tech"]), ("Score place", s["rank"]),
                  ("Religion", s["religion"]), ("Government", m["government"]), ("Monarch points adm/dip/mil", ", ".join(map(str, m["powers"]))),
                  ("Countries alive", m["alive"]), ("Multiplayer", m["multiplayer"])])
    if m["reforms"]:
        L += ["## Government reforms", "", ", ".join(map(str, m["reforms"])), ""]
    L += [f"## Idea groups ({len(m['ideas'])})", ""] + table(["Group", "Ideas unlocked"], wcol(m["ideas"], 0))
    L += [f"## Provinces owned ({len(m['provinces'])})", ""]
    L += table(["Province", "Tax", "Production", "Manpower", "Total", "Trade good", "Religion", "Culture"], wcol(m["provinces"], 5, 6, 7))
    for title, column in (("trade good", 5), ("religion", 6), ("culture", 7)):
        groups = {}
        for p in m["provinces"]:
            entry = groups.setdefault(p[column], [0, 0])
            entry[0] += 1
            entry[1] += num(p[4])
        L += [f"### Provinces by {title}", ""]
        L += table([title.capitalize(), "Provinces", "Development"], [(words(k), n, round(d, 1)) for k, (n, d) in sorted(groups.items(), key=lambda kv: -kv[1][1])])
    L += [f"## Armies ({len(m['armies'])})", ""] + table(["Army", "Regiments", "Types"], wcol(m["armies"], 2))
    L += [f"## Navies ({len(m['navies'])})", ""] + table(["Navy", "Ships", "Types"], wcol(m["navies"], 2))
    L += [f"## Wars involving {m['player']} ({len(m['wars'])})", ""]
    L += table(["War", "Side", "From", "To", "Attackers", "Defenders"],
               [(w["name"], w["side"], w["from"], "ongoing" if w["active"] else w["to"], ", ".join(map(str, w["attackers"])), ", ".join(map(str, w["defenders"]))) for w in m["wars"]])
    if m["rivals"]:
        L += ["## Rivals", "", ", ".join(map(str, m["rivals"])), ""]
    if m["missions"]:
        L += [f"## Missions completed ({len(m['missions'])})", "", ", ".join(map(str, m["missions"])), ""]
    if m["ledger"]:
        L += ["## Ledger (categories in the game's order)", ""]
        L += table(["Line", "Values", "Sum"], [(k, ", ".join(str(x) for x in v), round(sum(num(x) for x in v), 2)) for k, v in m["ledger"].items()])
    L += [f"## Country history ({len(m['history'])})", ""] + table(["Date", "Event", "Detail"], m["history"])
    L += ["## Largest countries in the world", ""]
    L += table(["Country", "Development", "Income", "Treasury", "Prestige", "Tech", "Religion"],
               wcol([(c["tag"], c["development"], c["income"], c["treasury"], c["prestige"], c["tech"], c["religion"]) for c in m["top"]], 6))
    L += [f"## Every recorded value of {m['player']}", ""] + table(["Field", "Value"], sorted(m["fields"].items()))
    L += ["## DLC and mods", "", ", ".join(map(str, m["dlc"])) or "_no DLC_", "", ", ".join(m["mods"]) or "_no mods_", ""]
    L += ["## Not decoded", "",
          (f"{m['unknownFields']} fields of the country block have no known name in this binary save and are left out. " if m["binary"] else "")
          + "Diplomacy, trade nodes, estates and unit positions are not broken out.", ""]
    return L


def row(m):
    s = m["summary"]
    return f"{m['player']} campaign {m['campaign'][:8]}", {
        "In-game date": m["date"], "Development": s["development"], "Provinces": len(m["provinces"]), "Income": s["income"],
        "Treasury": s["treasury"], "Prestige": s["prestige"], "Tech": s["tech"], "Regiments": sum(a[1] for a in m["armies"]),
        "Ships": sum(n[1] for n in m["navies"]), "Ideas": sum(int(num(i[1])) for i in m["ideas"])}


def seen(m):
    return {"Idea group": [i[0] for i in m["ideas"]], "War": [w["name"] for w in m["wars"]], "Mission": m["missions"]}
