"""The Witcher 1 summary: one JSON-able dict per save. Everything the Markdown, the JSON and the
web page show is computed here, so the three cannot drift."""
import re
import struct
from collections import Counter

ENGLISH = (4, 2, 6, 0)  # LocString ids: language id * 2 + gender. 2/4/6 are the English variants, 0 the debug text
POLISH = (10, 0)


def loc(v, order=ENGLISH):
    """Best English string of a LocString, '' when it has none."""
    if not v: return ""
    d = dict(v["strings"])
    return next((d[i] for i in order if d.get(i)), "")


def pretty(s):
    """StyleSteelStrong1 -> Style Steel Strong 1; q9001_barghest -> Q9001 Barghest"""
    s = re.sub(r"(?<=[a-z])(?=[A-Z0-9])|(?<=[0-9])(?=[A-Za-z])", " ", s.replace("_", " ").replace("-", " "))
    return re.sub(r"\s+", " ", s).strip()


def label(s):
    """A table label made readable: MonsterIngredient -> Monster Ingredient, short_axe -> Short axe."""
    p = pretty(str(s))
    return p[:1].upper() + p[1:]


def srt(c, limit=None):
    items = sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))
    return dict(items[:limit] if limit else items)


ACT_OF = {"prologue1": "Prologue", "act1": "Act 1", "act2": "Act 2", "act3": "Act 3", "act4": "Act 4", "act5": "Act 5", "epilogue": "Epilogue"}
ACTS = ("Prologue", "Act 1", "Act 2", "Act 3", "Act 4", "Act 5", "Epilogue", "Other")  # the quest's own MotherDB field


def clock(day, ms, mph):
    """Stored day (0-based) and milliseconds into it -> (day number, "HH:MM"). One game hour lasts mph real minutes."""
    if not mph: return day + 1, None
    ms = ms or 0
    return day + 1, f"{ms // (mph * 60000):02}:{ms % (mph * 60000) // (mph * 1000):02}"


def mph_of(save):
    return next((v for v in (m["ifo"].root.get("Mod_MinPerHour") for m in save["modules"] if m["ifo"]) if v), None)


def title_of(it, db):
    t = it.get("TemplateResRef") or ""
    return loc(it.get("LocalizedName")) or (db["items"].get(t) or {}).get("name") or pretty(t)


def item_row(it, db):
    t = it.get("TemplateResRef") or ""
    name = title_of(it, db)
    effects = [pretty(a.get("RnAbName") or "") for k in ("WpnAbilitySelf", "WpnAbilityOpp", "ItemAbilities", "GreaseAbilities") for a in it.get(k) or []]
    base = str(it.get("BaseItem"))
    market = db["marketcat"].get(str(it.get("MarketCat")))
    return {"name": name, "template": t, "kind": label(db["baseitems"].get(base, base)), "market": label(market) if market else "",
            "count": it.get("StackSize") or 1, "quest": bool(it.get("QuestItem")),
            "cost": it.get("CustomCost") or 0, "effects": effects}


