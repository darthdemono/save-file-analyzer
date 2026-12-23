"""Crusader Kings II saves (.ck2): Clausewitz text, usually zipped. Ironman binary saves are not read.

The save names provinces and dynasties founded in play. Trait numbers, historical dynasties and proper title names
need db/ck2_names.json, built from your own install by tools/ck2_names.py; without it they show as numbers or keys."""
import json, os, re, zipfile
from collections import Counter
from pathlib import Path

from lib import paradox as P
from lib.common import SaveError, bullets, table

NAME = "Crusader Kings II"
SUFFIXES = (".ck2",)
_TAIL = "Paradox Interactive/Crusader Kings II/save games"
ROOTS = (f"~/Documents/{_TAIL}", "~/.paradoxinteractive/Crusader Kings II/save games", f"~/.local/share/{_TAIL}",
         f"/mnt/*/Documents/{_TAIL}", f"/mnt/*/Backup/Documents/{_TAIL}",
         f"~/Games/Heroic/Prefixes/*/drive_c/users/*/Documents/{_TAIL}",
         f"~/Games/SteamLibrary/steamapps/compatdata/203770/pfx/drive_c/users/steamuser/Documents/{_TAIL}")
TABLE = Path(__file__).resolve().parent.parent / "db" / "ck2_names.json"
LIMIT = 1 << 30
RANKS = {"e": "Empire", "k": "Kingdom", "d": "Duchy", "c": "County", "b": "Barony"}
JOBS = {"job_chancellor": "Chancellor", "job_marshal": "Marshal", "job_treasurer": "Steward", "job_spymaster": "Spymaster",
        "job_spiritual": "Court chaplain"}
SKILLS = ("Diplomacy", "Martial", "Stewardship", "Intrigue", "Learning")
DAMAGED = "\N{REPLACEMENT CHARACTER}".encode().decode("cp1252")


def names():
    """The optional table; empty without it."""
    data = json.loads(TABLE.read_text(encoding="utf-8")) if TABLE.exists() else {}
    return {"traits": data.get("traits", []), "dynasties": data.get("dynasties", {}), "loc": data.get("loc", {})}


def load(path):
    try:
        with open(path, "rb") as fh:
            zipped = fh.read(2) == b"PK"
        if zipped:
            with zipfile.ZipFile(path) as z:
                if not z.infolist():
                    raise SaveError("empty archive")
                member = max(z.infolist(), key=lambda i: (i.filename.lower().endswith(".ck2"), i.file_size))
                if member.file_size > LIMIT:
                    raise SaveError("packed save is implausibly large")
                data = z.read(member)
        else:
            data = Path(path).read_bytes()
    except zipfile.BadZipFile as e:
        raise SaveError(f"not a readable save: {e}") from e
    if data[:6] == b"CK2bin":
        raise SaveError("ironman (binary) save: not supported")
    if data[:6] != b"CK2txt":
        raise SaveError("not a Crusader Kings II save")
    return P.Text(data, 6)


def fix(s):
    """Text already damaged on disk (a replacement mark saved and read back as cp1252) is shown as one unknown letter."""
    return s.replace(DAMAGED, "?")


class Save:
    """The parsed document plus the name table: every lookup that needs both."""

    def __init__(self, doc, tables):
        self.doc, self.tables = doc, tables
        self.all = {}
        for k, v in doc.items(doc.root):
            self.all.setdefault(k, []).append(v)

    def items(self, block):
        return self.doc.items(block) if isinstance(block, P.Block) else []

    def dct(self, block):
        out = {}
        for k, v in self.items(block):
            if k is not None:
                out.setdefault(k, v)
        return out

    def many(self, block, key):
        return [v for k, v in self.items(block) if k == key]

    def values(self, block):
        return [v for k, v in self.items(block) if k is None]

    def top(self, key):
        return self.all.get(key, [None])[0]

    def ref(self, v):
        """A title written as "k_x" or as {title="k_x" ...}."""
        if isinstance(v, P.Block):
            v = self.dct(v).get("title")
        return v if isinstance(v, str) else None

    def pretty(self, key):
        if not isinstance(key, str) or not key:
            return ""
        loc = self.tables["loc"]
        for k in (key, key + "_name"):
            if k in loc:
                return loc[k]
        words = re.sub(r"^(cb|nick|job|faction|plot|focus|obj|trait|title|achievement)_", "", key).replace("_", " ")
        return words[:1].upper() + words[1:]


