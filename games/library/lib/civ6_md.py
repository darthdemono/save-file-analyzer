"""Markdown for one Civilization VI save model (lib/civ6_model.py)."""
import re

from lib.common import bullets, n, table

LEGEND = ("`@` city, capital letters are borders ({}), `+` city-state land, `~` ocean, `-` coast, `^` mountain, "
          "`.` grass, `,` plains, `:` desert, `;` tundra, `*` snow.")


def chart(title, points):
    """A line chart over turns (lib.common.chart labels its axis "save", which is wrong inside one save)."""
    step = max(1, len(points) // 30)
    pick = points[::step] + ([] if (len(points) - 1) % step == 0 else [points[-1]])
    return ["```mermaid", "xychart-beta", f'  title "{title}"', '  x-axis "turn" [' + ", ".join(str(t) for t, _ in pick) + "]",
            "  line [" + ", ".join(f"{v:.6g}" for _, v in pick) + "]", "```", ""]


def who(m):
    civs = {c["id"]: c for c in m["civs"]}
    return lambda pid: "?" if pid not in civs else civs[pid]["civ"] + (" (you)" if pid == m["me"] else "")


def counts(d):
    return ", ".join(f"{k} {v}" if v > 1 else k for k, v in d.items())


def counts_of(d):
    return ", ".join(f"{k} {v:,}" for k, v in d.items()) or "-"


def _progress(c):
    if not c["queue"]:
        return "-"
    return n(c["producedSoFar"]) + (f" of {n(c['productionCost'])}" if c["productionCost"] else "")


def _loyalty(c):
    return "-" if not c["loyalty"] else f"{n(c['loyalty'][0])} ({c['loyalty'][1]:+g} a turn)"


def checklist(title, done, total, extra=()):
    missing = [x for x in total if x not in set(done)]
    L = [f"### {title}: {len(done)} of {len(total)}", "", f"**Done:** {', '.join(done) or 'none yet'}", ""]
    for label, items in extra:
        if items:
            L += [f"**{label}:** {', '.join(items)}", ""]
    return L + [f"**Not yet ({len(missing)}):** {', '.join(missing) or 'nothing'}", ""]


def _context(m):
    me = next(c for c in m["civs"] if c["id"] == m["me"])
    majors = sorted((c for c in m["civs"] if c["major"]), key=lambda c: -(c["now"].get("Score") or 0))
    mine = sorted((c for c in m["cities"] if c["owner"] == m["me"]), key=lambda c: -c["population"])
    built = {w: c for c in m["cities"] for w in c["wonders"]}
    return me, majors, mine, built, who(m)


def overview(m):
    me, majors, mine, built, name = _context(m)
    now, totals = me["now"], m["totals"]
    rank = next((i for i, c in enumerate(majors, 1) if c["id"] == m["me"]), None)
    rivals = [c for c in majors if c["id"] != m["me"]]
    gone = [c["civ"] for c in rivals if not c["cities"] and m["turn"] > 30]
    L = [f"# Civilization VI: {m['leader']} of {m['civ']}, turn {m['turn']}", "", f"_Source: `{m['file']}`_", "", "## At a glance", ""]
    L += bullets([
        ("Game", f"{m['difficulty']} difficulty, {m['speed']} speed, {m['mapSize']} {m['map']} map"),
        ("Standing", f"rank {rank} of {len(majors)} major civilizations by score ({n(now.get('Score'))})" if rank and now else None),
        ("Empire", f"{me['cities']} cities, {me['population']} citizens, {me['tiles']} tiles"),
        ("Per turn", f"{n(now.get('Science per turn'))} science, {n(now.get('Culture per turn'))} culture, {n(now.get('Faith per turn'))} faith"
                     + (f", {n(me['gpt'])} gold" if me["gpt"] is not None else "") if now else None),
        ("Treasury", f"{n(round(me['gold']))} gold" if me["gold"] is not None else None),
        ("Research", f"{len(me['techs'])} of {len(totals['techs'])} technologies, {len(me['civics'])} of {len(totals['civics'])} civics"
                     if m["hasResearch"] else None),
        ("Wonders", f"{sum(len(c['wonders']) for c in mine)} in your cities; {len(built)} of {len(totals['wonders'])} standing in the world"),
        ("Rivals eliminated", f"{len(gone)} of {len(rivals)}" + (f" ({', '.join(gone)})" if gone else "")),
        ("War record", f"{me['events']['Cities captured']} cities captured, {me['events']['Cities lost']} lost, "
                       f"{me['events']['Enemy units destroyed']} enemy units destroyed, {me['events']['Own units lost']} of yours lost"),
    ])
    L += ["## Major civilizations", ""]
    L += table(["Civilization", "Leader", "Score", "Cities", "Citizens", "Tiles", "Science", "Culture", "Faith", "Gold", "Techs", "Civics", "Units"],
               [(name(c["id"]), c["leader"], c["now"].get("Score"), c["cities"], c["population"], c["tiles"], c["now"].get("Science per turn"),
                 c["now"].get("Culture per turn"), c["now"].get("Faith per turn"), None if c["gold"] is None else round(c["gold"]),
                 len(c["techs"]), len(c["civics"]), sum(c["units"].values())) for c in majors])
    L += ["Yields are the game's own figures for the last completed turn. Gold is the treasury in each player's record.", ""]
    return L


def over_time(m):
    me, majors, _, _, name = _context(m)
    L, mine = [], m["history"].get(str(m["me"]), {})
    if len(mine.get("Score", {})) > 2:
        L += ["## Over the game", "", "From the game's own statistics, which every save carries from turn 1.", ""]
        ts = sorted(mine["Score"], key=int)
        for label in ("Score", "Science per turn", "Culture per turn"):
            if label in mine:
                L += chart(f"Your {label.lower().removesuffix(' per turn')}{' per turn' * label.endswith('per turn')}",
                           [(int(t), mine[label].get(t, 0)) for t in ts])
        step = max(10, round(int(ts[-1]) / 150) * 10)
        marks = [t for t in ts if int(t) % step == 0]
        marks += [] if ts[-1] in marks else [ts[-1]]
        for label in ("Score", "Science per turn"):
            L += [f"### {label}, every {step} turns", ""]
            L += table(["Turn", *[c["civ"] for c in majors]],
                       [(int(t), *[m["history"].get(str(c["id"]), {}).get(label, {}).get(t, "-") for c in majors]) for t in marks])
    L += ["## Since turn 1", "", "Counted by the game itself.", ""]
    return L + table(["Count", *[name(c["id"]) for c in majors]],
                     [(label, *[c["events"][label] for c in majors]) for label in me["events"] if any(c["events"][label] for c in majors)])


def empire(m):
    me, majors, mine, built, name = _context(m)
    totals = m["totals"]
    L = [f"## Your cities ({len(mine)})", ""]
    L += table(["City", "Position", "Citizens", "Origin", "Wonders", "Buildings", "Started, not finished"],
               [(c["name"], f"{c['x']}, {c['y']}", c["population"], "founded by you" if c["founder"] == m["me"] else f"taken; founded by {name(c['founder'])}",
                 ", ".join(c["wonders"]) or "-", ", ".join(c["buildings"]) or "-", ", ".join(c["unfinished"]) or "-") for c in mine])
    posts = {(g["owner"], g["city"]): g["governor"] for g in m["governors"] if g["city"]}
    if mine:
        L += ["### What each city is doing", "", "Production is what the city has put into the item so far. The cost is stored only for districts.", ""]
        L += table(["City", "Producing", "Production so far", "Queued after", "Put into other items", "Food stored", "Culture towards the next tile", "Loyalty", "Main religion", "Governor"],
                   [(c["name"], (c["queue"] or ["nothing"])[0], _progress(c), ", ".join(c["queue"][1:]) or "-", counts_of(c["banked"]),
                     "-" if c["food"] is None else n(round(c["food"])), "-" if c["border"] is None else n(round(c["border"])), _loyalty(c), c["religion"] or "-", posts.get((m["me"], c["name"]), "-")) for c in mine])
    others = sorted((c for c in m["cities"] if c["owner"] != m["me"]), key=lambda c: (c["owner"], -c["population"]))
    L += [f"## Cities of others ({len(others)})", "", "<details><summary>Every other city</summary>", ""]
    L += table(["Owner", "City", "Position", "Citizens", "Founded by", "Producing", "Production so far", "Put into other items", "Loyalty", "Main religion", "Wonders", "Buildings"],
               [(name(c["owner"]), c["name"], f"{c['x']}, {c['y']}", c["population"], name(c["founder"]), (c["queue"] or ["nothing"])[0], _progress(c),
                 counts_of(c["banked"]), _loyalty(c), c["religion"] or "-", ", ".join(c["wonders"]) or "-", ", ".join(c["buildings"]) or "-") for c in others])
    L += ["</details>", ""]
    L += [f"## Your units ({len(m['myUnits'])})", ""]
    L += table(["Unit", "Position", "Damage", "Formation (0 single, 1 corps or fleet, 2 army or armada)", "Level", "Experience", "Promotions", "Job"],
               [(u["unit"], f"{u['x']}, {u['y']}", u["damage"], u["formation"], u["level"] or "-", "-" if u["xp"] is None else u["xp"],
                 ", ".join(u["promotions"]) or "-", u["job"] or "-") for u in sorted(m["myUnits"], key=lambda u: (u["unit"], -(u["xp"] or 0), u["x"], u["y"]))])
    if m["governors"]:
        living = {c["id"] for c in majors if c["cities"]}
        rows = [(name(g["owner"]), g["governor"], g["city"] or ("a city no longer standing" if g["inPost"] else "unassigned"),
                 "yes" if g["inPost"] else "no", ", ".join(g["promotions"]) or "-") for g in sorted(m["governors"], key=lambda g: g["owner"] != m["me"]) if g["owner"] in living]
        L += ["## Governors", ""] + table(["Civilization", "Governor", "City", "Established", "Promotions"], rows)
    if m["hasResearch"]:
        L += ["## Research", ""]
        for title, done, progress, boosted, total, verb, boost in (
                ("Technologies", "techs", "tech_progress", "boosted_techs", "techs", "researched", "Eureka"),
                ("Civics", "civics", "civic_progress", "boosted_civics", "civics", "developed", "Inspiration")):
            banked = [f"{k} ({v:,} banked{', ' + boost if k in me[boosted] else ''})"
                      for k, v in sorted(me[progress].items(), key=lambda kv: -kv[1])]
            waiting = [t for t in me[boosted] if t not in me[done] and t not in me[progress]]
            L += checklist(title, me[done], totals[total], [(f"Partly {verb}", banked), (f"{boost} earned, nothing banked", waiting)])
        L += ["## Government and policies", ""]
        L += checklist("Governments unlocked", me["governments"], totals["governments"])
        L += bullets([("Policy cards slotted now", ", ".join(me["policies"])),
                      (f"Policy cards ever used ({len(me['policies_ever'])})", ", ".join(me["policies_ever"]))])
    origin = {}
    for x in m["moments"]:
        if x["type"].endswith("_WONDER") and "BUILDING" in x["subjects"]:
            origin.setdefault(x["subjects"]["BUILDING"], x)
    L += [f"## Wonders: {len(built)} of {len(totals['wonders'])} standing", ""]
    L += table(["Wonder", "Holder", "City", "Built on turn", "Built by"],
               sorted(((w, name(c["owner"]), c["name"], origin[w]["turn"] if w in origin else "-",
                        name(origin[w]["player"]) if w in origin else "-") for w, c in built.items()),
                      key=lambda r: (not r[1].endswith("(you)"), r[1], r[0])))
    L += [f"**Not standing anywhere ({len(totals['wonders']) - len(built)}):** " + ", ".join(w for w in totals["wonders"] if w not in built), ""]
    return L


def conflict(m):
    me, majors, _, _, name = _context(m)
    L = ["## Army and units", "", "Units on the map in this save.", ""]
    L += table(["Civilization", "Units", "What"], [(name(c["id"]), sum(c["units"].values()), counts(c["units"]) or "-") for c in majors])
    if me["trained"]:
        L += [f"**Units you have trained over the game:** {counts(dict(sorted(me['trained'].items(), key=lambda kv: -kv[1])))}", ""]
    big = {c["id"] for c in majors}
    wars = [(t, a, d) for t, a, d in m["wars"] if a in big and d in big]
    L += ["## Wars", ""] + table(["Turn", "Declared by", "Against"], [(t, name(a), name(d)) for t, a, d in wars])
    if len(m["wars"]) > len(wars):
        L += [f"Another {len(m['wars']) - len(wars)} declarations involve city-states, which follow their suzerain into war.", ""]
    L += ["### Where you stand now", ""]
    L += table(["Civilization", "Relation"], [(name(c["id"]), m["diplomacy"].get(str(c["id"]), "-") if c["cities"] else "eliminated")
                                             for c in majors if c["id"] != m["me"]])
    states = [c for c in m["civs"] if c["level"] == "City State"]
    rows = []
    for c in states:
        envoys = {int(k): v for k, v in c.get("envoys", {}).items()}
        best = max(envoys.values(), default=0)
        leaders = [p for p, v in envoys.items() if v == best]
        rows.append((c["civ"], bool(c["cities"]), c["population"] or "-", envoys.get(m["me"], 0),
                     name(leaders[0]) if best >= 3 and len(leaders) == 1 and c["cities"] else "-",
                     ", ".join(f"{name(p)} {v}" for p, v in sorted(envoys.items(), key=lambda kv: -kv[1]) if p != m["me"]) or "-"))
    L += [f"## City-states ({len(states)} in this game)", ""]
    L += table(["City-state", "Still standing", "Citizens", "Your envoys", "Suzerain", "Other envoys"],
               sorted(rows, key=lambda r: (not r[1], r[4] != name(m["me"]), r[0])))
    return L + ["Suzerain is worked out from the envoy counts (three or more, and more than anyone else).", ""]


def story(m):
    me, majors, _, _, name = _context(m)
    moments, L = m["moments"], []
    faiths = [(x["turn"], x["subjects"].get("RELIGION") or x["subjects"].get("BELIEF"),
               "Religion" if "RELIGION" in x["type"] else "Pantheon", name(x["player"])) for x in moments
              if re.match(r"MOMENT_(RELIGION|PANTHEON)_FOUNDED", x["type"]) and x["subjects"]]
    if faiths:
        L += ["## Faith", ""] + table(["Turn", "Religion or belief", "Kind", "Founded by"], list(dict.fromkeys(faiths)))
    if m["religions"]:
        main = [c["religion"] for c in m["cities"]]
        followers = lambda r: sum(c["followers"].get(r, 0) for c in m["cities"])
        L += ["### Religions today", ""]
        L += table(["Religion", "Founded by", "Turn", "Holy city", "Beliefs", "Cities where it leads", "Followers"],
                   [(r["name"], name(r["founder"]), r["turn"], r["holy"], ", ".join(r["beliefs"]), main.count(r["name"]), followers(r["name"]))
                    for r in m["religions"]])
        mine = sorted((c for c in m["cities"] if c["owner"] == m["me"]), key=lambda c: -c["population"])
        faith_names = [r["name"] for r in m["religions"]]
        if mine:
            L += ["### Followers in your cities", ""]
            L += table(["City", "Citizens", *faith_names, "No religion"],
                       [(c["name"], c["population"], *[c["followers"].get(r, 0) for r in faith_names],
                         c["followers"].get("None", 0 if c["followers"] else c["population"])) for c in mine])
    purse = [c for c in majors if c["faith"] is not None and c["cities"]]
    if purse:
        L += ["### Faith, pantheons and favour", ""]
        L += table(["Civilization", "Faith banked", "Pantheon", "Diplomatic favour", "Favour earned", "Favour spent"],
                   [(name(c["id"]), n(round(c["faith"])), c["pantheon"] or "-", *(c["favour"] or ("-", "-", "-"))) for c in purse])
    living = [c for c in majors if c["cities"] and c["greatPoints"]]
    if m["greatOffers"] and living:
        L += ["## The race for great people", "", "Points banked, and points per turn, towards the person now on offer.", ""]
        L += table(["Class", "On offer", "Points needed", *[name(c["id"]) for c in living]],
                   [(k, person, n(cost), *[f"{n(int(p[0]))} ({p[1]:+g})" if (p := c["greatPoints"].get(k)) else "-" for c in living])
                    for k, (person, cost) in m["greatOffers"].items()])
    people = [(x["turn"], x["subjects"]["GREAT_PERSON_INDIVIDUAL"], name(x["player"])) for x in moments
              if x["type"].startswith("MOMENT_GREAT_PERSON_CREATED") and "GREAT_PERSON_INDIVIDUAL" in x["subjects"]]
    if people:
        L += [f"## Great people ({len(people)} recruited)", "", f"You recruited {sum(p[2].endswith('(you)') for p in people)}.", ""]
        L += table(["Turn", "Great person", "Recruited by"], people)
    ages = {}
    for x in moments:
        if x["type"].startswith("MOMENT_GAME_ERA_STARTED_WITH"):
            ages.setdefault(x["turn"], {})[x["player"]] = x["type"].rsplit("WITH_", 1)[1].removesuffix("_AGE").title()
    if ages:
        L += ["## Ages", "", "The age each civilization entered at the start of each world era.", ""]
        L += table(["Turn", *[name(c["id"]) for c in majors]], [(t, *[a.get(c["id"], "-") for c in majors]) for t, a in sorted(ages.items())])
    big = {c["id"] for c in majors}
    told = [x for x in moments if not x["noise"] and x["player"] in big]
    line = lambda x: (x["turn"], x["title"], x["detail"] or "-", x["city"] or "-")
    head = ["Turn", "Moment", "About", "City"]
    L += ["## Your historic moments", ""] + table(head, [line(x) for x in told if x["player"] == m["me"]])
    L += [f"<details><summary>Historic moments of the other civilizations ({sum(x['player'] != m['me'] for x in told)})</summary>", ""]
    L += table(["Who", *head], [(name(x["player"]), *line(x)) for x in told if x["player"] != m["me"]])
    return L + ["</details>", ""]


def the_map(m):
    info, L = m["mapInfo"], []
    if info:
        size = info["width"] * info["height"]
        L += ["## The map", ""]
        L += bullets([("Size", f"{info['width']} x {info['height']} ({size:,} tiles), {100 * info['land'] / size:.0f}% land"),
                      ("Natural wonders on it", ", ".join(info["natural"]) or "none"),
                      ("Resources inside your borders", counts(info["resources"]) or "none"),
                      ("Improvements inside your borders", counts(info["improvements"]) or "none")])
        L += ["<details><summary>Terrain counts</summary>", ""] + table(["Terrain", "Tiles"], list(info["terrain"].items())) + ["</details>", ""]
        legend = LEGEND.format(", ".join(f"{k} {v}" for k, v in info["legend"].items()))
        L += ["<details><summary>Map picture, north at the top</summary>", "", "```text", *info["picture"], "```", "", legend, "", "</details>", ""]
    return L


def footer(m):
    L = ["## Settings and mods", ""]
    L += bullets([("Save name", m["saveName"]), ("Ruleset", m["ruleset"]), ("Start era", m["startEra"]), ("Game version", m["gameVersion"]),
                  ("Platform", m["platform"]), ("Save size", f"{m['bytes']:,} bytes"), (f"Mods and DLC ({len(m['mods'])})", ", ".join(m["mods"]))])
    L += ["## How far to trust this", "",
          "- Cities, citizens, borders, buildings, wonders, production, religions, loyalty, experience, research, policies and the history figures are read from the save.",
          "- The \"since turn 1\" counters do not subtract razed or traded cities, so founded plus captured can exceed the cities held now.",
          "- The map picture only roughly shows the half-tile offset between rows."]
    if not m["momentNamesTrusted"]:
        L.append("- Some historic moments point at table rows that did not check out, so their subjects are left out.")
    return L + ["- Loyalty and great person points move at the rate shown unless something changes that turn.",
                "- Promotion names are the game's identifiers made readable.",
                "- Not in the save: each city's yields per turn, housing, amenities, and the cost of units, buildings and wonders. The game works them out "
                "while it runs.", ""]


def document(m):
    return overview(m) + over_time(m) + empire(m) + conflict(m) + story(m) + the_map(m) + footer(m)
