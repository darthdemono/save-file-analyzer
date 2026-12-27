"""summary dict -> Markdown. Bold-label bullets, tables, counts as a plain column."""
from collections import Counter

NOTE = "_Made by Save File Analyzer. Figures worked out from the save rather than stored in it say so where they appear._"


def n(v):
    """Whole numbers print whole, whether the source held 5 or 5.0."""
    if isinstance(v, float): return f"{int(v):,}" if v.is_integer() else f"{v:,.1f}"
    if v is None: return "None"
    return f"{v:,}" if isinstance(v, int) and not isinstance(v, bool) else str(v)


def table(head, rows):
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(n(c) for c in r) + " |" for r in rows]


def cell(s):
    return str(s).replace("|", "/").replace("\n", " ")


def fold(summary, lines):
    return ["<details>", f"<summary>{summary}</summary>", "", *lines, "</details>", ""]


def head_of(m):
    me, ig = m["meta"], m["integrity"]
    return [f"- **Area:** {me['area']}", f"- **Header title:** {me['title']}",
            f"- **Difficulty setting:** {n(me['difficulty'])}", f"- **Modules loaded:** {', '.join(me['modules'])}",
            f"- **Files in the save:** {n(me['files'])}, {n(me['bytes'])} bytes",
            f"- **Read integrity:** {n(ig['files'])} files, {n(ig['gffResources'])} resources, {n(ig['undecodedBytes'])} undecoded bytes, "
            f"{n(ig['unreferencedBytes'])} bytes of leftover table space that nothing points at", ""]


def open_steps(steps, prefix=""):
    out = []
    for s in steps:
        path = prefix + cell(s["name"])
        if s["state"] == "open": out.append(f"- open: {path}" + (" (optional)" if s["optional"] else ""))
        out += open_steps(s["steps"], path + " > ")
    return out


def step_tree(steps):
    """One line per quest: steps in order, sub-steps in brackets, done unless marked."""
    return "; ".join(cell(s["name"]) + ("" if s["state"] == "done" else f" ({s['state']})") + (" (optional)" if s["optional"] else "")
                     + (f" [{step_tree(s['steps'])}]" if s["steps"] else "") for s in steps)


def now(m, h2):
    hero, q = m["hero"], m["quests"]
    h3 = h2 + "#"
    t = hero["talentPoints"]
    L = [f"{h2} Now: {hero['name'] or 'Hero'}, Day {hero['day']}, {hero['time']}", "",
         f"- **Level:** {n(hero['level'])}  ·  **Experience:** {n(hero['experience'])}  ·  **Gold:** {n(hero['gold'])} orens",
         f"- **Hit points:** {n(hero['hitPoints'])}  ·  **Endurance:** {n(hero['endurance'])}  ·  **Toxicity:** {n(hero['toxicity'])} of {n(hero['toxicityCap'])}",
         f"- **Talent points unspent:** bronze {n(t['bronze'])}, silver {n(t['silver'])}, gold {n(t['gold'])}  ·  quest talents: bronze {n(t['questBronze'])}, silver {n(t['questSilver'])}, gold {n(t['questGold'])}",
         f"- **Signs known:** " + (", ".join(f"{k} {v}" for k, v in hero["signs"].items()) or "none") + (f"  ·  **selected:** {hero['activeSign']}" if hero["activeSign"] else ""),
         f"- **Position:** {', '.join(n(v) for v in hero['position'])} in area `{hero['areaTag']}`"]
    if hero["trackedQuest"]: L.append(f"- **Tracked quest:** {hero['trackedQuest']}" + (f", phase {hero['trackedPhase']}" if hero["trackedPhase"] else ""))
    L += ["", f"{h3} Equipment", "", "_Effects and price are inferred from the item's own fields, not checked in game._", ""]
    L += (table(["Item", "Kind", "Price", "Effects"], [(cell(i["name"]), i["kind"], i["cost"], cell(", ".join(i["effects"]))) for i in hero["equipment"]])
          if hero["equipment"] else ["_nothing equipped_"]) + [""]
    active = [x for x in q["list"] if x["state"] == "active"]
    L += [f"{h3} Active quests ({n(len(active))})", ""]
    for x in active:
        L += [f"#### {cell(x['title'])} ({x['act']})", ""]
        if x["phase"] or x["hint"]: L += [cell(": ".join(v for v in (x["phase"], x["hint"]) if v)), ""]
        if x["desc"]: L += [cell(x["desc"]), ""]
        steps = open_steps(x["steps"])
        if x["unmet"]: steps.append("- still waiting for: " + "; ".join(cell(u) for u in x["unmet"]))
        if steps: L += steps + [""]
    return L


