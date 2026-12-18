"""Many summaries -> one history. A straight playthrough only ever adds: a stat that drops, or play time that goes back, is reported."""
import hashlib
import re
from datetime import datetime
from pathlib import Path

from . import about, chalice, pickups, world
from .bb import STATS, summarize
from .container import BloodborneError
from .render import render

SLOT = re.compile(r"^userdata000\d$")
SNAP = re.compile(r"BB_(\d{4}-\d{2}-\d{2})_(\d{2})-(\d{2})-(\d{2})")
BBPORT = re.compile(r"savedata-backups/(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})")


def stamp(path: Path) -> datetime:
    """Snapshot folders carry their time (BB_2026-11-24_12-45-04, or bbport's 20261122-114824); anything else uses the mtime."""
    m = SNAP.search(str(path))
    if m:
        return datetime.fromisoformat(f"{m.group(1)}T{m.group(2)}:{m.group(3)}:{m.group(4)}")
    m = BBPORT.search(str(path))
    if m:
        return datetime(*map(int, m.groups()))
    return datetime.fromtimestamp(path.stat().st_mtime)


def collect(paths) -> list[Path]:
    found = []
    for p in map(Path, paths):
        found += sorted(f for f in p.rglob("userdata000*") if SLOT.match(f.name)) if p.is_dir() else [p]
    return found


def _label(x: dict) -> str:
    return f"{x['name'] or x['id']}" + (f" +{x['level']}" if x["kind"] == "weapon" and x["level"] else "")


def _gear(s: dict) -> set[str]:
    return {_label(x) for grp in ("inventory", "storage") for k in ("weapons", "armor") for x in s[grp][k]}


def _amounts(s: dict) -> dict[str, int]:
    """Every goods item by name with its total amount over inventory, storage and key items."""
    out: dict[str, int] = {}
    for g in ("inventory", "storage", "keyItems"):
        for x in s[g]["goods"]:
            k = x["name"] or str(x["id"])
            out[k] = out.get(k, 0) + x["amount"]
    return out


def _gem_text(g: dict) -> str:
    return f"{g['shape'] or 'category ' + str(g['category'])} {g['type']}: " + "; ".join(e["text"] or str(e["id"]) for e in g["effects"])


def hms(ms: int) -> str:
    return f"{ms // 3600000}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}"


def _gained(now: list[str], before: list[str]) -> list[str]:
    """now minus before as a multiset, order kept: two identical gems are two gems."""
    left = list(before)
    out = []
    for x in now:
        if x in left:
            left.remove(x)
        else:
            out.append(x)
    return out


def _step(a: dict, b: dict) -> dict:
    """What changed from snapshot a to snapshot b (both rows carrying their private _s summary)."""
    sa, sb = a["_s"], b["_s"]
    ga, gb = _gear(sa), _gear(sb)
    ma, mb = _amounts(sa), _amounts(sb)
    names = sorted(set(ma) | set(mb))
    stats = {k: b["stats"][k] - a["stats"][k] for k in STATS if b["stats"][k] != a["stats"][k]}
    gems_a = [_gem_text(g) for g in sa["gems"]]
    return {
        "time": b["time"],
        "playMs": b["playtimeMs"] - a["playtimeMs"],
        "level": [a["level"], b["level"]],
        "echoes": [a["bloodEchoes"], b["bloodEchoes"]],
        "insight": [a["insight"], b["insight"]],
        "deaths": b["deaths"] - a["deaths"],
        "stats": stats,
        "bossesDefeated": [x for x in b["bosses"] if x not in a["bosses"]],
        "gear": {"gained": sorted(gb - ga), "lost": sorted(ga - gb)},
        "goods": {"new": [f"{n} x{mb[n]}" for n in names if n not in ma], "gone": [n for n in names if n not in mb],
                  "changed": [f"{n} {ma[n]} to {mb[n]}" for n in names if n in ma and n in mb and ma[n] != mb[n]]},
        "gems": _gained([_gem_text(g) for g in sb["gems"]], gems_a),      # by content: a gem's handle changes between saves
        "lampsLit": [x for x in sb["lanterns"]["lit"] if x not in sa["lanterns"]["lit"]],
        "world": world.delta(sa.get("world"), sb.get("world")),
        "chalice": chalice.delta(sa.get("chalice"), sb.get("chalice")),
        "chaliceTaken": chalice.taken(sa.get("chalice"), sb.get("chalice")),
        "pickups": pickups.taken(sa.get("pickups"), sb.get("pickups")),
        "restored": b["playtimeMs"] < a["playtimeMs"],
    }