def hero_of(save, db):
    h = save["hero"].root
    g = h.get
    areas = {}
    for m in save["modules"]:
        if m["ifo"]:
            for a in m["ifo"].root.get("Mod_Area_list") or []: areas[a.get("ObjectId")] = a.get("Area_Name")
    spells = {}
    for sp in g("KnownList0") or []:
        info = db["spells"].get(str(sp.get("Spell")))
        if info: spells[info["sign"]] = max(spells.get(info["sign"], -1), info["level"])
        else: spells["Spell " + str(sp.get("Spell"))] = 0
    active = db["spells"].get(str(g("ActiveSpellID")))
    inv = [item_row(i, db) for i in g("ItemList") or []]
    eq = [item_row(i, db) | {"slot": i.get("WeaponSlot")} for i in g("Equip_ItemList") or []]
    kills = Counter((x.get("OppTag") or "").split(";")[0] for x in g("KillList") or [])
    styles = []
    for st in g("StyleList") or []:
        feats = sum(len(v) for n, t, v in st.fields if t == 15)
        names = [f.get("StyleAttackName") for n, t, v in st.fields if t == 15 for f in v if f.get("StyleAttackName")]
        styles.append({"id": st.get("StyleID"), "weapon": st.get("StyleWeaponType"), "attacks": feats, "names": names})
    recipes = []
    for r in g("AlchKnowledge") or []:
        name = r.get("AlchRecipName") or ""
        ing = {k: r.get(k) for k in ("Vitriol", "Rebis", "Aether", "Quebrith", "Hydragenum", "Vermilion", "Albedo", "Nigredo", "Rubedo") if r.get(k)}
        recipes.append({"name": (db["items"].get(name) or {}).get("name") or pretty(name), "template": name, "base": r.get("AlchBaseType"), "ingredients": ing})
    books = [(db["items"].get(t) or {}).get("name") or pretty(t) for t in (x.get("READBOOK_tmpl") for x in g("READBOOK_lst") or [])]
    ab = [(x.get("RnAbName"), x.get("RnAbStk") or 0) for x in g("CharAbilities") or []]
    day, time = clock(g("RegDay") or 0, g("RegTime"), mph_of(save))
    return {
        "day": day, "time": time, "killList": [pretty((x.get("OppTag") or "").split(";")[0]) for x in g("KillList") or []],
        "dialogs": {d.get("drss_dialogname"): len(d.get("drss_replies") or []) for d in g("drss_dialog") or []},
        "name": loc(g("FirstName")), "level": g("ExpLevel"), "experience": g("Experience"), "gold": g("Gold"),
        "hitPoints": g("CurrentHitPoints"), "endurance": g("CurrentEndurance"), "toxicity": round(g("CurrentToxicity") or 0, 1), "toxicityCap": g("CurrentToxinCap"),
        "talentPoints": {"bronze": g("TalentBronze"), "silver": g("TalentSilver"), "gold": g("TalentGold"), "questBronze": g("QTalentBronze"), "questSilver": g("QTalentSilver"), "questGold": g("QTalentGold")},
        "advancementPoints": g("AdvPointsRemain"),
        "position": [round(g("XPosition") or 0), round(g("YPosition") or 0), round(g("ZPosition") or 0)],
        "areaTag": areas.get(g("AreaId")),
        "signs": dict(sorted(spells.items())), "activeSign": active["sign"] if active else None,
        "abilities": [{"name": pretty(n), "stack": s} for n, s in ab], "styles": styles,
        "books": sorted(books), "identified": sorted((db["items"].get(t) or {}).get("name") or pretty(t) for t in (x.get("AlchSubstance") for x in g("AlchIdent") or [])),
        "recipes": recipes, "kills": {"total": sum(kills.values()), "byKind": srt({pretty(k): v for k, v in kills.items()})},
        "inventory": inv, "equipment": eq, "reputationEntries": len(g("PersonalRepList") or []),
        "trackedQuest": g("DiaryTrackedQues") or None, "trackedPhase": g("DiaryTrackedPhas") or None,
    }


def state_of(p):
    return "done" if p.get("Completed") else "failed" if p.get("Failed") else "open"


def steps_of(phases):
    return [{"name": p.get("Name"), "state": state_of(p), "optional": bool(p.get("Optional")), "steps": steps_of(p.get("Phases") or [])}
            for p in phases if p.get("Name")]


def unmet(phase):
    """Names of the conditions the phase still waits for (the Type numbers are unknown)."""
    return [x.get("P1") for c in phase.get("Conditions") or [] for x in c.get("Parameters") or [] if x.get("P1") and not x.get("MarkedAsTrue")] if phase else []


def quests_of(save):
    out = []
    for q in save["quests"]:
        r = q["gff"].root
        mp = (r.get("MainPhase") or [None])[0]
        if mp is None: continue
        phases = mp.get("Phases") or []
        cur = mp.get("CurrPhase")
        cp = phases[cur] if isinstance(cur, int) and 0 <= cur < len(phases) else None
        began, done, failed = bool(mp.get("QuestBegan")), bool(mp.get("Completed")), bool(mp.get("Failed"))
        state = "failed" if failed else "completed" if done else "active" if began else "not started"
        desc = loc(mp.get("LocDescription")) if state == "active" else loc(mp.get("FailedLocDesc")) if state == "failed" else ""
        out.append({
            "id": q["id"], "act": ACT_OF.get(r.get("MotherDB"), "Other"), "title": loc(r.get("QuestLocName")) or loc(mp.get("LocName")) or pretty(q["id"]),
            "state": state, "primary": bool(r.get("Primary")), "phases": len(phases), "phasesDone": sum(1 for p in phases if p.get("Completed")),
            "phase": (loc(cp.get("LocPhaseName")) if cp else "") or None, "hint": (loc(cp.get("LocShortDescript")) if cp else "") or None,
            "desc": desc or None, "unmet": unmet(mp) + unmet(cp) if state == "active" else [], "steps": steps_of(phases),
        })
    out.sort(key=lambda q: q["id"])
    return out


