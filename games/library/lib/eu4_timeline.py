"""EU4 campaign history out of one save: yearly figures, territory changes, wars, battles, rulers, ideas and money,
and the Markdown for them. readers/eu4.py calls extract() and the md_* parts."""
import re

from lib import paradox as P
from lib.common import bullets, chart, table

STAMP = re.compile(r"^-?\d+\.\d+\.\d+$")
RESULTS = {1: ("White peace", "White peace"), 2: ("Won", "Lost"), 3: ("Lost", "Won")}  # outcome -> (attacker, defender)
INCOME = ("Taxation", "Production", "Trade", "Gold", "Tariffs", "Vassals", "Harbor fees", "Subsidies", "War reparations", "Interest",
          "Gifts", "Events", "Spoils of war", "Treasure fleet", "Siphoning income", "Condottieri", "Knowledge sharing",
          "Blockading foreign ports", "Looting foreign cities")
EXPENSE = {0: "Advisor maintenance", 1: "Interest", 2: "State maintenance", 4: "Subsidies", 5: "War reparations", 6: "Army maintenance",
           7: "Fleet maintenance", 8: "Fort maintenance", 9: "Colonists", 10: "Missionaries", 11: "Raising armies", 12: "Building fleets",
           13: "Building fortresses", 14: "Buildings", 16: "Repaid loans", 17: "Gifts", 18: "Hiring advisors", 19: "Events", 20: "Peace",
           21: "Vassal fee", 22: "Tariffs", 23: "Support loyalists", 26: "Condottieri", 27: "Root out corruption",
           28: "Embrace institution", 30: "Knowledge sharing", 31: "Trade company investments", 33: "Ports blockaded",
           34: "Cities looted", 35: "Monuments", 36: "Centre of trade upgrades", 37: "Colony changes"}


def day(stamp):
    return tuple(int(p) for p in stamp.split("."))


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0


def _pairs(doc, block):
    return doc.items(block) if isinstance(block, P.Block) else []


def _first(doc, block):
    out = {}
    for k, v in _pairs(doc, block):
        if k is not None:
            out.setdefault(str(k), v)
    return out


def _stamp(doc, k):
    """A key that is a date, as "Y.M.D", else None."""
    s = P.date(k) if isinstance(k, int) and not isinstance(k, P.Tok) and k > 43_000_000 else str(k)
    return s if STAMP.match(s) else None


def _dated(doc, block):
    """(date, key, value) of every entry in the dated blocks of a history block, oldest first."""
    out = []
    for k, v in _pairs(doc, block):
        stamp = _stamp(doc, k)
        if stamp:
            out += [(stamp, str(what), x) for what, x in _pairs(doc, v) if what is not None]
    return sorted(out, key=lambda e: day(e[0]))


def _series(doc, block):
    """tag -> {year: value} from a statistics block."""
    out = {}
    for _, v in _pairs(doc, block):
        d = _first(doc, v)
        data = {int(y): _num(x) for y, x in ((str(a), b) for a, b in _pairs(doc, d.get("data"))) if y.isdigit()}
        if data and str(d.get("name")) != "---":
            out[str(d.get("name"))] = data
    return out


def _side(doc, block):
    d = _first(doc, block)
    return {"country": str(d.get("country", "")), "losses": int(_num(d.get("losses"))), "land": "infantry" in d or "cavalry" in d}


def _men(doc, participant):
    """(men lost, of which attrition) from the 7 unit types x 3 table; the first three types are land units."""
    n = [_num(v) for k, v in _pairs(doc, _first(doc, _first(doc, participant).get("losses")).get("members")) if k is None]
    n += [0] * (9 - len(n))
    return int(sum(n[i] for i in (0, 1, 3, 4, 6, 7))), int(n[1] + n[4] + n[7])


