"""A folder of saves -> one history: snapshots in file-time order, a section per in-game day, forks, charts."""
import hashlib
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from . import container, days, tw1
from .errors import WitcherError
from .render import NOTE, appendix, fold, head_of, n, now, people, places, quests, stuff, table

SUFFIX = ".TheWitcherSave"


def when(t):
    """File modified time as UTC text. It orders the saves; the in-game clock cannot order two forks."""
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M")


def order(m):
    return (m["mtime"], m["meta"]["slot"] if m["meta"]["slot"] is not None else -1, m["file"])


def collect(paths, db):
    files = []
    for p in map(Path, paths):
        files += sorted(p.rglob("*" + SUFFIX)) if p.is_dir() else [p]
    snaps, skipped, seen = [], [], set()
    for f in files:
        data = f.read_bytes()
        digest = hashlib.sha256(data).digest()
        if digest in seen:  # the same save copied into a second folder is one save
            continue
        seen.add(digest)
        try:
            m = tw1.summarize(container.read(data), db)
        except WitcherError:
            skipped.append(f.name); continue
        m["file"], m["bytes"], m["mtime"] = f.name, f.stat().st_size, int(f.stat().st_mtime)
        snaps.append(m)
    return snaps, skipped


def progress(m):
    """Everything here only ever grows in a straight playthrough, so a later save contains an earlier one. A quest that goes
    active to completed keeps its 'began' entry; storing the state itself would make every such step look like a fork.
    Abilities are left out on purpose: potion effects are abilities too, and they come and go."""
    h, q = m["hero"], m["quests"]["list"]
    out = {f"began:{x['id']}" for x in q if x["state"] != "not started"}
    out |= {f"{x['state']}:{x['id']}" for x in q if x["state"] in ("completed", "failed")}
    return out | {"book:" + b for b in h["books"]} | {"recipe:" + r["template"] for r in h["recipes"]} | {"seen:" + s for s in h["identified"]}


def signature(m):
    h, q = m["hero"], m["quests"]["states"]
    return (m["meta"]["area"], h["level"], h["experience"], h["gold"], q.get("completed", 0), q.get("active", 0), q.get("failed", 0),
            len(h["abilities"]), len(h["recipes"]), sum(i["count"] for i in h["inventory"]), len(h["books"]))


def parents(snaps):
    prog = [progress(m) for m in snaps]
    return [next((j for j in range(i - 1, -1, -1) if prog[j] <= prog[i]), None) for i in range(len(snaps))]


def branches(snaps):
    par = parents(snaps)
    kids = defaultdict(list)
    for i, p in enumerate(par):
        if p is not None: kids[p].append(i)
    nodes, cur = [], {}
    for i, p in enumerate(par):
        if p is not None and len(kids[p]) == 1 and p in cur: cur[i] = cur[p]; nodes[cur[i]].append(i)
        else: cur[i] = len(nodes); nodes.append([i])
    edges = sorted({(cur[p], cur[i]) for i, p in enumerate(par) if p is not None and cur[p] != cur[i]})
    return nodes, edges


def by_name(f):
    return f[:-len(SUFFIX)] if f.endswith(SUFFIX) else f


def chart(snaps):
    lab = [f"d{m['meta']['day']}" for m in snaps]

    def series(name, vals):
        return ["```mermaid", "xychart-beta", f'  title "{name}"', "  x-axis [" + ", ".join(f'"{x}"' for x in lab) + "]",
                f'  y-axis "{name}" 0 --> {max(vals) or 1}', "  line [" + ", ".join(str(v) for v in vals) + "]", "```", ""]
    return (series("Level", [m["hero"]["level"] for m in snaps]) + series("Gold (orens)", [m["hero"]["gold"] for m in snaps])
            + series("Quests completed", [m["quests"]["states"].get("completed", 0) for m in snaps]) + series("Abilities", [len(m["hero"]["abilities"]) for m in snaps]))


