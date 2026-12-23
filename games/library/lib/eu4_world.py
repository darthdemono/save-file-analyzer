"""The current player's diplomacy, trade, estates, loans and policies out of one EU4 save.
readers/eu4.py calls extract() (ids only, so it can be cached) and md() (names looked up there)."""
import re

from lib import eu4_loc as loc
from lib import paradox as P
from lib.common import table
from lib.eu4_timeline import _first, _num, _pairs, day

# save name -> (label, whether it matters who is listed first)
LINKS = {"dependency": ("Subject", True), "alliance": ("Alliance", False), "royal_marriage": ("Royal marriage", False),
         "guarantee": ("Guarantee", True), "military_access": ("Military access", True),
         "transfer_trade_power": ("Trade power transfer", True), "war_reparations": ("War reparations", True),
         "knowledge_sharing": ("Knowledge sharing", True), "warning": ("Warning", True),
         "support_independence": ("Support independence", True), "support_heir": ("Support heir", True),
         "improve_relation": ("Improving relations", True)}
ENVOYS = ("merchants", "diplomats", "colonists", "missionaries")


def _every(doc, block, name):
    return [v for k, v in _pairs(doc, block) if str(k) == name]


def _str(doc, plain, block):
    """name -> shown value of a block's single values."""
    return {k: str(plain(doc, v)) for k, v in _first(doc, block).items() if not isinstance(v, P.Block)}


def _diplomacy(doc, plain, block, country, player, now):
    links, claims = [], []
    for kind, v in _pairs(doc, block):
        kind = str(kind)
        if kind != "casus_belli" and kind not in LINKS:
            continue
        d = _str(doc, plain, v)
        if player not in (d.get("first"), d.get("second")):
            continue
        until = d.get("end_date", "")
        d["ended"] = bool(until) and day(until) <= day(now)
        d["kind"] = kind
        (claims if kind == "casus_belli" else links).append(d)
    truces = []
    for relations in _every(doc, country, "active_relations"):
        for tag, v in _pairs(doc, relations):
            d = _str(doc, plain, v)
            if d.get("truce") == "yes":
                truces.append((str(tag), d.get("last_war", "")))
    rivals = [(d.get("country", ""), d.get("date", "")) for d in (_str(doc, plain, v) for v in _every(doc, country, "rival"))]
    return {"links": links, "claims": claims, "truces": truces, "rivals": rivals}


def _trade(doc, plain, block, player):
    rows = []
    for node in _every(doc, block, "node"):
        n = _first(doc, node)
        d = _first(doc, n.get(player))
        power, trader = _num(d.get("val")), str(plain(doc, d.get("has_trader", ""))) == "yes"
        if not (power or trader):
            continue
        total = _num(n.get("total"))
        tags = [str(plain(doc, x)) for _, x in _pairs(doc, n.get("top_power"))]
        powers = [_num(x) for _, x in _pairs(doc, n.get("top_power_values"))]
        rows.append({"node": str(plain(doc, n.get("definitions", ""))), "share": round(100 * power / total, 1) if total else None,
                     "power": round(power, 1), "provinces": round(_num(d.get("province_power")), 1),
                     "money": round(_num(d.get("money")), 2), "trader": trader, "home": "has_capital" in d,
                     # type=1 entries are the merchants that move trade on (they have no money); the rest collect
                     "steering": str(plain(doc, d.get("type", ""))) == "1",
                     "policy": str(plain(doc, d.get("trading_policy", ""))) if trader else "",
                     "value": round(_num(n.get("current")), 2), "retention": round(100 * _num(n.get("retention")), 1),
                     "top": list(zip(tags, powers))[:3]})
    return sorted(rows, key=lambda r: (-r["money"], -r["power"]))


def extract(doc, top, country, player, now, plain, provinces):
    envoys = {}
    for kind in ENVOYS:
        sent = [_first(doc, x) for block in _every(doc, country, kind) for x in _every(doc, block, "envoy")]
        if sent:
            envoys[kind] = (sum("action" in e for e in sent), len(sent))
    estates = []
    for v in _every(doc, country, "estate"):
        e = _first(doc, v)
        privileges = [[str(plain(doc, x)) for _, x in _pairs(doc, p)][:2] for _, p in _pairs(doc, e.get("granted_privileges"))]
        mods = [_str(doc, plain, m) for m in _every(doc, v, "influence_modifier")]
        estates.append({"type": str(plain(doc, e.get("type", ""))), "loyalty": _num(e.get("loyalty")), "land": _num(e.get("territory")),
                        "privileges": [p for p in privileges if len(p) == 2], "mods": mods})
    agendas = []
    for v in _every(doc, country, "active_agenda"):
        a = _first(doc, v)
        target = _first(doc, _first(doc, a.get("scope")).get("saved_event_target"))
        number = str(plain(doc, target.get("province", "")))
        province = _first(doc, provinces.get("-" + number)) if number else {}
        if a.get("agenda") is not None:
            agendas.append({**_str(doc, plain, v), "province": str(plain(doc, province.get("name", "")))})
    return {"diplomacy": _diplomacy(doc, plain, top.get("diplomacy"), country, player, now),
            "trade": _trade(doc, plain, top.get("trade"), player), "envoys": envoys, "estates": estates, "agendas": agendas,
            "loans": [_str(doc, plain, v) for v in _every(doc, country, "loan")],
            "policies": [_str(doc, plain, v) for v in _every(doc, country, "active_policy")]}