def num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def ymd(s):
    try:
        y, m, d = (int(x) for x in str(s).split("."))
        return y, m, d
    except ValueError:
        return 0, 0, 0


def age(born, at):
    b, a = ymd(born), ymd(at)
    return a[0] - b[0] - (a[1:] < b[1:]) if b[0] and a[0] else None


class World:
    def __init__(self, s):
        self.s = s
        self.pid = s.dct(s.top("player")).get("id")
        self.date = s.top("date")
        self.raw = {k: v for k, v in s.items(s.top("character")) if k is not None}
        # ponytail: every character is parsed up front (tens of thousands, a few seconds); index on demand if it gets slow
        self.chars = {k: s.dct(v) for k, v in self.raw.items()}
        if self.pid not in self.chars:
            raise SaveError("the player's character is not in the save")
        self.dynasties = dict(s.items(s.top("dynasties")))
        self.titles = {k: s.dct(v) for k, v in s.items(s.top("title")) if isinstance(v, P.Block)}
        self.dyn_base = {d.get("title"): d.get("base_title") for d in (s.dct(v) for v in s.all.get("dyn_title", []))}
        self.holder = {k: t["holder"] for k, t in self.titles.items() if t.get("holder") not in (None, "0")}
        self.liege = {k: s.ref(t.get("liege")) for k, t in self.titles.items()}
        self.held = {}
        for k, h in self.holder.items():
            self.held.setdefault(h, []).append(k)
        for keys in self.held.values():
            keys.sort(key=self.rank)

    def rank(self, key):
        return "ekdcb".find(key[:1]) if key[1:2] == "_" and key[:1] in RANKS else 5, key

    def title(self, key):
        if not key:
            return ""
        s, t = self.s, self.titles.get(key, {})
        name = t.get("name") or s.tables["loc"].get(key)
        if not name:
            stem = self.dyn_base.get(key) or key
            name = "unnamed new title" if "_dyn_" in stem else s.pretty(stem[2:])
        name = " ".join(word[:1].upper() + word[1:] for word in name.split(" "))
        rank = RANKS.get(key[:1]) if key[1:2] == "_" else None
        return fix(f"{rank} of {name}" if rank and rank not in name else name)

    def dynasty(self, i):
        d = self.s.dct(self.dynasties.get(i))
        return fix(d.get("name") or self.s.tables["dynasties"].get(i) or (f"dynasty {i}" if i else ""))

    def name(self, i, full=True):
        c = self.chars.get(i)
        if c is None:
            return f"character {i}" if i else ""
        nick = c.get("nick")
        if isinstance(nick, P.Block):
            nick = self.s.dct(nick).get("nickname")
        out = c.get("bn", "?")
        if nick:
            out += f' "{self.s.pretty(nick)}"'
        if full and c.get("dnt"):
            house = self.dynasty(c["dnt"])
            out += f" {house}" if house.startswith(("of ", "de ", "von ")) else f" of {house}"
        return fix(out)

    def trait(self, number):
        keys, i = self.s.tables["traits"], int(num(number)) - 1
        return self.s.pretty(keys[i]) if 0 <= i < len(keys) else f"trait {number}"

    def traits(self, c):
        return [self.trait(v) for v in self.s.values(c.get("traits"))]

    def faith(self, c):
        """(culture, religion); the save leaves them out when they match the dynasty's."""
        d = self.s.dct(self.dynasties.get(c.get("dnt")))
        return self.s.pretty(c.get("cul") or d.get("culture")), self.s.pretty(c.get("rel") or d.get("religion"))

    def primary(self, i):
        chosen = self.s.ref(self.s.dct(self.chars.get(i, {}).get("dmn")).get("primary"))
        held = self.held.get(i, [])
        return chosen if chosen in held else (held[0] if held else None)

    def person(self, i, relation):
        c = self.chars.get(i, {})
        dead = c.get("d_d")
        return (relation, self.name(i), c.get("b_d", ""), dead or "", age(c.get("b_d"), dead or self.date),
                ", ".join(self.traits(c)), self.title(self.primary(i)))

    def chain(self, key):
        """A title and every title above it."""
        seen = []
        while key and key not in seen:
            seen.append(key)
            key = self.liege.get(key)
        return seen