def progress_of(snaps):
    L = ["## Progress", "", "_Saves in time order look like one line, but loading an older save and playing on forks the run. A save's parent is the latest earlier one whose progress (quests, recipes, books, identified substances) it still contains._", ""]
    nodes, edges = branches(snaps)
    L += ["```mermaid", "flowchart TD"]
    for i, ch in enumerate(nodes):
        a, z = snaps[ch[0]], snaps[ch[-1]]
        span = days.span((a["meta"]["day"], z["meta"]["day"]))
        L.append(f'  n{i}["{span}<br/>{len(ch)} save{"s" if len(ch) != 1 else ""} · level {z["hero"]["level"]}<br/>{z["quests"]["states"].get("completed", 0)} quests done"]')
    L += [f"  n{a} --> n{b}" for a, b in edges] + ["```", ""] + chart(snaps)
    rows, prev = [], None
    for m in snaps:
        s = signature(m)
        if s == prev: rows[-1].append(m); continue
        rows.append([m]); prev = s
    out = []
    for ms in rows:
        m, h, q = ms[0], ms[0]["hero"], ms[0]["quests"]["states"]
        saved = when(m["mtime"]) + (f" to {when(ms[-1]['mtime'])} ({len(ms)} saves, no change)" if len(ms) > 1 else "")
        out.append((saved, f"{m['meta']['day']}, {m['meta']['time']}", m["meta"]["slot"], m["meta"]["area"], h["level"], h["experience"], h["gold"], q.get("completed", 0), q.get("active", 0), q.get("failed", 0), len(h["abilities"]), len(h["recipes"]), sum(i["count"] for i in h["inventory"])))
    body = ["_Runs of consecutive saves where nothing tracked moved are collapsed to one row._", ""]
    body += table(["Saved (UTC)", "Day", "Slot", "Area", "Level", "Experience", "Gold", "Done", "Active", "Failed", "Abilities", "Recipes", "Items"], out) + [""]
    return L + fold("Saves", body)


def combined(paths, db):
    snaps, skipped = collect(paths, db)
    if not snaps: raise WitcherError("no readable Witcher saves found")
    snaps.sort(key=order)
    newest = snaps[-1]
    history, first, heads = days.timeline(snaps, parents(snaps))
    hero, done = newest["hero"], newest["quests"]["states"].get("completed", 0)
    L = ["# The Witcher: Combined Playthrough Timeline", "",
         f"Day {hero['day']}, {hero['time']}. {n(len(snaps))} saves. Level {hero['level']}, {n(hero['experience'])} XP, {n(hero['gold'])} orens, {done} quests done.", "",
         NOTE, "",
         f"_Newest save: {newest['file']}. File times {when(snaps[0]['mtime'])} to {when(newest['mtime'])} UTC._", ""] + head_of(newest)
    L += now(newest, "##")
    L += ["## Days", "", "_Days and times are the game's own clock. Something first seen in a save happened after that save's parent and no later than it, so a range is printed when the two fall on different days. Journal times are exact._", ""]
    L += days.day_lines(history, heads)
    loaded = {}
    areas = {}
    for (cat, key), w in first.items():
        if cat == "Areas first loaded":
            loaded[key[0]] = min(loaded.get(key[0], w), w, key=lambda w: (w[1], w[0]))
            areas.setdefault(key[0], {}).setdefault(w, []).append(key[1])
    past = {mod: [f"- {days.span(w)}: first loaded " + ", ".join(f"`{a}`" for a in sorted(v)) for w, v in sorted(ws.items(), key=lambda kv: (kv[0][1], kv[0][0]))] for mod, ws in areas.items()}
    L += places(newest, "##", {k: days.span(w) for k, w in loaded.items()}, past)
    L += people(newest, "##", {key: days.span(w) for (cat, key), w in first.items() if cat == "Talked"})
    ran = {}
    for q in newest["quests"]["list"]:
        begun, ended = first.get(("Quests begun", q["id"])), first.get((f"Quests {q['state']}", q["id"]))
        ran[q["id"]] = (days.span(begun) if begun else "", days.span(ended) if ended else "")
    L += quests(newest, "##", ran) + stuff(newest, "##") + progress_of(snaps)
    extra = []
    if skipped: extra.append(("Skipped files (not readable as Witcher saves)", [", ".join(f"`{f}`" for f in skipped), ""]))
    extra.append(("Save files", [f"- `{m['file']}`: {when(m['mtime'])} UTC, slot {m['meta']['slot']}, level {m['hero']['level']}, {n(m['bytes'])} bytes" for m in snaps] + [""]))
    L += appendix(newest, "##", extra)
    return "\n".join(L).rstrip() + "\n"