def journal_of(save, journal):
    """Journal entries with the in-game clock they were written at: EntryCD is the game day, EntryTOD the milliseconds into it."""
    mph = mph_of(save)
    out = []
    for j in journal:
        cat, sep, key = (j.get("Entry") or "").partition(":")
        day, time = clock(j.get("EntryCD") or 0, j.get("EntryTOD"), mph)
        out.append({"day": day, "time": time, "category": label(cat) if sep else "Other", "entry": key if sep else cat, "read": bool(j.get("EntryRead"))})
    return out


def stores_of(smm, db):
    """Merchants and the storage chests innkeepers keep (IsStorage)."""
    return [{"tag": (s.get("Tag") or "").split(";")[0], "storage": bool(s.get("IsStorage")),
             "lastUsed": next((v.get("Value") + 1 for v in s.get("VarTable") or [] if v.get("Name") == "iLastDayUsed"), None),
             "items": [{"name": r["name"], "count": r["count"]} for r in (item_row(i, db) for i in s.get("ItemList") or [])]}
            for s in (smm.get("StoreList") or [] if smm else [])]


def last_seen(ifo):
    """The module's frozen copy of Geralt: the last time he was in it."""
    r = ifo.root
    p = (r.get("Mod_PlayerList") or [None])[0]
    if p is None: return None
    day, time = clock(p.get("RegDay") or 0, p.get("RegTime"), r.get("Mod_MinPerHour"))
    areas = {a.get("ObjectId"): a.get("Area_Name") for a in r.get("Mod_Area_list") or []}
    return {"day": day, "time": time, "experience": p.get("Experience"), "kills": len(p.get("KillList") or []),
            "area": areas.get(p.get("AreaId")), "weather": r.get("Mod_CurrWeather")}


def world_of(save, db):
    mods = []
    for m in save["modules"]:
        areas = []
        for name, a in sorted(m["areas"].items()):
            are, git = a.get("ARE"), a.get("GIT")
            row = {"resref": name, "name": loc(are.root.get("Name")) if are else "", "creatures": 0, "placeables": 0, "doors": 0, "waypoints": 0,
                   "monsters": 0, "monstersKilled": 0, "containerItems": 0, "notes": [], "left": []}
            if git:
                gr = git.root
                row["creatures"] = len(gr.get("Creature List") or [])
                pl = gr.get("Placeable List") or []
                row["placeables"] = len(pl)
                held = [i for p in pl for i in p.get("ItemList") or []]
                row["containerItems"] = sum(i.get("StackSize") or 1 for i in held)
                row["left"] = [f"{title_of(i, db)} ×{i.get('StackSize') or 1}" for i in held + (gr.get("List") or []) if i.get("QuestItem")]
                row["doors"] = len(gr.get("Door List") or [])
                wp = gr.get("WaypointList") or []
                row["waypoints"] = len(wp)
                row["notes"] = [t for t in (loc(w.get("MapNote")) for w in wp if w.get("MapNoteEnabled")) if t]
                mn = gr.get("MonsterNPCs") or []
                row["monsters"] = len(mn)
                row["monstersKilled"] = sum(1 for x in mn if x.get("WasKilled"))
            areas.append(row)
        mods.append({"module": m["name"], "areas": areas, "scripts": m["scripts"], "lastSeen": last_seen(m["ifo"]) if m["ifo"] else None})
    return mods