def _wars(doc, root, tag_at, ours_tags, now):
    wars, battles = [], []
    for k, v in root:
        if str(k) not in ("active_war", "previous_war"):
            continue
        d, active = _first(doc, v), str(k) == "active_war"
        history = _dated(doc, d.get("history"))
        sides = {"attacker": [], "defender": []}
        join = None
        for stamp, what, x in history:
            if what in ("add_attacker", "add_defender"):
                side = what[4:]
                sides[side].append(str(x))
                if join is None and (str(x) == tag_at(day(stamp)) or str(x) in ours_tags and day(stamp) <= (1444, 11, 12)):
                    join = (stamp, side)
        if join is None:
            continue
        side = join[1]
        start, end = history[0][0], now if active else history[-1][0]
        mine = {str(x) for _, what, x in history if what == "add_" + side and str(x) in ours_tags}
        mine |= {tag_at(day(join[0])), tag_at(day(end))}
        enemies = list(dict.fromkeys(sides["defender" if side == "attacker" else "attacker"]))
        name = str(d.get("name", ""))
        lost = attrition = enemy_lost = 0
        for key, p in _pairs(doc, v):
            if str(key) == "participants":
                tag = str(_first(doc, p).get("tag"))
                men, worn = _men(doc, p)
                if tag in mine:
                    lost, attrition = lost + men, attrition + worn
                elif tag in enemies:
                    enemy_lost += men
        won_n = lost_n = 0
        for stamp, what, x in history:
            if what != "battle":
                continue
            b = _first(doc, x)
            att, dfn = _side(doc, b.get("attacker")), _side(doc, b.get("defender"))
            us = tag_at(day(stamp))
            if us not in (att["country"], dfn["country"]):
                continue
            result = b.get("result", b.get("field_28fb"))
            attacker_won = result is True or str(result) in ("yes", "field_284b")
            won = attacker_won == (att["country"] == us)
            won_n, lost_n = won_n + won, lost_n + (not won)
            ours, theirs = (att, dfn) if att["country"] == us else (dfn, att)
            battles.append({"date": stamp, "name": str(b.get("name", "")), "war": name, "ours": ours["losses"],
                            "theirs": theirs["losses"], "won": won, "naval": not (att["land"] or dfn["land"])})
        outcome = int(_num(d.get("outcome")))
        result = "Ongoing" if active else RESULTS.get(outcome, ("", ""))[side != "attacker"]
        wars.append({"name": name, "active": active, "side": side, "from": start, "to": "" if active else end, "joined": join[0],
                     "result": result, "won": won_n, "lost": lost_n, "menLost": lost, "attrition": attrition,
                     "enemyLost": enemy_lost, "enemies": enemies})
    wars.sort(key=lambda w: day(w["from"]))
    return wars, sorted(battles, key=lambda b: day(b["date"]))


def extract(doc, root, top, country, player, now):
    history = _dated(doc, _first(doc, country).get("history"))
    switches = [(day(s), str(x)) for s, what, x in history if what in ("changed_tag_from", "field_2d1f")]

    def tag_at(when):
        return next((old for d, old in switches if when < d), player)

    start = day(_stamp(doc, top.get("start_date")) or "1444.11.11")
    # a switch on day one is a custom nation being set up: its placeholder tag (D00) is us for the whole game
    alias = {old for d, old in switches if d <= start}
    ours_tags = {old for _, old in switches} | {player}
    setup = (start[0], start[1], start[2] + 1)  # the game writes a custom nation's provinces the day after the start

    # territory
    changes, held, untracked = [], 0, {"gained": 0, "lost": 0}
    for _, v in _pairs(doc, top.get("provinces")):
        p = _first(doc, v)
        hist, name = p.get("history"), str(p.get("name", ""))
        owner = str(_first(doc, hist).get("owner", ""))
        ours = owner == tag_at(start)
        for stamp, what, x in _dated(doc, hist):
            if what != "owner":
                continue
            new = str(x)
            mine = new == tag_at(day(stamp)) or new in alias
            if mine != ours and day(stamp) > setup:
                changes.append((stamp, "Gained" if mine else "Lost", owner if mine else new, name))
            owner, ours = new, mine
        held += ours
        now_ours = str(p.get("owner", "")) == player
        if now_ours != ours:
            untracked["gained" if now_ours else "lost"] += 1
    changes.sort(key=lambda c: day(c[0]))

    # yearly figures
    stats = {key: _series(doc, top.get(block)) for key, block in
             (("provinces", "nation_size_statistics"), ("income", "income_statistics"), ("score", "score_statistics"),
              ("inflation", "inflation_statistics"))}
    years = sorted({y for series in stats.values() for tag in ours_tags for y in series.get(tag, {})
                    if tag in (tag_at((y, 1, 1)), tag_at((y, 12, 31)))})
    yearly = []
    for y in years:
        row = {"year": y}
        for key, series in stats.items():
            tag = next((t for t in (tag_at((y, 1, 1)), tag_at((y, 12, 31))) if y in series.get(t, {})), None)
            row[key] = series[tag][y] if tag else None
            if key != "inflation":  # score statistics are points, not places: the place is worked out like the others
                row[key + "Rank"] = 1 + sum(s.get(y, 0) > row[key] for t, s in series.items() if t != tag) if tag else None
        yearly.append(row)

    # rulers and ideas
    rulers, ideas, known = [], [], _first(doc, top.get("idea_dates"))
    for stamp, what, x in history:
        # monarch_heir: the heir took the throne; monarch_consort: the consort rules (ids as seen in binary saves)
        if what in ("monarch", "monarch_heir", "monarch_consort", "field_3793", "field_3792"):
            d = _first(doc, x)
            ruler = [stamp, str(d.get("name", "")), *[int(_num(d.get(a))) for a in ("ADM", "DIP", "MIL")]]
            if day(stamp) <= start:
                rulers = [ruler]  # only the ruler on the throne when the game began
            else:
                rulers.append(ruler)
        elif what in known and day(stamp) >= start:
            ideas.append((stamp, what))

    wars, battles = _wars(doc, root, tag_at, ours_tags, now)
    return {"start": "%d.%d.%d" % start, "now": now, "held": held, "changes": changes, "yearly": yearly, "wars": wars,
            "battles": battles, "rulers": rulers, "ideas": ideas, "untracked": untracked}