def _progress_in(a: dict, b: dict) -> bool:
    """True when snapshot b still contains everything snapshot a had: event flags never clear, play time and deaths only grow."""
    return (b["playtimeMs"] >= a["playtimeMs"] and b["deaths"] >= a["deaths"]
            and all(x in b["bosses"] for x in a["bosses"]) and all(x in b["_s"]["lanterns"]["lit"] for x in a["_s"]["lanterns"]["lit"]))


def _branches(rows: list[dict]) -> list[dict]:
    """Runs of snapshots. A snapshot's parent is the latest earlier one whose progress it still contains; reloading an older save forks the run."""
    parent = []
    for i, r in enumerate(rows):
        parent.append(next((j for j in range(i - 1, -1, -1) if _progress_in(rows[j], r)), None))
    kids = [parent.count(i) for i in range(len(rows))]
    run_of, runs = [], []
    for i, p in enumerate(parent):
        if p is None or kids[p] != 1:
            runs.append({"parent": None if p is None else run_of[p], "members": [i]})
            run_of.append(len(runs) - 1)
        else:
            runs[run_of[p]]["members"].append(i)
            run_of.append(run_of[p])
    out = []
    for n, r in enumerate(runs):
        a, z = rows[r["members"][0]], rows[r["members"][-1]]
        out.append({"id": n, "parent": r["parent"], "first": a["time"], "last": z["time"], "snapshots": len(r["members"]),
                    "playFrom": a["playtime"], "playTo": z["playtime"], "levelFrom": a["level"], "levelTo": z["level"],
                    "bosses": len(z["bosses"]), "lamps": len(z["_s"]["lanterns"]["lit"])})
    return out


def history(paths) -> dict:
    rows, skipped, empty, seen = [], [], 0, {}
    for f in sorted(collect(paths), key=stamp):
        try:
            s = summarize(f)
        except BloodborneError as e:
            skipped.append((str(f), str(e)))
            continue
        if s["empty"]:
            empty += 1
            continue
        digest = hashlib.sha1(f.read_bytes()).hexdigest()
        if digest in seen:   # the same save kept twice (BB-Save and bbport both back it up): shown once
            seen[digest]["copies"] += 1
            continue
        seen[digest] = {"time": stamp(f).isoformat(timespec="seconds"), "path": str(f), "copies": 1, "playtimeMs": s["header"]["playtimeMs"],
                        "playtime": s["header"]["playtime"], **s["character"], "bosses": s["bosses"]["defeated"], "lamps": len(s["lanterns"]["lit"]),
                        "gates": (s.get("world") or {}).get("gates", {}).get("open", 0), "npcFlags": (s.get("world") or {}).get("npc", {}).get("flagsSet", 0),
                        "chalice": (s.get("chalice") or {}).get("flagsSet", 0), "pickups": (s.get("pickups") or {}).get("found", 0), "kills": chalice.kills(s.get("chalice")), "_s": s}
        rows.append(seen[digest])
    rows.sort(key=lambda r: (r["time"], r["playtimeMs"]))
    notes, steps = [], []
    for a, b in zip(rows, rows[1:]):
        for k in STATS:
            if b["stats"][k] < a["stats"][k]:
                notes.append(f"{b['time']}: {k} dropped from {a['stats'][k]} to {b['stats'][k]} (a respec, or a different character)")
        if b["name"] != a["name"]:
            notes.append(f"{b['time']}: the name changed from {a['name']} to {b['name']}")
        if b["playtimeMs"] < a["playtimeMs"]:
            notes.append(f"{b['time']}: play time went back from {a['playtime']} to {b['playtime']}, so an older save was restored")
        if b["deaths"] < a["deaths"]:
            notes.append(f"{b['time']}: deaths went back from {a['deaths']} to {b['deaths']} (an older save was restored)")
        gone = [x for x in a["bosses"] if x not in b["bosses"]]
        if gone:
            notes.append(f"{b['time']}: {', '.join(gone)} no longer defeated (an older save was restored)")
    steps = [_step(a, b) for a, b in zip(rows, rows[1:])]
    branches = _branches(rows)
    first_seen: dict[str, str] = {}
    for r in rows:
        for x in r["bosses"]:
            first_seen.setdefault(x, r["time"])
    lamp_seen: dict[str, str] = {}
    for r in rows:
        for x in r["_s"]["lanterns"]["lit"]:
            lamp_seen.setdefault(x, r["time"])
    chalice_seen = [{"time": b["time"], "flagsSet": b["chalice"], "added": b["chalice"] - a["chalice"]} for a, b in zip(rows, rows[1:]) if b["chalice"] > a["chalice"]]
    kill_seen: dict[tuple, dict] = {}
    for r in rows:
        for k in r["kills"]:
            kill_seen.setdefault((k["label"], k["layer"]), {**k, "firstSeenDefeated": r["time"]})
    latest = rows[-1]["_s"] if rows else None
    for r in rows:
        r.pop("_s")
        r.pop("kills")
    return {"snapshots": rows, "emptySlots": empty, "branches": branches, "skipped": skipped, "notes": notes, "changes": steps,
            "bossTimeline": [{"boss": b, "firstSeenDefeated": t} for b, t in first_seen.items()],
            "lampTimeline": [{"lamp": n, "firstSeenLit": t} for n, t in lamp_seen.items()], "chaliceTimeline": chalice_seen, "chaliceKills": list(kill_seen.values()), "latest": latest}