def family(w):
    """[(relation, character id)] around the player."""
    me, chars, pid = w.chars[w.pid], w.chars, w.pid
    kids = {}
    for i, c in chars.items():
        for key in ("fat", "mot", "rfat"):
            if c.get(key):
                kids.setdefault(c[key], []).append(i)

    def parents(i):
        return [p for p in (chars.get(i, {}).get("fat"), chars.get(i, {}).get("mot")) if p in chars]

    def by_birth(ids):
        return sorted(dict.fromkeys(ids), key=lambda i: ymd(chars[i].get("b_d")))

    out = [(label, me[key]) for key, label in (("fat", "Father"), ("mot", "Mother"), ("rfat", "Real father")) if me.get(key) in chars]
    out += [("Grandparent", g) for p in parents(pid) for g in parents(p)]
    out += [("Great-grandparent", g) for p in parents(pid) for q in parents(p) for g in parents(q)]
    out += [("Sibling" if set(parents(i)) == set(parents(pid)) else "Half-sibling", i)
            for i in by_birth([k for p in parents(pid) for k in kids.get(p, [])]) if i != pid]
    for key, label in (("spouse", "Spouse"), ("consort", "Consort"), ("lover", "Lover")):
        out += [(label, i) for i in w.s.many(w.raw[pid], key) if i in chars]
    children = by_birth(kids.get(pid, []))
    out += [("Child", i) for i in children]
    out += [("Grandchild", i) for i in by_birth([g for c in children for g in kids.get(c, [])])]
    return out


def family_chart(w, relatives):
    ids = {w.pid: "me"}
    for relation, i in relatives:
        if relation in ("Father", "Mother", "Spouse", "Child", "Grandchild") and i not in ids and len(ids) <= 40:
            ids[i] = f"n{len(ids)}"
    lines = [f'  {node}["' + w.name(i, i == w.pid).replace('"', "'") + '"]' for i, node in ids.items()]
    for i, node in ids.items():
        lines += [f"  {ids[p]} --> {node}" for p in (w.chars[i].get("fat"), w.chars[i].get("mot")) if p in ids]
    lines += [f"  me --- {ids[i]}" for r, i in relatives if r == "Spouse" and i in ids]
    return ["```mermaid", "flowchart TD", *lines, "```", ""]


def provinces(w):
    """Every province with its county, buildings and levies."""
    s, out = w.s, []
    for number, block in s.items(s.top("provinces")):
        p = s.dct(block)
        holdings, county, buildings, levy, full = Counter(), None, Counter(), 0.0, 0.0
        for key, v in s.items(block):
            if not (key or "").startswith("b_") or not isinstance(v, P.Block):
                continue
            h = s.dct(v)
            holdings[h.get("type", "?")] += 1
            county = county or next((c for c in (s.ref(w.titles.get(key, {}).get("de_jure_liege")), w.liege.get(key))
                                     if c and c.startswith("c_")), None)
            buildings.update(k for k, x in s.items(v) if x == "yes")
            for _, amounts in s.items(h.get("levy")):
                parts = s.values(amounts) if isinstance(amounts, P.Block) else [amounts]
                levy += num(parts[0] if parts else 0)
                full += num(parts[-1] if parts else 0)
        if county:
            out.append({"id": number, "name": fix(p.get("name", "")), "county": county, "culture": s.pretty(p.get("culture")),
                        "religion": s.pretty(p.get("religion")), "holdings": dict(holdings), "buildings": dict(buildings),
                        "levy": round(levy), "full": round(full), "slots": int(num(p.get("max_settlements")))})
    return out