def _share(part, whole):
    return round(100 * part / whole, 1) if whole else 0


def _advice(t, ledger):
    out = []
    wars, battles = t["wars"], t["battles"]
    lost = sum(w["menLost"] for w in wars)
    if lost:
        share = _share(sum(w["attrition"] for w in wars), lost)
        out.append(("Land losses to attrition", f"{share}%" + (": keep armies under the province supply limit" if share > 40 else "")))
    if battles:
        out.append(("Battles won", f"{sum(b['won'] for b in battles)} of {len(battles)}"))
    first, last = day(t["start"])[0], day(t["now"])[0]
    if wars:
        at_war = {y for w in wars for y in range(day(w["joined"])[0], day(w["to"] or t["now"])[0] + 1)}
        results = [w["result"] for w in wars]
        out.append(("Wars won / lost / white peace", f"{results.count('Won')} / {results.count('Lost')} / {results.count('White peace')}"))
        out.append(("Years at war", f"{len(at_war)} of {last - first + 1} ({_share(len(at_war), last - first + 1)}%)"))
    if lost:
        worst = max(wars, key=lambda w: w["menLost"])
        out.append(("Costliest war", f"{worst['name']}: {worst['menLost']:,} men lost, {worst['won']} battles won and {worst['lost']} lost"))
    gains = [first] + sorted(day(c[0])[0] for c in t["changes"] if c[1] == "Gained") + [last]
    gap, since = max((b - a, a) for a, b in zip(gains, gains[1:]))
    if gap >= 15:
        out.append(("Longest stretch without gaining a province", f"{gap} years, {since} to {since + gap}"))
    spent = [_num(v) for v in ledger.get("totalexpensetable", [])]
    if len(spent) > 1 and sum(spent):
        share = _share(spent[1], sum(spent))
        out.append(("Interest in lifetime spending", f"{share}%" + (": avoid carrying loans" if share > 5 else "")))
    for key, label in (("provincesRank", "Province rank"), ("incomeRank", "Income rank")):
        ranked = [(r[key], r["year"]) for r in t["yearly"] if r[key]]
        if ranked:
            best, year = min(ranked)
            out.append((label, f"best {best} in {year}, latest {ranked[-1][0]} in {ranked[-1][1]}"))
    if t["rulers"]:
        skill = sum(sum(r[2:]) for r in t["rulers"]) / len(t["rulers"])
        out.append(("Average ruler skill (ADM+DIP+MIL)", f"{round(skill, 1)} (luck, not choice)"))
    return out


def _section(title, lines):
    return [f"## {title}", ""] + lines if lines else []