def _signed(n: int) -> str:
    return f"+{n:,}" if n >= 0 else f"-{-n:,}"


def _step_lines(c: dict) -> list[str]:
    out, play = [], c["playMs"]
    if c["restored"]:
        out.append("- **An older save was restored here**: play time went back, so the numbers below are against the snapshot before it.")
    if c["level"][0] != c["level"][1]:
        out.append(f"- Level {c['level'][0]} to {c['level'][1]} ({_signed(c['level'][1] - c['level'][0])})")
    if c["stats"]:
        out.append("- Stats: " + ", ".join(f"{k} {_signed(v)}" for k, v in c["stats"].items()))
    if c["echoes"][0] != c["echoes"][1]:
        out.append(f"- Blood Echoes {c['echoes'][0]:,} to {c['echoes'][1]:,}")
    if c["insight"][0] != c["insight"][1]:
        out.append(f"- Insight {c['insight'][0]} to {c['insight'][1]}")
    if c["deaths"]:
        out.append(f"- Deaths {_signed(c['deaths'])}")
    if c["bossesDefeated"]:
        out.append("- Defeated: " + ", ".join(c["bossesDefeated"]))
    g = c["gear"]
    if g["gained"]:
        out.append("- New gear: " + ", ".join(g["gained"]))
    if g["lost"]:
        out.append("- Gear gone: " + ", ".join(g["lost"]))
    gd = c["goods"]
    if gd["new"]:
        out.append("- New items: " + ", ".join(gd["new"]))
    if gd["gone"]:
        out.append("- Used up or gone: " + ", ".join(gd["gone"]))
    if gd["changed"]:
        out.append("- Amounts: " + ", ".join(gd["changed"]))
    if c["gems"]:
        out.append("- New blood gems and runes: " + "; ".join(c["gems"]))
    if c["lampsLit"]:
        out.append("- Lamps lit: " + ", ".join(c["lampsLit"]))
    wd = c["world"]
    if wd["gates"]:
        out.append("- Gate flags opened: " + ", ".join(f"{k} +{v}" for k, v in wd["gates"].items()))
    if wd["npc"]:
        out.append("- NPC states: " + ", ".join(wd["npc"]))
    if wd["cutscenes"]:
        out.append("- Cutscenes seen: " + ", ".join(wd["cutscenes"]))
    if c["chalice"]:
        out.append(f"- Chalice dungeon flags {_signed(c['chalice'])}")
    if c["chaliceTaken"]:
        out.append("- Dungeon treasures taken: " + ", ".join(c["chaliceTaken"]))
    if c["pickups"]:
        out.append("- Item pickups taken: " + ", ".join(c["pickups"]))
    return out or ["- No change in the tracked values."]