def wars(w):
    s, out = w.s, []
    for block in s.all.get("active_war", []):
        d = s.dct(block)
        sides = {side: s.many(block, side) for side in ("attacker", "defender")}
        cb = s.dct(d.get("casus_belli"))
        since = d.get("attacker_dates", "")
        if isinstance(since, P.Block):
            since = next(iter(s.values(since)), "")
        out.append({"name": fix(d.get("name", "")), "mine": next((k for k, v in sides.items() if w.pid in v), None),
                    "attackers": [w.name(i) for i in sides["attacker"]], "defenders": [w.name(i) for i in sides["defender"]],
                    "cause": s.pretty(cb.get("casus_belli")), "target": w.title(s.ref(cb.get("landed_title"))), "since": since,
                    "battles": sum("battle" in s.dct(v) for _, v in s.items(d.get("history"))),
                    "score": (num(d.get("attacker_score")), num(d.get("defender_score")))})
    return out


def chronicle(w):
    s, out = w.s, []
    data = s.dct(w.chars[w.pid].get("character_player_data"))
    for _, one in s.items(data.get("chronicle_collection")):
        for chapter in s.many(one, "chronicle_chapter"):
            year = s.dct(chapter).get("year", "")
            out += [(year, fix(re.sub(r"§.", "", s.dct(e).get("text", "")))) for e in s.many(chapter, "chronicle_entry")]
    return [(y, t) for y, t in out if t]


def scoped(w, key):
    """(type, who started it, scope) for active plots, factions, ambitions and focuses."""
    for block in w.s.all.get(key, []):
        d = w.s.dct(block)
        scope = w.s.dct(d.get("scope"))
        yield d.get("type"), w.s.dct(scope.get("from")).get("char"), scope


