"""summary -> Markdown. Bold-label bullets and tables, no emoji, no em dashes."""
from pathlib import Path

from . import about, chalice, weapons, world

# Save byte -> origin, numbered in the order of the game's creation menu (menu.msgbnd ids 402401 up). Only id 3 is checked against a save
# (level 10 with 12/11/15/9/6/7), so only it is named. ponytail: add the rest from CharaInitParam or a save of each origin.
ORIGINS = {3: "Violent Past"}



def _label(s: dict) -> str:
    n = s.get("name") or f"unnamed {s['kind']} {s['id']}"
    if s["kind"] == "weapon":
        n += (f" +{s['level']}" if s["level"] else "") + (f" ({s['imprint']})" if s["imprint"] else "")
    return n


def _slots(s: dict) -> str:
    """Open gem slots of a weapon or armor piece, as 'Radial (empty), Circle (Physical ATK UP +1.1%)'."""
    gem = {g["handle"]: g for g in _GEMS}
    out = []
    for sl in s.get("gemSlots", []):
        if sl["shape"] == "Closed":
            continue
        g = gem.get(sl["gem"])
        out.append(f"{sl['shape']} ({', '.join(e['text'] or str(e['id']) for e in g['effects']) if g else 'empty'})")
    return ", ".join(out)


_GEMS: list = []


def _section(title: str, grp: dict) -> list[str]:
    total = sum(len(v) for k, v in grp.items() if k != "gems")
    gems = len(grp["gems"])
    out = [f"### {title} ({total} entries" + (f", {gems} gems and runes" if gems else "") + ")", ""]
    if not total:
        return out + ["Empty.", ""]
    out += ["| Kind | Name | Amount | Gem slots |", "|---|---|---|---|"]
    for kind in ("weapons", "armor", "goods", "other"):
        out += [f"| {kind[:-1] if kind.endswith('s') else kind} | {_label(s)} | {s['amount']} | {_slots(s)} |" for s in grp[kind]]
    return out + [""]


_NOISE = ("state saved", "action removed", "first activation", "message", "inspected")


def _world(w: dict | None) -> list[str]:
    """Gates, NPC steps, cutscenes and key events. Names are the game's own script event names (db_bb/world.json), not claims about the world."""
    if not w:
        return []
    g = w["gates"]
    out = ["", f"### Gates, doors and shortcuts ({g['open']} of {g['total']} gate flags set)", "",
           "_A gate flag is set by the script event that owns a door, lever, elevator or ladder; names are the game's event names, and one event can also set bookkeeping flags._", "",
           "| Area | Set | Events with a flag set |", "|---|---|---|"]
    for a in g["byArea"]:
        if a["open"]:
            ev = [e for e in a["events"] if not any(n in e.lower() for n in _NOISE) and not e.startswith("event ")]
            out.append(f"| {a['label']} | {a['open']} of {a['total']} | {'; '.join(ev[:6]) + (' ...' if len(ev) > 6 else '') if ev else ''} |")
    rest = [a["label"] for a in g["byArea"] if not a["open"]]
    out += ["", "No gate flag set yet in: " + "; ".join(rest) + "." if rest else "Every area has a gate flag set."]
    n = w["npc"]
    out += ["", f"### NPC quest steps ({n['flagsSet']} of {n['flagsTotal']} NPC flags set)", ""]
    out += [f"- **{b['name']}:** " + (", ".join(b["states"]) if b["states"] else "no state flag set") for b in n["blocks"]]
    out += ["", "_Only the four NPCs whose state block the engine notes name are listed; the other NPC flags are counted, not named._"]
    c = w["cutscenes"]
    out += ["", f"### Cutscenes and story events ({c['flagsSet']} of {c['total']} cutscene flags set; {w['keyEvents']['set']} of {w['keyEvents']['total']} key-event flags set)", ""]
    out += [f"- {x}" for x in c["seen"]] or ["None."]
    return out


def _pickups(s: dict) -> list[str]:
    """Item pickups found against every pickup flag in the game's item lots, with what is still missing in the maps you have been to."""
    p = s.get("pickups")
    if not p:
        return []
    out = ["", f"### Item pickups ({p['found']} of {p['total']} found)", "", "| Area | Found | Of |", "|---|---|---|"]
    out += [f"| {a['label']} | {a['found']} | {a['total']} |" for a in p["areas"]]
    seen = [a for a in p["areas"] if a["found"] and a["missed"]]
    if seen:
        out += ["", "#### Not picked up yet, in areas you have been to", ""]
        out += [f"- **{a['label']}:** " + ", ".join(sorted(a["missed"])) for a in seen]
    return out


