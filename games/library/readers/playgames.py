"""Google Play Games profile from a Google Takeout: every Android game on the account, with achievements,
scores, when it was played and whether it keeps a cloud save. Reads "Google Play Games Services/Games"."""
import glob, hashlib, os, re
from html.parser import HTMLParser

from lib.common import SaveError, bullets, n, table

NAME = "Google Play Games"
SUFFIXES = (".html",)
ROOTS = ("/mnt/*/Exports/google-takeout/*/Takeout/Google Play Games Services/Games",
         "~/Downloads/Takeout/Google Play Games Services/Games")


def find(roots):
    """One marker file per account: the newest Activity.html under its Games folder."""
    out = []
    for pat in roots:
        for root in glob.glob(os.path.expanduser(pat)):
            by_folder = {}
            for d, _, names in os.walk(root):
                if "Activity.html" in names and ("Recall.html" in names or "Achievements.html" in names):
                    by_folder.setdefault(os.path.dirname(d), []).append(os.path.join(d, "Activity.html"))
            out += [max(v, key=os.path.getmtime) for v in by_folder.values()]
    return sorted(out, key=os.path.getmtime)


def latest(paths):
    return paths


class _Tables(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.cell = [], None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.rows.append([])
        elif tag in ("td", "th"):
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None and self.rows:
            self.rows[-1].append("".join(self.cell).strip())
            self.cell = None


def rows(path):
    """The table of one page as dicts keyed by its header row."""
    if not os.path.isfile(path):
        return []
    parser = _Tables()
    with open(path, encoding="utf-8", errors="replace") as fh:
        parser.feed(fh.read())
    head, *body = parser.rows or [[]]
    return [dict(zip(head, r)) for r in body]


def day(stamp):
    hit = re.match(r"(\d{4})-(\d\d)-(\d\d)", stamp or "")
    return f"{hit[3]}-{hit[2]}-{hit[1]}" if hit else None


def read(path):
    root = os.path.dirname(os.path.dirname(path))
    if not os.path.isdir(root):
        raise SaveError("not a Play Games folder")
    games = []
    for name in sorted(os.listdir(root)):
        folder = os.path.join(root, name)
        activity = {r.get("Field"): r.get("Value") for r in rows(os.path.join(folder, "Activity.html"))}
        if not activity:
            continue
        unlocked = sorted(((r.get("Name"), r.get("Date Last Updated") or "") for r in rows(os.path.join(folder, "Achievements.html"))
                           if r.get("State") == "Unlocked"), key=lambda a: a[1])
        scores = [(r.get("Leaderboard"), r.get("Score"), day(r.get("Score Date/Time"))) for r in rows(os.path.join(folder, "Scores.html"))
                  if r.get("Time span") == "All Time"]
        locked = [(r.get("Name"), r.get("State"), int(r.get("Steps") or 0)) for r in rows(os.path.join(folder, "Achievements.html"))
                  if r.get("State") != "Unlocked"]
        xp = {r.get("Name"): r.get("Experience Points") for r in rows(os.path.join(folder, "Achievements.html"))}
        levels = [(r.get("Date created") or "", r.get("New level")) for r in rows(os.path.join(folder, "Experience.html")) if r.get("New level")]
        saved = os.path.join(folder, "Saved Games")
        info = []
        for slot in sorted(os.listdir(saved)) if os.path.isdir(saved) else []:
            meta = {r.get("Field"): r.get("Value") for r in rows(os.path.join(saved, slot, "Metadata.html"))}
            info.append((slot, day(meta.get("Last modified on")), meta.get("Play time"), meta.get("Description"),
                         meta.get("Progression score") if meta.get("Progression score") != "-1" else None))
        games.append({"name": name, "first": activity.get("Time First Played", ""), "last": activity.get("Time Last Played", ""),
                      "days": int(activity.get("Unique days played") or 0), "xp": int(activity.get("Experience points") or 0),
                      "achievements": unlocked, "scores": scores,
                      "saves": info, "locked": locked, "xp_each": xp, "levels": levels})
    if not games:
        raise SaveError("no games in this Play Games folder")
    account = os.path.abspath(root).split(os.sep + "Takeout" + os.sep)[0]
    return {"account": "Account " + hashlib.sha1(account.encode()).hexdigest()[:4], "games": games}


def overview(games):
    body = [(g["name"], day(g["first"]), day(g["last"]), g["days"] or None, len(g["achievements"]), n(g["xp"]), len(g["saves"]) or "-")
            for g in sorted(games, key=lambda g: g["last"], reverse=True)]
    return table(["Game", "First played", "Last played", "Days", "Achievements", "XP", "Cloud saves"], body)


def md(m):
    games = m["games"]
    L = [f"# {NAME}: {m['account']}", "", "## At a glance", ""]
    L += bullets([("Games", len(games)), ("Achievements unlocked", n(sum(len(g["achievements"]) for g in games))),
                  ("Experience points", n(sum(g["xp"] for g in games))), ("Games with a cloud save", sum(1 for g in games if g["saves"]))])
    levels = sorted(x for g in games for x in g["levels"])
    L += ["## Player levels reached", ""] + table(["Level", "Reached"], [(lv, day(stamp)) for stamp, lv in levels])
    L += ["## Games", ""] + overview(games)
    for g in sorted(games, key=lambda g: g["name"].lower()):
        if not (g["achievements"] or g["scores"] or g["saves"] or any(s for _, _, s in g["locked"])):
            continue
        L += [f"## {g['name']}", ""]
        if g["saves"]:
            L += table(["Cloud save", "Last modified", "Play time", "Description", "Progression score"], g["saves"])
        if g["scores"]:
            L += table(["Leaderboard", "Best score", "Set on"], g["scores"])
        if g["achievements"]:
            L += table(["Achievement", "Unlocked", "XP"], [(name, day(stamp), g["xp_each"].get(name)) for name, stamp in g["achievements"]])
        started = [(name, steps) for name, _, steps in g["locked"] if steps]
        if started:
            L += table(["Locked achievement in progress", "Steps"], started)
        if g["locked"]:
            L += [f"Locked achievements listed by the export: {len(g['locked'])}.", ""]
    return L


def history(paths):
    """All accounts side by side: each game once, with the accounts that played it."""
    merged = {}
    for path in paths:
        m = read(path)
        for g in m["games"]:
            merged.setdefault(g["name"], []).append((m["account"], g))
    body = []
    for name, hits in merged.items():
        firsts = [g["first"] for _, g in hits if g["first"]]
        last = max(g["last"] for _, g in hits)
        body.append((last, (name, day(min(firsts)) if firsts else None, day(last), ", ".join(a for a, _ in hits),
                            sum(len(g["achievements"]) for _, g in hits))))
    L = [f"# {NAME}: all accounts", "", f"{len(paths)} account{'s' if len(paths) != 1 else ''}, {len(merged)} games.", "", "## Every game", ""]
    L += table(["Game", "First played", "Last played", "Accounts", "Achievements"], [r for _, r in sorted(body, reverse=True)])
    return "\n".join(L) + "\n"


def row(m):
    return m["account"], {"Games": len(m["games"])}


def seen(m):
    return {}