def extract(w):
    s, pid = w.s, w.pid
    me, raw = w.chars[pid], w.raw[pid]
    prim = w.primary(pid)
    mine = w.held.get(pid, [])
    ours = set(mine)
    me_name = w.name(pid)
    lands = provinces(w)
    realm = [p for p in lands if any(w.holder.get(t) == pid for t in w.chain(p["county"]))]
    for p in lands:
        p["holder"] = w.name(w.holder.get(p["county"]))
        p["own"] = w.holder.get(p["county"]) == pid
    culture, religion = w.faith(me)
    dmn = s.dct(me.get("dmn"))
    lgr = s.dct(me.get("lgr"))

    liege_title = w.liege.get(prim)
    liege = w.holder.get(liege_title) if liege_title else None
    vassals = {}
    for key, h in w.holder.items():
        if h != pid and w.holder.get(w.liege.get(key)) == pid:
            vassals.setdefault(h, []).append(key)
    chains = [set(w.chain(p["county"])) for p in realm]
    vassal_rows = []
    for h, keys in vassals.items():
        under = sum(not chain.isdisjoint(keys) for chain in chains)
        c = w.chars.get(h, {})
        vassal_rows.append((w.name(h), ", ".join(w.title(k) for k in sorted(keys, key=w.rank)[:4]), under,
                            age(c.get("b_d"), w.date), w.faith(c)[1]))

    troops = []
    for kind, v in s.items(dmn.get("liege_troops")):
        parts = (s.values(v) if isinstance(v, P.Block) else [v]) or [0]
        troops.append((s.pretty(kind.removesuffix("_f")), round(num(parts[0])), round(num(parts[-1]))))

    claims = []
    for v in s.many(raw, "claim"):
        d = s.dct(v)
        key = s.ref(d.get("title"))
        claims.append((w.title(key), "yes" if d.get("pressed") == "yes" else "no", "yes" if d.get("weak") == "yes" else "no",
                       w.name(w.holder.get(key))))
    claimants = []
    for i, c in w.chars.items():
        if i == pid or c.get("d_d") or "claim" not in c:
            continue
        for d in map(s.dct, s.many(w.raw[i], "claim")):
            key = s.ref(d.get("title"))
            if key in ours:
                claimants.append((w.title(key), w.name(i), "yes" if d.get("pressed") == "yes" else "no"))

    dynasty = me.get("dnt")
    kin = [i for i, c in w.chars.items() if dynasty and c.get("dnt") == dynasty]
    living = sorted((i for i in kin if not w.chars[i].get("d_d")), key=lambda i: ymd(w.chars[i].get("b_d")))
    court = [i for i, c in w.chars.items() if i != pid and not c.get("d_d") and c.get("host") == pid]
    council = [(JOBS.get(c["job"], s.pretty(c["job"])), w.name(i)) for i, c in w.chars.items()
               if i != pid and c.get("job") and c.get("emp") == pid and not c.get("d_d")]

    history = []
    for _, v in s.items(s.top("character_history")):
        d = s.dct(v)
        history.append((d.get("date", ""), w.name(d.get("identity")), round(num(d.get("score")))))
    succession = []
    for stamp, v in s.items(w.titles.get(prim, {}).get("history")):
        h = s.dct(v).get("holder")
        how = ""
        if isinstance(h, P.Block):  # {character=id type=...}, {who=id type=...} or {id type}
            parts, named = s.values(h), s.dct(h)
            how = named.get("type") or (parts[1] if len(parts) > 1 else "")
            h = named.get("character") or named.get("who") or (parts[0] if parts else None)
        if h not in (None, "0"):
            succession.append((stamp, w.name(h), s.pretty(how)))

    relations = []
    for other, v in s.items(s.dct(s.top("relation")).get(f"rel_{pid}")):
        what = [s.pretty(k.removeprefix("opinion_")) for k, x in s.items(v) if isinstance(x, P.Block)]
        if what:
            relations.append((w.name(other), ", ".join(what)))

    societies = []
    every = s.dct(s.top("society"))
    for i in s.values(me.get("society")):
        block = every.get(i)
        member = next((m for m in map(s.dct, s.many(block, "member")) if m.get("character") == pid), {})
        societies.append((s.pretty(s.dct(block).get("type")), member.get("society_rank", ""), round(num(member.get("society_currency")))))
    artifacts = []
    for _, v in s.items(s.top("artifacts")):
        d = s.dct(v)
        if d.get("owner") == pid:
            artifacts.append((s.pretty(d.get("type")), d.get("obtained", ""), "yes" if d.get("equipped") == "yes" else "no"))

    tops = Counter()
    for p in lands:
        h = w.holder.get(w.chain(p["county"])[-1])
        if h:
            tops[h] += 1
    ordered = tops.most_common()

    all_wars = wars(w)
    plots = [(s.pretty(kind), "yours" if who == pid else "against you",
              w.name(scope.get("char") if who == pid and scope.get("char") != pid else who if who != pid else None),
              w.title(s.ref(scope.get("title"))))
             for kind, who, scope in scoped(w, "active_plot") if pid in (who, scope.get("char"))]
    factions = [(s.pretty(kind), w.title(s.ref(scope.get("title"))), w.name(who))
                for kind, who, scope in scoped(w, "active_faction") if s.ref(scope.get("title")) in ours]
    goals = [(label, s.pretty(kind)) for key, label in (("active_ambition", "Ambition"), ("active_focus", "Focus"))
             for kind, who, _ in scoped(w, key) if who == pid]
    nomad = s.dct(s.dct(s.top("nomad")).get(prim))
    relatives = family(w)

    return {
        "version": s.top("version"), "date": w.date, "dynasty": w.dynasty(dynasty), "ruler": me_name,
        "age": age(me.get("b_d"), w.date), "born": me.get("b_d", ""), "culture": culture, "religion": religion,
        "government": s.pretty((me.get("gov") or "").removesuffix("_government")), "female": me.get("fem") == "yes",
        "attributes": [(k, int(num(v))) for k, v in zip(SKILLS, s.values(me.get("att")))], "traits": w.traits(me),
        "health": num(me.get("health")), "fertility": num(me.get("fer")), "goals": goals,
        "gold": round(num(me.get("wealth")), 1), "prestige": round(num(me.get("prs"))), "piety": round(num(me.get("piety"))),
        "income": round(num(me.get("emi")), 2), "yearly": round(num(me.get("eyi")), 2),
        "month_in": round(sum(map(num, s.values(lgr.get("lastmonthincometable")))), 2),
        "month_out": round(sum(map(num, s.values(lgr.get("lastmonthexpensetable")))), 2),
        "tech": [(f"{label} technology points", round(num(dmn[f"{label.lower()}_techpoints"])))
                 for label in ("Military", "Economy", "Culture") if f"{label.lower()}_techpoints" in dmn],
        "nomad": [(f"Nomad {k}", round(num(nomad[k]))) for k in ("population", "manpower") if k in nomad],
        "primary": w.title(prim), "liege": (w.name(liege), w.title(liege_title)) if liege and liege != pid else None,
        "titles": [(w.title(k), w.title(w.liege.get(k))) for k in mine],
        "claims": claims, "claimants": claimants, "realm": realm,
        "vassals": sorted(vassal_rows, key=lambda r: -r[2]), "troops": troops,
        "vassal_levy": round(num(dmn.get("my_liegelevy_contribution"))), "peace": int(num(dmn.get("peace_months"))),
        "council": council, "courtiers": len(court), "prisoners": [w.name(i) for i in court if "imprisoned" in w.chars[i]],
        "family": [w.person(i, r) for r, i in relatives], "chart": family_chart(w, relatives),
        "children": len({i for r, i in relatives if r == "Child" and not w.chars[i].get("d_d")}),
        "kin": [w.person(i, "") for i in living], "kin_total": len(kin),
        "rulers": sorted(history, key=lambda r: ymd(r[0])), "succession": sorted(succession, key=lambda r: ymd(r[0])),
        "chronicle": chronicle(w), "relations": relations, "plots": plots, "factions": factions,
        "wars": [x for x in all_wars if x["mine"]], "world_wars": all_wars, "societies": societies, "artifacts": artifacts,
        "marks": sorted((s.pretty(k), v) for k, v in s.items(me.get("flags")) if (k or "").startswith("achievement_")),
        "powers": [(w.title(w.primary(h)), w.name(h), n) for h, n in ordered[:20]],
        "standing": ([h for h, _ in ordered].index(pid) + 1, len(ordered)) if pid in tops else None,
        "counts": [("Characters", len(w.chars)), ("Living characters", sum(not c.get("d_d") for c in w.chars.values())),
                   ("Dynasties", len(w.dynasties)), ("Titles", len(w.titles)), ("Titles with a holder", len(w.holder)),
                   ("Provinces", len(lands)), ("Wars being fought", len(all_wars))],
        "rules": [(s.pretty(k), v) for k, v in s.items(s.top("game_rules")) if k],
        "named": bool(s.tables["traits"]),
    }