def places(m, h2, first=None, history=None):
    first, history = first or {}, history or {}
    rows = []
    for mod in m["world"]:
        s = mod["lastSeen"] or {}
        rows.append((mod["module"], first.get(mod["module"], ""), f"Day {s['day']}, {s['time']}" if s else "", s.get("kills", ""), s.get("weather", "")))
    L = [f"{h2} Places", "", "_Last there, kills and weather code come from the copy of Geralt frozen in each module (inferred for modules other than the current one)._", ""]
    L += table(["Module", "First loaded", "Last there", "Kills by then", "Weather code"], rows) + [""]
    for mod in m["world"]:
        body = history.get(mod["module"], [])
        body = body + [""] if body else []
        body += table(["Area", "Creatures", "Placeables", "Doors", "Waypoints", "Monsters", "Killed", "Loot in containers"],
                      [(f"{a['name'] or a['resref']} (`{a['resref']}`)", a["creatures"], a["placeables"], a["doors"], a["waypoints"], a["monsters"], a["monstersKilled"], a["containerItems"]) for a in mod["areas"]]) + [""]
        for key, title in (("notes", "Map labels"), ("left", "Quest items left behind")):
            lines = [f"- `{a['resref']}`: " + ", ".join(cell(x) for x in a[key]) for a in mod["areas"] if a[key]]
            if lines: body += [f"**{title}**", ""] + lines + [""]
        L += fold(f"Module {mod['module']}", body)
    return L


def people(m, h2, talked=None):
    talked = talked or {}
    st, dialogs = m["story"], m["hero"]["dialogs"]
    L = [f"{h2} People", "", f"{n(len(st['npcList']))} story characters tracked, {n(len(dialogs))} dialogue files heard ({n(sum(dialogs.values()))} replies).", ""]
    L += fold("Story characters", table(["Character", "Phase now", "Phase before", "State code"],
              [(x["npc"], x["phase"] or "", x["previous"] or "", x["state"]) for x in st["npcList"]]) + [""])
    L += fold("Conversations", table(["Dialogue file", "First heard", "Replies"], [(k, talked.get(k, ""), v) for k, v in dialogs.items()]) + [""])
    return L


def quests(m, h2, when=None):
    when = when or {}
    q = m["quests"]
    L = [f"{h2} Quests", "", f"- **{n(q['total'])} quests in the journal database:** " + ", ".join(f"{v} {s}" for s, v in q["states"].items()),
         f"- **Journal pages read:** {n(q['journalRead'])} of {n(q['journalEntries'])}" + (f", unread in quests: {', '.join(q['unreadQuests'])}" if q["unreadQuests"] else ""), ""]
    L += table(["Part", "Completed", "Active", "Failed", "Not started"], [(a, c.get("completed", 0), c.get("active", 0), c.get("failed", 0), c.get("not started", 0)) for a, c in q["byAct"].items()]) + [""]
    for act in q["byAct"]:
        mine = [x for x in q["list"] if x["act"] == act]
        begun = [x for x in mine if x["state"] != "not started"]
        body = []
        if begun:
            body += table(["Quest", "State", "Begun", "Ended"], [(cell(x["title"]), x["state"], *when.get(x["id"], ("", ""))) for x in begun]) + [""]
            body += [f"- failed, {cell(x['title'])}: {cell(x['desc'])}" for x in begun if x["state"] == "failed" and x["desc"]]
            steps = [f"- **{cell(x['title'])}:** {step_tree(x['steps'])}" for x in begun if x["steps"]]
            if steps: body += ["", "_Steps are the game's internal notes: in order, sub-steps in brackets, done unless marked._", ""] + steps + [""]
        rest = [cell(x["title"]) for x in mine if x["state"] == "not started"]
        if rest: body += ["Not started: " + "; ".join(rest), ""]
        L += fold(f"{act}: {len(begun)} of {len(mine)} started", body)
    return L