def _key(r: dict) -> tuple:
    """What counts as movement between two snapshots (play time and echoes swing with every death, so only echoes-neutral values count)."""
    return (r["level"], r["deaths"], r["insight"], tuple(r["stats"][k] for k in STATS), len(r["bosses"]), r["lamps"], r["gates"], r["npcFlags"], r["chalice"], r["pickups"])


def _mermaid(br: list[dict]) -> list[str]:
    out = ["```mermaid", "flowchart TD"]
    for b in br:
        span = b["playFrom"] if b["snapshots"] == 1 else f"{b['playFrom']} to {b['playTo']}"
        lv = f"lv{b['levelFrom']}" if b["levelFrom"] == b["levelTo"] else f"lv{b['levelFrom']} to lv{b['levelTo']}"
        out.append(f'  n{b["id"]}["{span}<br/>{b["snapshots"]} snapshot{"" if b["snapshots"] == 1 else "s"} · {lv}<br/>{b["bosses"]} bosses · {b["lamps"]} lamps"]')
    out += [f"  n{b['parent']} --> n{b['id']}" for b in br if b["parent"] is not None]
    return out + ["```"]


def _tenths(ms: int) -> str:
    t = (ms * 10 + 1_800_000) // 3_600_000   # hours to one decimal, half up, in integers so the browser port rounds the same way
    return f"{t // 10}.{t % 10}"