def census_of(save):
    """How many times each field occurs, per resource type: the record of everything the report does not spell out."""
    groups = {"player": [save["hero"]], "quests": [q["gff"] for q in save["quests"]], "questdb": [save["qdb"]], "mapstate": [save["smm"]],
              "module": [m["ifo"] for m in save["modules"]], "areas": [g for m in save["modules"] for a in m["areas"].values() for g in a.values()]}
    out = {}
    for name, gffs in groups.items():
        c = Counter()
        for g in gffs:
            if g: c.update(g.labels[at] for _, at, _ in struct.iter_unpack("<3I", g.b[g.fo:g.fo + g.fc * 12]))
        out[name] = dict(sorted(c.items()))
    return out


def spawns_of(smm):
    return [{"set": x.get("MonsterNPC"), "template": p.get("Template"), "note": p.get("Identifier") or "", "killed": p.get("NumKilled") or 0,
             "spawned": p.get("SpawnedSoFar") or 0}
            for x in (smm.get("MonsterNPCs") or [] if smm else []) for p in x.get("SpawnPhases") or [] if p.get("NumKilled") or p.get("SpawnedSoFar")]


def summarize(save, db):
    h, a = save["header"], save["audit"]
    smm = save["smm"].root if save["smm"] else None
    qdb = save["qdb"].root if save["qdb"] else None
    qs = quests_of(save)
    states = Counter(q["state"] for q in qs)
    by_act = {act: Counter(q["state"] for q in qs if q["act"] == act) for act in ACTS}
    mnum = re.match(r"(\d+)", save["saveName"])
    variables = {}
    for m in save["modules"]:
        if m["ifo"]:
            for v in m["ifo"].root.get("VarTable") or []: variables[v.get("Name")] = v.get("Value")
    for v in save["hero"].root.get("VarTable") or []: variables[v.get("Name")] = v.get("Value")
    unread = [x.get("UnReadQName") for x in (qdb.get("JournalQ") or [])] if qdb else []
    journal = qdb.get("Journal") or [] if qdb else []
    hero = hero_of(save, db)
    return {
        "meta": {"day": hero["day"], "time": hero["time"], "saveName": save["saveName"], "slot": int(mnum.group(1)) if mnum else None, "area": h["area"], "title": h["title"],
                 "files": len(save["files"]), "modules": [m["name"] for m in save["modules"]], "bytes": a["fileBytes"],
                 "difficulty": smm.get("GameDiffSetting") if smm else None, "startingModule": smm.get("StartingMod") if smm else None,
                 "note": save["note"].strip()},
        "integrity": {"files": len(save["files"]), "gffResources": a["gffs"], "undecodedBytes": a["gapBytes"] + a["erfGap"] + a["headerUndecoded"],
                      "unreferencedBytes": a["gffUnreferenced"]},
        "hero": hero,
        "quests": {"total": len(qs), "states": dict(sorted(states.items())), "byAct": {k: dict(sorted(v.items())) for k, v in by_act.items() if v},
                   "list": qs, "journalEntries": len(journal), "journalRead": sum(1 for j in journal if j.get("EntryRead")), "unreadQuests": sorted(unread),
                   "journal": journal_of(save, journal)},
        "story": {"phases": [str(x) for x in qdb.all("StoryPhase")] if qdb else [],
                  "npcList": [{"npc": x.get("StoryNPC"), "phase": x.get("StoryPhase"), "previous": x.get("PrevStoryPhase"), "state": x.get("FSMState")}
                              for x in (smm.get("StoryNPC_list") or [] if smm else [])],
                  "flags": {x.get("DlgFlagName"): x.get("DlgFlagValue") for x in (smm.get("DlgFlagList") or [] if smm else [])},
                  "spawns": spawns_of(smm), "modulesVisited": [x.get("Mod_Name") for x in (smm.get("Meta_Mod_list") or [])] if smm else [],
                  "mapRegions": len(smm.get("MapWorldRegions") or []) if smm else 0, "stores": stores_of(smm, db)},
        "variables": {"total": len(variables), "all": dict(sorted((k, v) for k, v in variables.items() if k and isinstance(v, (int, float, str)))),
                      "monologues": sum(1 for k in variables if k and k.startswith("bMonologue")), "cutscenes": sum(1 for k in variables if k and "played" in k.lower())},
        "world": world_of(save, db),
        "census": census_of(save),
    }