def read(path):
    doc = load(path)
    try:
        m = extract(World(Save(doc, names())))
    except (KeyError, IndexError, TypeError, AttributeError, ValueError) as e:
        raise SaveError(f"could not parse: {type(e).__name__}: {e}") from e
    m["file"] = os.path.basename(path)
    return m


def details(summary, lines):
    return ["<details>", f"<summary>{summary}</summary>", "", *lines, "</details>", ""]


def province_table(rows):
    return table(["Province", "Holder", "Culture", "Religion", "Holdings", "Buildings", "Levy now", "Levy when full"],
                 [(p["name"], p["holder"], p["culture"], p["religion"],
                   ", ".join(f"{n} {k}" for k, n in sorted(p["holdings"].items())) + f" in {p['slots']} slots",
                   sum(p["buildings"].values()), p["levy"], p["full"]) for p in rows])


def war_table(rows, mine):
    return table(["War", *(["Your side"] if mine else []), "Cause", "Target", "Since", "Attackers", "Defenders", "Battles",
                  "Score"],
                 [(x["name"], *([x["mine"]] if mine else []), x["cause"], x["target"], x["since"], ", ".join(x["attackers"]),
                   ", ".join(x["defenders"]), x["battles"], f"{x['score'][0]:.0f} / {x['score'][1]:.0f}") for x in rows])