def _charts(pts: list[dict]) -> list[str]:
    """Two Mermaid line charts over the collapsed snapshot rows: level, and bosses and lamps, against play time in hours."""
    if len(pts) < 2:
        return ["_Not enough snapshots to draw a chart._"]
    x = ", ".join(_tenths(r["playtimeMs"]) for r in pts)
    top = lambda vals: (max(vals) // 10 + 1) * 10   # noqa: E731
    lv, bo, lp = [r["level"] for r in pts], [len(r["bosses"]) for r in pts], [r["lamps"] for r in pts]
    return ["```mermaid", "xychart-beta", '    title "Level by play time (hours)"', f"    x-axis [{x}]", f'    y-axis "Level" 0 --> {top(lv)}',
            f"    line [{', '.join(map(str, lv))}]", "```", "",
            "```mermaid", "xychart-beta", '    title "Bosses defeated and lamps lit by play time (hours)"', f"    x-axis [{x}]",
            f'    y-axis "Count" 0 --> {top(bo + lp)}', f"    line [{', '.join(map(str, bo))}]", f"    line [{', '.join(map(str, lp))}]", "```"]


def _kill_lines(h: dict) -> list[str]:
    """Chalice layer bosses any snapshot shows as defeated ."""
    out = ["", "## Chalice bosses seen defeated", "",
           "_A chalice dungeon keeps its boss flags only while it is loaded in an altar slot, so a kill shows here only when a snapshot was taken with that dungeon loaded. Glyph dungeons are named from the community catalogue when it knows the glyph; the boss flags are assumed to work as in the fixed dungeons._", ""]
    out += [f"- {k['label']}, layer {k['layer']}: {k['boss'] or 'boss name not known'} (first seen defeated in the snapshot of {k['firstSeenDefeated']})" for k in h["chaliceKills"]]
    return out if h["chaliceKills"] else out + ["No chalice boss shows as defeated in any snapshot."]


def render_history(h: dict, meta=None) -> str:
    rows = h["snapshots"]
    out = ["# Bloodborne: Combined Playthrough Timeline", ""]
    if not rows:
        return "\n".join(out + ["No saves with a character were found.", ""])
    first, last = rows[0], rows[-1]
    s = h["latest"]
    eq = s["equipped"]
    out += [f"_Reconstructed from {len(rows)} distinct saves ({sum(r['copies'] - 1 for r in rows)} identical copies folded in), {first['time']} to {last['time']}. "
            "Every value comes from the save files; lamp and boss rows are event flags, which never clear._", "",
            f"_Span: {first['playtime']} (lv{first['level']}) to {last['playtime']} (lv{last['level']}). Final: {len(last['bosses'])} of {s['bosses']['tracked']} bosses, "
            f"{len(s['lanterns']['lit'])} of {s['lanterns']['known']} lamps._", "", "---", "",
            f"# Part 1: Current State (newest save: {last['playtime']}, lv{last['level']})", ""]
    full = render(s).split("\n")
    out += [("#" + ln if ln.startswith("#") else ln) for ln in full[2:]]
    out += ["", "# Part 2: Timeline", "", "## Branches", "",
            "_Saves sorted by play time look like one line, but reloading an older save and playing on forks the run. A snapshot's parent is the latest earlier one "
            "whose progress it still contains (play time, deaths, bosses and lamps never go down)._", ""]
    forks = sum(1 for b in h["branches"] if b["parent"] is not None)
    out += [f"_{forks} fork{'' if forks == 1 else 's'}._" if forks else "_No forks: one straight line._", ""] + _mermaid(h["branches"])
    out += ["", "## Snapshots", "", "_Runs of consecutive snapshots where nothing tracked moved are collapsed to one row (echoes swing with every death, so they do not count as movement)._", "",
            "| Play time | Time | Lv | Deaths | Echoes | Insight | Vig | End | Str | Skl | Blt | Arc | Bosses | Lamps | Gates | NPC flags |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    i, pts = 0, []
    while i < len(rows):
        j = i
        while j + 1 < len(rows) and _key(rows[j + 1]) == _key(rows[i]):
            j += 1
        r, st = rows[j], rows[j]["stats"]
        when = f"{rows[i]['playtime']} - {r['playtime']} ({j - i + 1} snapshots, no change)" if j > i else r["playtime"]
        out.append(f"| {when} | {r['time']} | {r['level']} | {r['deaths']} | {r['bloodEchoes']:,} | {r['insight']} | " + " | ".join(str(st[k]) for k in STATS) + f" | {len(r['bosses'])} | {r['lamps']} | {r['gates']} | {r['npcFlags']} |")
        pts.append(r)
        i = j + 1
    out += ["", "## Progress charts", ""] + _charts(pts)
    out += ["", "## Checks", ""]
    out += [f"- {n}" for n in h["notes"]] or ["- Stats and play time only grow across the snapshots: a straight line."]
    out += ["", "## Bosses: first appearance", ""]
    out += [f"- {b['boss']}: first seen defeated in the snapshot of {b['firstSeenDefeated']}" for b in h["bossTimeline"]] or ["No boss defeated in any snapshot."]
    out += ["", "## Lamps: first appearance", ""]
    out += [f"- {l['lamp']}: first seen lit in the snapshot of {l['firstSeenLit']}" for l in h["lampTimeline"]] or ["No lamp lit in any snapshot."]
    out += ["", "## Chalice dungeons: flags set per snapshot", ""]
    out += [f"- {c['time']}: {c['flagsSet']} chalice flags set ({_signed(c['added'])})" for c in h["chaliceTimeline"]] or ["No chalice dungeon flag set in any snapshot."]
    out += _kill_lines(h)
    if h["changes"]:
        out += ["", "## Between snapshots", ""]
        for c in h["changes"]:
            out += [f"### {c['time']} ({'+' if c['playMs'] >= 0 else '-'}{hms(abs(c['playMs']))} played since the previous snapshot)", ""] + _step_lines(c) + [""]
    out += [f"- **Empty slots passed over:** {h['emptySlots']}"]
    if h["skipped"]:
        out += ["", f"## Unreadable ({len(h['skipped'])})", ""] + [f"- {Path(p).parent.parent.name}/{Path(p).name}: {why}" for p, why in h["skipped"]]
    newest = rows[-1]["path"] if rows else ""
    out += about.block(["- **Game:** Bloodborne", f"- **Snapshots read:** {len(rows)} distinct, {h['emptySlots']} empty slots passed over", *about.where(newest)], meta)
    return "\n".join(out) + "\n"