def _chalice(s: dict) -> list[str]:
    """Chalice dungeon progress: the loaded dungeon by name where its layout is fixed, flag counts, and the chalices held."""
    c = s.get("chalice")
    if c is None:
        return []
    held = sorted({g["name"] for grp in (s["inventory"], s["storage"], s["keyItems"]) for g in grp["goods"] if "Chalice" in (g.get("name") or "")})
    out = ["", f"### Chalice dungeons ({c['flagsSet']} event flags set in the chalice slot)", "",
           "_The flags belong to the dungeon loaded in the slot and are rebuilt when another chalice is used. Treasures and layer bosses are named from the game's own files for the fixed dungeons._", ""]
    for sl in c["slots"]:
        t = sl["byType"]
        out.append(f"- **Slot m{sl['area']}:** {sl['flagsSet']} flags (events {t['type1']}, item pickups {t['type5']}, type 6 {t['type6']}, type 7 {t['type7']})")
        out.append(f"- **Dungeon lamps lit (slot m{sl['area']}):** " + (", ".join(sl["layers"]) if sl["layers"] else "none"))
        out += chalice.lines(sl)
    if not c["slots"]:
        out.append("No chalice dungeon entered yet: no chalice flag is set.")
    out.append("- **Chalices held:** " + (", ".join(held) if held else "none"))
    out += chalice.guide(held, skip={sl["dungeon"]["chalice"] for sl in c["slots"] if sl["dungeon"]})
    return out


def render(s: dict, meta=None) -> str:
    out = [f"# Bloodborne save: {s['file']}", ""]
    if s["empty"]:
        return "\n".join(out + ["No character in this slot.", ""])
    c, h = s["character"], s["header"]
    out += [
        f"- **Character:** {c['name']}",
        f"- **Origin:** {ORIGINS[c['origin']]}" if c["origin"] in ORIGINS else f"- **Origin (id):** {c['origin']}",
        f"- **Gender (id):** {c['gender']}",
        f"- **Voice (id):** {c['voice']}",
        f"- **Loaded map:** {place} (id {h['loadedMap']})" if (place := world.map_name(h["loadedMap"])) else f"- **Loaded map (id):** {h['loadedMap']}",
        f"- **Level:** {c['level']}" + ("" if c["level"] == c["levelFromStats"] else f" (the stats add up to level {c['levelFromStats']}: check this save)"),
        f"- **Play time:** {h['playtime']}",
        f"- **Deaths:** {c['deaths']}",
        f"- **New Game cycle:** " + (f"NG+{c['newGameCycle']}" if c["newGameCycle"] else "NG (first playthrough)"),
        f"- **Blood Echoes:** {c['bloodEchoes']:,}",
        f"- **Insight:** {c['insight']}",
        f"- **Health:** {c['health']['current']} of {c['health']['base']} (with buffs {c['health']['withBuffs']})",
        f"- **Stamina:** {c['stamina']['current']} of {c['stamina']['base']} (with buffs {c['stamina']['withBuffs']})",
        "",
        "### Attributes",
        "",
        "| " + " | ".join(k.title() for k in c["stats"]) + " |",
        "|" + "---|" * len(c["stats"]),
        "| " + " | ".join(str(v) for v in c["stats"].values()) + " |",
    ]
    _GEMS[:] = s["gems"]
    eq = s["equipped"]
    out += ["", "### Worn", "", "- **Weapon slots (stored order):** " + ", ".join(x or "empty" for x in eq["weapons"]), "- **Armor (head, chest, arms, legs):** " + ", ".join(x or "empty" for x in eq["armor"]), ""]
    out += [f"### Blood gems and runes ({len(s['gems'])})", ""]
    if s["gems"]:
        out += ["| Type | Shape | Effects | Fitted to |", "|---|---|---|---|"]
        out += [f"| {g['type']} | {g['shape'] or 'category ' + str(g['category'])} | {'; '.join(e['text'] or str(e['id']) for e in g['effects'])} | {g['fittedTo'] or 'not fitted'} |" for g in s["gems"]]
    else:
        out += ["None."]
    ln = s["lanterns"]
    out += ["", f"### Lanterns lit ({len(ln['lit'])} of {ln['known']} known)", ""]
    out += [f"- {n}" for n in ln["lit"]] or ["None lit." if ln["known"] else "The lamp table is not installed here (db_bb/lamps.json)."]
    b = s["bosses"]
    out += ["", f"### Bosses defeated ({len(b['defeated'])} of {b['tracked']} tracked)", ""]
    out += [f"- {n}" for n in b["defeated"]] or ["None yet."]
    out += _world(s.get("world"))
    out += _chalice(s)
    out += _pickups(s)
    out += weapons.lines(s)
    out += [""] + _section("Inventory", s["inventory"]) + _section("Storage", s["storage"]) + _section("Key items", s["keyItems"])
    i = s["integrity"]
    out += [f"- **Decoded:** {i['decodedBytes']:,} of {i['fileBytes']:,} bytes. {i['note']}.", ""]
    out += about.block(["- **Game:** Bloodborne", "- **Character slots read:** 1", f"- **Save file:** {Path(s['file']).name} ({i['fileBytes']:,} bytes)", *about.where(s["file"])], meta)
    return "\n".join(out)