PEOPLE = ["Relation", "Name", "Born", "Died", "Age", "Traits", "Main title"]


def md(m):
    demesne = [p for p in m["realm"] if p["own"]]
    L = [f"# {NAME}: {m['ruler']}, {m['date']}", "", f"_Source: `{m['file']}`_", "", "## At a glance", ""]
    L += bullets([("Ruler", f"{m['ruler']}, {'woman' if m['female'] else 'man'}, aged {m['age']}"), ("House", m["dynasty"]),
                  ("Main title", m["primary"] or "none"),
                  ("Liege", f"{m['liege'][0]} ({m['liege'][1]})" if m["liege"] else "independent"),
                  ("Government", m["government"]), ("Culture and religion", f"{m['culture']}, {m['religion']}"),
                  ("Gold", m["gold"]), ("Prestige", m["prestige"]), ("Piety", m["piety"]), ("Monthly income", m["income"]),
                  ("Titles held", len(m["titles"])), ("Realm", f"{len(m['realm'])} provinces, {len(demesne)} held directly"),
                  ("Rank among independent rulers by provinces",
                   f"{m['standing'][0]} of {m['standing'][1]}" if m["standing"] and not m["liege"] else None),
                  ("Direct vassals", len(m["vassals"])), ("Wars you fight in", ", ".join(w["name"] for w in m["wars"]) or "none"),
                  ("Living children", m["children"]), ("House members alive", f"{len(m['kin'])} of {m['kin_total']} on record"),
                  ("Game version", m["version"])])
    if not m["named"]:
        L += ["Trait numbers and the names of historical dynasties are not in the save: run `tools/ck2_names.py` on a game "
              "install to name them.", ""]
    L += ["## The ruler", ""] + bullets([("Born", m["born"]), ("Health", m["health"]), ("Fertility", m["fertility"])] + m["goals"])
    L += table(["Attribute (before trait bonuses)", "Value"], m["attributes"])
    L += [f"### Traits ({len(m['traits'])})", "", ", ".join(m["traits"]) or "none", ""]
    if m["societies"]:
        L += ["### Societies", ""] + table(["Society", "Rank", "Currency"], m["societies"])
    L += [f"## Titles ({len(m['titles'])})", ""] + table(["Title", "Under"], m["titles"])
    L += [f"## Claims you hold ({len(m['claims'])})", ""] + table(["Title", "Pressed", "Weak", "Holder now"], m["claims"])
    L += [f"## Claims on your titles ({len(m['claimants'])})", ""] + table(["Title", "Claimant", "Pressed"], m["claimants"])
    L += ["## Economy", ""] + bullets([("Gold", m["gold"]), ("Monthly income", m["income"]), ("Yearly income", m["yearly"]),
                                       ("Income last month", m["month_in"]), ("Spending last month", m["month_out"])]
                                      + m["tech"] + m["nomad"])
    L += ["## Army", ""] + bullets([("Levy from vassals", m["vassal_levy"]), ("Months at peace", m["peace"])])
    L += table(["Troops", "Standing now", "Full"], m["troops"])
    L += [f"## Your own provinces ({len(demesne)})", ""] + province_table(demesne)
    built = Counter()
    for p in demesne:
        built.update(p["buildings"])
    L += details(f"Buildings in your own provinces ({sum(built.values())}), by the game's internal names",
                 table(["Building", "Holdings"], sorted(built.items())))
    L += [f"## The realm ({len(m['realm'])} provinces)", ""]
    for title, key in (("Religion", "religion"), ("Culture", "culture")):
        L += table([title, "Provinces"], Counter(p[key] for p in m["realm"]).most_common())
    L += details("Every province of the realm", province_table(m["realm"]))
    L += [f"## Vassals ({len(m['vassals'])})", ""] + table(["Vassal", "Titles", "Provinces", "Age", "Religion"], m["vassals"])
    L += ["## Council and court", ""] + table(["Office", "Holder"], m["council"])
    L += bullets([("Courtiers and guests", m["courtiers"]), ("Imprisoned at your court", ", ".join(m["prisoners"]) or "nobody")])
    L += ["## Family tree", ""] + m["chart"] + table(PEOPLE, m["family"])
    L += [f"## House {m['dynasty']}: the living ({len(m['kin'])})", ""]
    L += details("Every living member", table(PEOPLE[1:], [r[1:] for r in m["kin"]]))
    if m["relations"]:
        L += ["## Ties to other characters", ""] + table(["Character", "Ties"], m["relations"])
    L += [f"## Your wars ({len(m['wars'])})", ""] + war_table(m["wars"], True)
    L += ["## Plots and factions", ""] + table(["Plot", "Whose", "Other party", "Title"], m["plots"])
    L += table(["Faction over your titles", "Title", "Leader"], m["factions"])
    L += ["## Artifacts", ""] + table(["Artifact", "Obtained", "Equipped"], m["artifacts"])
    L += ["## History", "", "### Rulers you have played", ""] + table(["Date", "Ruler", "Score"], m["rulers"])
    L += [f"### Holders of the {m['primary'] or 'main title'}", ""] + table(["From", "Holder", "How"], m["succession"])
    if m["chronicle"]:
        L += [f"### Chronicle ({len(m['chronicle'])} entries)", ""] + table(["Year", "Entry"], m["chronicle"])
    if m["marks"]:
        L += ["### Achievement marks on the ruler", ""] + table(["Mark", "Date"], m["marks"])
    L += ["## The world", "", "Independent rulers with the most provinces.", ""]
    L += table(["Realm", "Ruler", "Provinces"], m["powers"])
    L += details(f"All {len(m['world_wars'])} wars being fought", war_table(m["world_wars"], False))
    L += table(["What", "Count"], m["counts"])
    if m["rules"]:
        L += details("Game rules", table(["Rule", "Setting"], m["rules"]))
    L += ["## Not decoded", "",
          "Ironman saves. Heirs and succession order (the game works them out, the save does not store them). Attribute bonuses "
          "from traits and buildings. The meaning of each income and expense column, so only totals are shown. Past wars. "
          "Technology by province. Character appearance.", ""]
    return L


def row(m):
    return f"House {m['dynasty']}", {
        "In-game date": m["date"], "Ruler": m["ruler"], "Gold": m["gold"], "Prestige": m["prestige"], "Piety": m["piety"],
        "Monthly income": m["income"], "Titles": len(m["titles"]), "Realm provinces": len(m["realm"]),
        "Own provinces": sum(p["own"] for p in m["realm"]), "Vassals": len(m["vassals"]), "House alive": len(m["kin"]),
        "Wars": len(m["wars"])}


def seen(m):
    return {"Ruler": [m["ruler"]], "Title": [t for t, _ in m["titles"]], "Trait": m["traits"],
            "War": [w["name"] for w in m["wars"]], "Artifact": [a[0] for a in m["artifacts"]]}