def _titled(level, title, head, rows):
    return ["#" * level + " " + title, ""] + table(head, rows) if rows else []


def _diplomacy_md(d, player, tag):
    def link(x):
        ours = x.get("first") == player
        label, directed = LINKS[x["kind"]]
        if x.get("subject_type"):
            label += f": {loc.name(x['subject_type'])}"
        if x.get("amount"):
            label += f" ({round(100 * _num(x['amount']))}%)"
        way = ("ours toward them" if ours else "theirs toward us") if directed else ""
        return (label, tag(x.get("second" if ours else "first", "")), way, x.get("start_date", ""), x.get("end_date", ""))

    head = ["Relation", "With", "Direction", "Since", "Until"]
    order = list(LINKS)
    links = sorted(d["links"], key=lambda x: (order.index(x["kind"]), day(x.get("start_date") or "0.0.0")))
    L = _titled(3, "In force", head, [link(x) for x in links if not x["ended"]])
    L += _titled(3, "Ended", head, [link(x) for x in links if x["ended"]])
    for title, column, side, other in (("Claims and casus belli held", "Against", "first", "second"),
                                       ("Casus belli held against us", "Held by", "second", "first")):
        groups = {}  # one row per reason and date; a single war goal can name dozens of countries
        for c in d["claims"]:
            if c.get(side) == player and not c["ended"]:
                groups.setdefault((loc.name(c.get("type", "")), c.get("start_date", "")), []).append(tag(c.get(other, "")))
        rows = [(reason, since, len(who), ", ".join(who[:12]) + (f" +{len(who) - 12}" if len(who) > 12 else ""))
                for (reason, since), who in sorted(groups.items(), key=lambda g: day(g[0][1] or "0.0.0"))]
        L += _titled(3, title, ["Reason", "Since", "Countries", column], rows)
    L += _titled(3, "Truces", ["With", "Last war"], [(tag(t), when) for t, when in d["truces"]])
    L += _titled(3, "Rivals", ["Country", "Since"], [(tag(t), when) for t, when in d["rivals"]])
    return ["## Diplomacy", ""] + L if L else []


def _trade_md(w, tag):
    rows = []
    for r in w["trade"]:
        does = ("steering" if r["steering"] else "collecting") if r["trader"] else ""
        if r["home"]:
            does = f"{does}, home node" if does else "home node"
        rows.append((loc.name(r["node"]), None if r["share"] is None else f"{r['share']}%", r["power"], r["provinces"], r["money"], does,
                     loc.name(r["policy"]), r["value"], f"{r['retention']}%", ", ".join(f"{tag(t)} {round(p, 1)}" for t, p in r["top"])))
    L = table(["Node", "Our power share", "Our power", "From provinces", "Money", "Merchant", "Policy", "Node value",
               "Retention", "Top 3 powers"], rows) if rows else []
    if w["envoys"]:
        L += ["Envoys with an assignment: " + ", ".join(f"{k} {a} of {b}" for k, (a, b) in w["envoys"].items()) + ".", ""]
    return ["## Trade", ""] + L if L else []


def _estates_md(w):
    estates = w["estates"]
    if not estates:
        return []
    L = ["## Estates", ""] + table(
        ["Estate", "Loyalty", "Land share", "Privileges", "Influence from modifiers"],
        [(loc.name(e["type"]), round(e["loyalty"], 1), f"{round(e['land'], 1)}%", len(e["privileges"]),
          round(sum(_num(m.get("value")) for m in e["mods"]), 1)) for e in estates])
    privileges, mods = [], []
    for e in estates:
        estate = loc.name(e["type"])
        privileges += [(estate, loc.name(p, ESTATE_NAME=estate), since) for p, since in e["privileges"]]
        mods += [(estate, loc.name(m.get("desc", "")), round(_num(m.get("value")), 1), m.get("date", "")) for m in e["mods"]]
    L += _titled(3, "Privileges", ["Estate", "Privilege", "Since"], privileges)
    L += _titled(3, "Influence modifiers", ["Estate", "Source", "Value", "Date"], mods)
    agendas = []
    for a in w["agendas"]:
        title = loc.name(a.get("agenda", ""))
        if a["province"]:
            title = re.sub(r"\[agenda_province\.[^\]]*\]", lambda _: a["province"], title)
        agendas.append((loc.name(a.get("estate", "")), title, a["province"], a.get("expiry_date", "")))
    return L + _titled(3, "Active agenda", ["Estate", "Agenda", "Province", "Expires"], agendas)


def md(w, player, custom):
    def tag(t):
        return loc.country(t, custom)

    L = _diplomacy_md(w["diplomacy"], player, tag) + _trade_md(w, tag) + _estates_md(w)
    L += _titled(2, "Loans", ["Amount", "Interest", "Due", "Lender"],
                 [(_num(x.get("amount")), f"{_num(x.get('interest'))}%", x.get("expiry_date", ""), tag(x.get("lender", "---")))
                  for x in w["loans"]])
    L += _titled(2, "Policies", ["Policy", "Since"], [(loc.name(x.get("policy", "")), x.get("date", "")) for x in w["policies"]])
    return L