def stuff(m, h2):
    hero, st = m["hero"], m["story"]
    groups = {}
    for i in hero["inventory"]:
        groups.setdefault(i["market"] or "Other", Counter())[i["name"]] += i["count"]
    total = sum(i["count"] for i in hero["inventory"])
    L = [f"{h2} Inventory, alchemy and books", "",
         f"{n(total)} items in {n(len(hero['inventory']))} stacks, {n(len(hero['abilities']))} abilities, {n(len(hero['recipes']))} recipes, "
         f"{n(len(hero['identified']))} substances identified, {n(len(hero['books']))} books read.", ""]
    body = []
    for g in sorted(groups):
        c = groups[g]
        body += [f"**{g} ({n(sum(c.values()))})**", ""] + table(["Item", "×"], sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))) + [""]
    quest_items = sorted({i["name"] for i in hero["inventory"] if i["quest"]})
    if quest_items: body += ["**Quest items:** " + ", ".join(quest_items), ""]
    L += fold("Inventory", body)
    body = [", ".join(a["name"] for a in hero["abilities"]) or "_none_", ""]
    if hero["styles"]: body += table(["Style", "Weapon", "Attacks", "Attack names"], [(s["id"], s["weapon"], s["attacks"], cell(", ".join(s["names"]))) for s in hero["styles"]]) + [""]
    L += fold("Abilities and sword styles", body)
    body = ["**Identified:** " + (", ".join(hero["identified"]) or "none"), ""]
    if hero["recipes"]:
        body += table(["Recipe", "Base", "Ingredients"], [(cell(r["name"]), r["base"] or "", ", ".join(f"{k} {v}" for k, v in r["ingredients"].items())) for r in hero["recipes"]]) + [""]
    L += fold("Alchemy", body)
    L += fold("Books and scrolls read", [f"- {b}" for b in hero["books"]] + [""])
    k = hero["kills"]
    L += fold(f"Kills ({n(k['total'])})", table(["Kind", "Count"], list(k["byKind"].items())) + [""])
    shops = [s for s in st["stores"] if not s["storage"]]
    body = table(["Merchant", "Stacks", "Items on sale", "Last used, day (inferred)"],
                 [(cell(s["tag"]), len(s["items"]), sum(i["count"] for i in s["items"]), s["lastUsed"] or "") for s in shops]) + [""]
    L += fold(f"Merchants ({n(len(shops))})", body)
    for s in (s for s in st["stores"] if s["storage"]):
        L += fold(f"Storage {s['tag']}", (table(["Item", "×"], [(cell(i["name"]), i["count"]) for i in s["items"]]) if s["items"] else ["_empty_"]) + [""])
    return L


def appendix(m, h2, extra=()):
    st, var = m["story"], m["variables"]
    L = [f"{h2} Appendix", "", f"- **Story phase:** {', '.join(st['phases'])}  ·  **Map regions:** {n(st['mapRegions'])}  ·  **Modules visited:** {', '.join(st['modulesVisited'])}",
         f"- **{n(var['total'])} script variables**, {n(var['monologues'])} monologue flags, {n(var['cutscenes'])} cutscene flags", ""]
    L += fold("Script variables", table(["Variable", "Value"], [(cell(k), cell(n(v))) for k, v in var["all"].items()]) + [""])
    L += fold(f"Dialogue flags ({n(len(st['flags']))}, meaning of the values unknown)", [", ".join(f"{cell(k)} {v}" for k, v in st["flags"].items()), ""])
    killed = [x for x in st["spawns"] if x["killed"]]
    L += fold(f"Spawn sets with kills ({n(len(killed))}, inferred)", table(["Set", "Creature", "Killed", "Spawned"],
              [(x["set"], x["template"], x["killed"], x["spawned"]) for x in killed]) + [""])
    body = ["_How often each field occurs in this save. Everything not spelled out above is engine or level data whose meaning is unused or unknown._", ""]
    body += [f"- **{g}:** " + ", ".join(f"{k} {n(v)}" for k, v in c.items()) for g, c in m["census"].items()]
    L += fold("Field census", body + [""])
    for title, lines in extra: L += fold(title, lines)
    return L


def journal(m, h2):
    entries = m["quests"]["journal"]
    if not entries: return []
    L = [f"{h2} Journal", "", "_Day and time are the in-game clock when the entry was written._", ""]
    by = {}
    for j in entries: by.setdefault(j["day"], []).append(j)
    for day in sorted(by):
        L += fold(f"Day {day} ({len(by[day])} entries)", [f"- {j['time'] or ''} {j['category']}: {cell(j['entry'])}" + ("" if j["read"] else " (unread)") for j in by[day]] + [""])
    return L


def md(m, source=None, heading="#"):
    h2 = heading + "#"
    L = [f"{heading} The Witcher save: {m['meta']['saveName']}", ""]
    if source: L += [f"_Source: `{source}`_", ""]
    L += [NOTE, ""] + head_of(m)
    L += now(m, h2) + places(m, h2) + people(m, h2) + quests(m, h2) + stuff(m, h2) + journal(m, h2) + appendix(m, h2)
    return "\n".join(L).rstrip() + "\n"
