"""The history by in-game day. Each thing is reported once, the first time any save holds it, so a reload or a fork
does not repeat it. It happened after the parent save's clock and no later than this save's, hence a window (a, b)."""
from collections import Counter

from .render import cell

CATS = ("Quests begun", "Quests completed", "Quests failed", "Steps done", "Areas first loaded", "Journal", "Killed", "Conversations",
        "Books read", "Recipes learned", "Abilities learned", "Substances identified", "Saves")


def span(w):
    return f"Day {w[1]}" if w[0] == w[1] else f"Day {w[0]} to {w[1]}"


def done_steps(steps, prefix):
    for s in steps:
        path = f"{prefix} > {s['name']}"
        if s["state"] == "done": yield path
        yield from done_steps(s["steps"], path)


def facts(m):
    """(category, key, text) for everything this save can be first to hold."""
    for q in m["quests"]["list"]:
        t = q["title"]
        if q["state"] == "not started": continue
        yield "Quests begun", q["id"], t
        if q["state"] != "active": yield f"Quests {q['state']}", q["id"], t
        for s in done_steps(q["steps"], t): yield "Steps done", q["id"] + s, s
    for mod in m["world"]:
        for a in mod["areas"]:
            yield "Areas first loaded", (mod["module"], a["resref"]), f"{a['name'] or a['resref']} ({mod['module']})"
    h = m["hero"]
    for cat, values in (("Books read", h["books"]), ("Recipes learned", [r["name"] for r in h["recipes"]]),
                        ("Abilities learned", [a["name"] for a in h["abilities"]]), ("Substances identified", h["identified"])):
        for v in values: yield cat, v, v


def timeline(snaps, parents):
    days, first, seen_kills, replies, heads = {}, {}, set(), {}, {}

    def add(w, cat, text):
        days.setdefault(w, {}).setdefault(cat, []).append(text)

    for i, m in enumerate(snaps):
        d = m["meta"]["day"]
        p = parents[i] if parents[i] is not None else i - 1
        w = (min(snaps[p]["meta"]["day"], d) if p >= 0 else 1, d)
        for cat, key, text in facts(m):
            if (cat, key) not in first:
                first[cat, key] = w
                add(w, cat, text)
        for j in m["quests"]["journal"]:
            key = ("Journal", (j["day"], j["time"], j["category"], j["entry"]))
            if key not in first:
                first[key] = (j["day"], j["day"])
                add(first[key], "Journal", f"{j['time'] or ''} {j['category']}: {j['entry']}".strip())
        kills = Counter()
        for k in enumerate(m["hero"]["killList"]):
            if k not in seen_kills:
                seen_kills.add(k)
                kills[k[1]] += 1
        for name, count in sorted(kills.items()):
            days.setdefault(w, {}).setdefault("Killed", Counter())[name] += count
        new = heard = 0
        for name, count in m["hero"]["dialogs"].items():
            if count > replies.get(name, 0):
                heard += count - replies.get(name, 0)
                replies[name] = count
            if ("Talked", name) not in first:
                first["Talked", name] = w
                new += 1
        if heard or new: add(w, "Conversations", f"{new} new dialogue files, {heard} replies heard")
        add((d, d), "Saves", f"{m['file']} ({m['meta']['time']}, {m['meta']['area']})")
        heads[d] = m
    return days, first, heads


def day_lines(days, heads):
    """Markdown for the Days section, oldest first: one heading and headline per window, the detail folded."""
    L, xp = [], 0
    for w in sorted(days, key=lambda w: (w[1], w[0])):
        c = days[w]
        kills = c.get("Killed") or {}
        head = []
        if "Saves" in c:
            m = heads[w[1]]
            h = m["hero"]
            head = [f"level {h['level']}", f"XP {h['experience'] - xp:+,}", f"{h['gold']:,} orens", f"{m['quests']['states'].get('completed', 0)} quests done"]
            xp = h["experience"]
        head += [f"{sum(kills.values())} kills"] if kills else []
        L += [f"### {span(w)}", "", ", ".join(head) or "No save on this day.", "", "<details>", "<summary>What happened</summary>", ""]
        for cat in CATS:
            if cat not in c: continue
            v = c[cat]
            v = [f"{k} {n}" for k, n in sorted(v.items(), key=lambda kv: (-kv[1], kv[0]))] if cat == "Killed" else v
            v = sorted(v) if cat not in ("Killed", "Journal", "Saves") else v
            if cat == "Areas first loaded":  # many areas share a display name
                v = [x if k == 1 else f"{x} ×{k}" for x, k in Counter(v).items()]
            if cat == "Steps done":  # grouped by quest, leaf names only; the whole tree is under Quests
                by = {}
                for x in v: by.setdefault(x.split(" > ")[0], []).append(x.split(" > ")[-1])
                v = [f"{t}: {', '.join(s)}" for t, s in by.items()]
            L.append(f"- **{cat}:** " + "; ".join(cell(x) for x in v))
        L += ["", "</details>", ""]
    return L