def _timeline(t):
    yearly = t["yearly"]
    if not yearly:
        return []
    picked = [r for r in yearly if (r["year"] - yearly[0]["year"]) % 10 == 0]
    if picked[-1] is not yearly[-1]:
        picked.append(yearly[-1])
    rows, prev = [], 0
    for r in picked:
        upto = r["year"] if r is not yearly[-1] else 10**6
        span = [c[1] for c in t["changes"] if prev < day(c[0])[0] <= upto]
        rows.append((str(r["year"]), r["provinces"], r["provincesRank"], r["income"], r["incomeRank"], r["scoreRank"], r["inflation"],
                     span.count("Gained"), span.count("Lost")))
        prev = r["year"]
    extra = t.get("untracked") or {}
    L = []
    if any(extra.values()):
        L += [f"_The save has no dated owner change for {extra.get('gained', 0)} provinces you hold now and {extra.get('lost', 0)} you no longer hold "
              "(console, release or custom-nation setup), so the gained and lost figures leave them out._", ""]
    L += table(["January of", "Provinces", "Province rank", "Income", "Income rank", "Score rank", "Inflation", "Gained", "Lost"], rows)
    for key, title in (("provinces", "Provinces"), ("income", "Yearly income")):
        points = [(r["year"], r[key]) for r in yearly if r[key] is not None]
        if len(points) >= 3:
            L += chart(title, [p[0] for p in points], [p[1] for p in points], axis="year")
    return L


def _territory(t):
    groups = {}
    for stamp, change, other, name in t["changes"]:
        groups.setdefault((stamp, change, other), []).append(name)
    rows = [(*key, len(n), ", ".join(n[:8]) + (f" +{len(n) - 8}" if len(n) > 8 else "")) for key, n in groups.items()]
    return table(["Date", "Change", "Other country", "Count", "Provinces"], rows) if rows else []


def _money(ledger):
    def named(key, names):
        values = [_num(v) for v in ledger.get(key, [])]
        sums = {}
        for i, v in enumerate(values):
            label = names.get(i, "Other")
            sums[label] = sums.get(label, 0) + v
        return sorted(((k, round(v, 2)) for k, v in sums.items() if round(v, 2)), key=lambda r: -r[1])

    L = []
    spent = named("totalexpensetable", EXPENSE)
    if spent:
        total = sum(v for _, v in spent)
        L += ["### Spent since the start", ""] + table(["Category", "Ducats", "Share"], [(k, v, f"{_share(v, total)}%") for k, v in spent])
    month = [("Income", named("lastmonthincometable", dict(enumerate(INCOME)))), ("Expense", named("lastmonthexpensetable", EXPENSE))]
    if any(rows for _, rows in month):
        L += ["### Last month", ""]
        for title, rows in month:
            if rows:
                L += table([title, "Ducats"], rows)
    return L


def md(t, ledger, words):
    """Every campaign section, in reading order; empty ones are left out. words() turns game ids into words."""
    wars = [(w["name"], w["from"], w["to"] or "ongoing", w["side"], w["result"], f"{w['won']}-{w['lost']}", w["menLost"],
             w["attrition"], w["enemyLost"], ", ".join(w["enemies"])) for w in t["wars"]]
    costly = sorted((b for b in t["battles"] if not b["naval"] and b["ours"]), key=lambda b: -b["ours"])[:10]
    costly = [(b["date"], b["name"], b["war"], b["ours"], b["theirs"], "yes" if b["won"] else "no") for b in costly]
    advice = _advice(t, ledger)
    return (_section("Where to improve", bullets(advice) if advice else [])
            + _section("Timeline", _timeline(t))
            + _section("Territory changes", _territory(t))
            + _section(f"Wars ({len(wars)})", table(["War", "From", "To", "Side", "Result", "Battles won-lost", "Our men lost",
                                                     "Of which attrition", "Enemy men lost", "Enemies"], wars) if wars else [])
            + _section("Costliest battles", table(["Date", "Battle", "War", "Our losses", "Their losses", "Won"], costly) if costly else [])
            + _section("Rulers", table(["Since", "Ruler", "ADM", "DIP", "MIL"], t["rulers"]) if t["rulers"] else [])
            + _section("Ideas taken", table(["Date", "Idea"], [(d, words(i)) for d, i in t["ideas"]]) if t["ideas"] else [])
            + _section("Money", _money(ledger)))
