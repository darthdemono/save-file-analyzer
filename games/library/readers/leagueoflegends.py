"""League of Legends: match replays (.rofl). The end of each file holds the final scoreboard as JSON.

The owner is the account that appears in the most replays of the same folder. Other players are
listed by champion only; their names and account IDs are left out on purpose."""
import collections, functools, glob, json, os, re

from lib.common import SaveError, base, bullets, chart, duration, find as search, mtime, n, table, when

NAME = "League of Legends"
SUFFIXES = (".rofl",)
_TAIL = "Documents/League of Legends/Replays"
ROOTS = (f"~/{_TAIL}", f"/mnt/*/Backup/{_TAIL}", f"/mnt/*/{_TAIL}", f"~/Games/Heroic/Prefixes/*/drive_c/users/*/{_TAIL}")
DB = os.path.join(os.path.dirname(__file__), "..", "db", "lol.json")
ROLES = {"TOP": "Top", "JUNGLE": "Jungle", "MIDDLE": "Middle", "BOTTOM": "Bottom", "UTILITY": "Support"}
MULTI = (("Double kills", "DOUBLE_KILLS"), ("Triple kills", "TRIPLE_KILLS"), ("Quadra kills", "QUADRA_KILLS"), ("Penta kills", "PENTA_KILLS"))
# section title -> (label, stored field)
DETAIL = {
    "Fighting": (("Largest killing spree", "LARGEST_KILLING_SPREE"), ("Largest multi kill", "LARGEST_MULTI_KILL"), *MULTI,
                 ("Longest time alive (s)", "LONGEST_TIME_SPENT_LIVING"), ("Time spent dead (s)", "TOTAL_TIME_SPENT_DEAD"),
                 ("Time controlling others (s)", "TIME_CCING_OTHERS"), ("Largest critical strike", "LARGEST_CRITICAL_STRIKE"), ("Largest attack damage", "LARGEST_ATTACK_DAMAGE"),
                 ("Largest ability damage", "LARGEST_ABILITY_DAMAGE"), ("Killing sprees", "KILLING_SPREES"), ("Unreal kills", "UNREAL_KILLS"),
                 ("Crowd control dealt (s)", "TOTAL_TIME_CROWD_CONTROL_DEALT"), ("Crowd control on champions (s)", "TOTAL_TIME_CROWD_CONTROL_DEALT_TO_CHAMPIONS"),
                 ("Last takedown at (s)", "LAST_TAKEDOWN_TIME"), ("Time played (s)", "TIME_PLAYED"), ("Time disconnected (s)", "TIME_SPENT_DISCONNECTED")),
    "Damage": (("To champions", "TOTAL_DAMAGE_DEALT_TO_CHAMPIONS"), ("Physical to champions", "PHYSICAL_DAMAGE_DEALT_TO_CHAMPIONS"),
               ("Magic to champions", "MAGIC_DAMAGE_DEALT_TO_CHAMPIONS"), ("True to champions", "TRUE_DAMAGE_DEALT_TO_CHAMPIONS"),
               ("All damage dealt", "TOTAL_DAMAGE_DEALT"), ("To objectives", "TOTAL_DAMAGE_DEALT_TO_OBJECTIVES"),
               ("To turrets", "TOTAL_DAMAGE_DEALT_TO_TURRETS"), ("Taken", "TOTAL_DAMAGE_TAKEN"),
               ("Self mitigated", "TOTAL_DAMAGE_SELF_MITIGATED"), ("Healed", "TOTAL_HEAL"),
               ("Healed on team mates", "TOTAL_HEAL_ON_TEAMMATES"), ("Shielded on team mates", "TOTAL_DAMAGE_SHIELDED_ON_TEAMMATES"), ("Units healed", "TOTAL_UNITS_HEALED"),
               ("All physical dealt", "PHYSICAL_DAMAGE_DEALT_PLAYER"), ("All magic dealt", "MAGIC_DAMAGE_DEALT_PLAYER"), ("All true dealt", "TRUE_DAMAGE_DEALT_PLAYER"),
               ("Physical taken", "PHYSICAL_DAMAGE_TAKEN"), ("Magic taken", "MAGIC_DAMAGE_TAKEN"), ("True taken", "TRUE_DAMAGE_TAKEN"),
               ("To buildings", "TOTAL_DAMAGE_DEALT_TO_BUILDINGS"), ("To epic monsters", "TOTAL_DAMAGE_DEALT_TO_EPIC_MONSTERS")),
    "Farm and gold": (("Lane minions", "MINIONS_KILLED"), ("Jungle monsters", "NEUTRAL_MINIONS_KILLED"),
                      ("In own jungle", "NEUTRAL_MINIONS_KILLED_YOUR_JUNGLE"), ("In enemy jungle", "NEUTRAL_MINIONS_KILLED_ENEMY_JUNGLE"),
                      ("Gold earned", "GOLD_EARNED"), ("Gold spent", "GOLD_SPENT"), ("Items bought", "ITEMS_PURCHASED"),
                      ("Consumables bought", "CONSUMABLES_PURCHASED"), ("Experience", "EXP"), ("Level", "LEVEL")),
    "Vision and objectives": (("Vision score", "VISION_SCORE"), ("Wards placed", "WARD_PLACED"), ("Wards destroyed", "WARD_KILLED"),
                              ("Control wards bought", "VISION_WARDS_BOUGHT_IN_GAME"), ("Turrets taken part in", "TURRET_TAKEDOWNS"),
                              ("Turrets destroyed", "TURRETS_KILLED"), ("Inhibitors", "BARRACKS_TAKEDOWNS"), ("Dragons", "DRAGON_KILLS"),
                              ("Rift Heralds", "RIFT_HERALD_KILLS"), ("Void grubs", "HORDE_KILLS"), ("Barons", "BARON_KILLS"),
                              ("Objectives stolen", "OBJECTIVES_STOLEN"), ("Objective steal assists", "OBJECTIVES_STOLEN_ASSISTS"), ("Atakhan", "ATAKHAN_KILLS"),
                              ("Inhibitors destroyed", "BARRACKS_KILLED"), ("Nexus taken part in", "HQ_TAKEDOWNS"), ("Detector wards placed", "WARD_PLACED_DETECTOR")),
    "Conduct": (("Muted everyone", "MUTED_ALL"), ("Players muted", "PLAYERS_I_MUTED"), ("Players who muted you", "PLAYERS_THAT_MUTED_ME"),
                ("Marked away", "WAS_AFK"), ("Marked as leaver", "WAS_LEAVER")),
}


def names():
    if not os.path.isfile(DB):
        return {}
    with open(DB, encoding="utf-8") as fh:
        return json.load(fh)


def meta(path):
    with open(path, "rb") as fh:
        head = fh.read(64)
        fh.seek(max(0, os.path.getsize(path) - 2_000_000))
        tail = fh.read()
    if not head.startswith(b"RIOT"):
        raise SaveError("not a League replay")
    at = tail.rfind(b'{"gameLength"')
    if at < 0:
        raise SaveError("replay has no scoreboard block")
    body = json.JSONDecoder().raw_decode(tail[at:].decode("utf-8", "replace"))[0]
    version = head[15 : 15 + head[14]].decode("ascii", "replace") if head[4] == 2 else None
    return version, body["gameLength"] / 1000, json.loads(body["statsJson"])


@functools.lru_cache(maxsize=None)
def accounts(folder):
    seen = collections.Counter()
    for f in glob.glob(os.path.join(glob.escape(folder), "*.rofl")):
        try:
            seen.update(p["PUUID"] for p in meta(f)[2] if p.get("PUUID"))  # bots have none
        except (SaveError, OSError, ValueError, KeyError):
            pass
    return seen


def owner(path, players):
    seen = accounts(os.path.dirname(os.path.abspath(path)))
    ranked = sorted((p for p in players if p.get("PUUID")), key=lambda p: -seen[p["PUUID"]])
    if len(ranked) == 1:  # one person against bots
        return ranked[0]
    if len(ranked) > 1 and seen[ranked[0].get("PUUID")] > max(1, seen[ranked[1].get("PUUID")]):
        return ranked[0]
    return None


def find(roots):
    """Oldest first; a match copied into two folders is read once."""
    return list({base(f): f for f in search(roots, SUFFIXES)}.values())


def num(p, key):
    try:
        return int(float(p.get(key) or 0))
    except ValueError:
        return 0


def read(path):
    version, length, players = meta(path)
    db = names()
    champs = db.get("champions", {})
    me = owner(path, players)
    for p in players:
        p["champion"] = champs.get(p.get("SKIN", "").lower(), p.get("SKIN", "?"))
    return {"file": base(path), "match": base(path).rsplit(".", 1)[0], "server": base(path).split("-")[0], "version": version,
            "length": length, "time": mtime(path), "players": players, "me": me, "db": db,
            "bots": sum(not p.get("PUUID") for p in players)}


def against(m):
    """Who the other team was."""
    if not m["bots"]:
        return "players"
    p = m["me"]
    return "bots" if p and all(not q.get("PUUID") for q in m["players"] if q.get("TEAM") != p.get("TEAM")) else "players and bots"


def label(m, kind, value):
    value = str(value or "0")
    return None if value == "0" else m["db"].get(kind, {}).get(value, f"id {value}")


def role(p):
    return ROLES.get(p.get("TEAM_POSITION") or p.get("INDIVIDUAL_POSITION"), "none")


def kda(p):
    return f"{num(p, 'CHAMPIONS_KILLED')} / {num(p, 'NUM_DEATHS')} / {num(p, 'ASSISTS')}"


def cs(p):
    return num(p, "MINIONS_KILLED") + num(p, "NEUTRAL_MINIONS_KILLED")


def result(p):
    return "Win" if p.get("WIN") == "Win" else "Loss"


def build(m, p):
    return ", ".join(filter(None, (label(m, "items", p.get(f"ITEM{i}")) for i in range(7)))) or "nothing"


def scoreboard(m):
    rows = []
    for p in sorted(m["players"], key=lambda p: num(p, "TEAM")):
        mark = " (me)" if p is m["me"] else "" if p.get("PUUID") else " (bot)"
        rows.append(("Blue" if num(p, "TEAM") == 100 else "Red", p["champion"] + mark, role(p), result(p), kda(p), num(p, "LEVEL"), cs(p),
                     num(p, "GOLD_EARNED"), num(p, "TOTAL_DAMAGE_DEALT_TO_CHAMPIONS"), num(p, "TOTAL_DAMAGE_TAKEN"),
                     num(p, "VISION_SCORE"), build(m, p)))
    return table(["Side", "Champion", "Role", "Result", "K / D / A", "Level", "CS", "Gold", "To champions", "Taken", "Vision", "Items"], rows)


def teams(m):
    rows = []
    for side, title in ((100, "Blue"), (200, "Red")):
        group = [p for p in m["players"] if num(p, "TEAM") == side]
        total = lambda key: sum(num(p, key) for p in group)
        rows.append((title, result(group[0]) if group else None, total("CHAMPIONS_KILLED"), total("GOLD_EARNED"),
                     total("TOTAL_DAMAGE_DEALT_TO_CHAMPIONS"), total("TURRET_TAKEDOWNS"), total("DRAGON_KILLS"), total("BARON_KILLS")))
    return table(["Side", "Result", "Kills", "Gold", "Damage to champions", "Turret takedowns", "Dragons", "Barons"], rows)


def md(m):
    p, minutes = m["me"], max(m["length"] / 60, 1)
    L = [f"# {NAME}: match {m['match']}", "", "## At a glance", ""]
    top = [("Server", m["server"]), ("File time", when(m["time"])), ("Game length", duration(m["length"])), ("Game version", m["version"])]
    if p:
        team = sum(num(q, "CHAMPIONS_KILLED") for q in m["players"] if q.get("TEAM") == p.get("TEAM"))
        takedowns = num(p, "CHAMPIONS_KILLED") + num(p, "ASSISTS")
        L += bullets([("Result", result(p) + (" by surrender" if num(p, "GAME_ENDED_IN_SURRENDER") else "")), ("Champion", p["champion"]),
                      ("Role", role(p)), ("Opponents", against(m)), ("K / D / A", kda(p)), ("KDA", round(takedowns / max(num(p, "NUM_DEATHS"), 1), 2)),
                      ("Kill participation", f"{takedowns / team:.0%}" if team else None),
                      ("CS per minute", round(cs(p) / minutes, 1)), ("Gold per minute", round(num(p, "GOLD_EARNED") / minutes)),
                      ("Damage to champions per minute", round(num(p, "TOTAL_DAMAGE_DEALT_TO_CHAMPIONS") / minutes))] + top)
        spells = [label(m, "spells", p.get(f"SUMMONER_SPELL_{i}")) for i in (1, 2)]
        runes = [label(m, "runes", p.get(f"PERK{i}")) for i in range(6)]
        L += ["## Build", ""] + bullets([("Items", build(m, p)), ("Summoner spells", ", ".join(filter(None, spells))),
                                         ("Keystone", label(m, "runes", p.get("KEYSTONE_ID"))), ("Runes", ", ".join(filter(None, runes))),
                                         ("Secondary tree", label(m, "runes", p.get("PERK_SUB_STYLE")))])
        for title, fields in DETAIL.items():
            L += [f"## {title}", ""] + table(["Figure", "Value"], [(text, num(p, key)) for text, key in fields])
        casts = [("QWER"[i - 1], num(p, f"SPELL{i}_CAST")) for i in range(1, 5)]
        casts += [(f"Summoner spell {i}", num(p, f"SUMMON_SPELL{i}_CAST")) for i in (1, 2)]
        L += ["## Casts", ""] + table(["Key", "Times"], casts)
        pings = [(k.removesuffix("_PINGS").replace("_", " ").capitalize(), num(p, k)) for k in sorted(p) if k.endswith("_PINGS")]
        L += ["## Pings", ""] + table(["Ping", "Times"], [r for r in pings if r[1]])
        missions = [(re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", k.removeprefix("Missions_")), num(p, k)) for k in sorted(p) if k.startswith("Missions_")]
        L += ["## Mission counters", "", "The replay's own names.", ""] + table(["Counter", "Value"], [r for r in missions if r[1]])
    else:
        L += bullets(top)
        L += ["Which of the ten players is yours cannot be told from a single replay, so only the scoreboard is shown.", ""]
    L += ["## Teams", ""] + teams(m)
    L += ["## Scoreboard", ""] + scoreboard(m)
    L += ["Other players are listed by champion only. The replay has no field for the queue or map.", ""]
    return L


def row(m):
    p = m["me"]
    return "Matches", {"Champion": p["champion"] if p else None, "Result": result(p) if p else None}


def seen(m):
    return {"Champions": [m["me"]["champion"]]} if m["me"] else {}


def totals(games):
    """One summary row over (match, me) pairs."""
    total = lambda key: sum(num(p, key) for _, p in games)
    minutes = max(sum(m["length"] for m, _ in games) / 60, 1)
    wins = sum(result(p) == "Win" for _, p in games)
    k, d, a = total("CHAMPIONS_KILLED"), total("NUM_DEATHS"), total("ASSISTS")
    return (len(games), wins, len(games) - wins, f"{wins / len(games):.0%}", f"{k / len(games):.1f} / {d / len(games):.1f} / {a / len(games):.1f}",
            round((k + a) / max(d, 1), 2), round(sum(cs(p) for _, p in games) / minutes, 1), round(total("GOLD_EARNED") / minutes),
            round(total("TOTAL_DAMAGE_DEALT_TO_CHAMPIONS") / minutes), round(total("VISION_SCORE") / len(games), 1))


HEAD = ["Games", "Wins", "Losses", "Win rate", "Average K / D / A", "KDA", "CS per min", "Gold per min", "Damage per min", "Vision per game"]


def history(paths):
    matches, failed = [], []
    for path in paths:
        try:
            matches.append(read(path))
        except (SaveError, OSError, ValueError, KeyError) as e:
            failed.append((base(path), str(e)[:160]))
    if not matches:
        raise SaveError("no readable replay: " + "; ".join(f"{a}: {b}" for a, b in failed[:5]))
    matches.sort(key=lambda m: m["time"])
    games = [(m, m["me"]) for m in matches if m["me"]]
    L = [f"# {NAME}: history of every replay", "", "## At a glance", ""]
    L += bullets([("Replays read", len(matches)), ("Replays not readable", len(failed)), ("Matches with your player known", len(games)),
                  ("Time in these matches", duration(sum(m["length"] for m in matches))),
                  ("Riot ID", ", ".join(sorted({f"{p.get('RIOT_ID_GAME_NAME')}#{p.get('RIOT_ID_TAG_LINE')}" for _, p in games}))),
                  ("Servers", ", ".join(sorted({m["server"] for m in matches}))),
                  ("From", when(matches[0]["time"])), ("To", when(matches[-1]["time"]))])
    if games:
        L += table(HEAD, [totals(games)])
        for title, key in (("Opponents", lambda m, p: against(m)), ("Champion", lambda m, p: p["champion"]), ("Role", lambda m, p: role(p)),
                           ("Side", lambda m, p: "Blue" if num(p, "TEAM") == 100 else "Red")):
            groups = collections.defaultdict(list)
            for m, p in games:
                groups[key(m, p)].append((m, p))
            L += [f"## By {title.lower()}", ""] + table([title, *HEAD], [(name, *totals(g)) for name, g in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))])
        records = []
        for text, fn in (("Most kills", lambda p: num(p, "CHAMPIONS_KILLED")), ("Most deaths", lambda p: num(p, "NUM_DEATHS")),
                         ("Most assists", lambda p: num(p, "ASSISTS")), ("Most CS", cs), ("Most gold", lambda p: num(p, "GOLD_EARNED")),
                         ("Most damage to champions", lambda p: num(p, "TOTAL_DAMAGE_DEALT_TO_CHAMPIONS")),
                         ("Most damage taken", lambda p: num(p, "TOTAL_DAMAGE_TAKEN")), ("Most healing", lambda p: num(p, "TOTAL_HEAL")),
                         ("Best vision score", lambda p: num(p, "VISION_SCORE")), ("Longest killing spree", lambda p: num(p, "LARGEST_KILLING_SPREE"))):
            m, p = max(games, key=lambda g: fn(g[1]))
            records.append((text, fn(p), p["champion"], m["match"]))
        records.append(("Longest match", duration(max(m["length"] for m, _ in games)), None, max(games, key=lambda g: g[0]["length"])[0]["match"]))
        L += ["## Records", ""] + table(["Record", "Value", "Champion", "Match"], records)
        L += ["## Totals", ""] + table(["Figure", "Total"], [(text, sum(num(p, key) for _, p in games)) for text, key in
                                                           (("Kills", "CHAMPIONS_KILLED"), ("Deaths", "NUM_DEATHS"), ("Assists", "ASSISTS"), *MULTI,
                                                            ("Wards placed", "WARD_PLACED"), ("Time spent dead (s)", "TOTAL_TIME_SPENT_DEAD"))])
        items = collections.Counter(filter(None, (label(m, "items", p.get(f"ITEM{i}")) for m, p in games for i in range(7))))
        L += ["## Items held at the end of a match", ""] + table(["Item", "Matches"], items.most_common(25))
        if len(games) > 1:
            axis = range(1, len(games) + 1)
            L += ["## Over time", ""]
            L += chart("Damage to champions per minute", axis, [round(num(p, "TOTAL_DAMAGE_DEALT_TO_CHAMPIONS") / max(m["length"] / 60, 1)) for m, p in games], "match, oldest first")
            L += chart("Deaths", axis, [num(p, "NUM_DEATHS") for _, p in games], "match, oldest first")
    L += ["## Every match", ""] + table(
        ["File time", "Match", "Champion", "Role", "Result", "K / D / A", "CS", "Gold", "Length", "Opponents"],
        [(when(m["time"]), m["match"], *((p["champion"], role(p), result(p), kda(p), cs(p), num(p, "GOLD_EARNED")) if (p := m["me"]) else [None] * 6),
          duration(m["length"]), against(m)) for m in matches])
    L += ["## Every scoreboard", ""]
    for m in matches:
        head = f"{m['match']}: {m['me']['champion']}, {result(m['me'])}, {kda(m['me'])}" if m["me"] else m["match"]
        L += ["<details>", f"<summary>{n(head)}</summary>", ""] + teams(m) + scoreboard(m) + ["</details>", ""]
    if failed:
        L += ["## Not readable", ""] + table(["File", "Why"], failed)
    return "\n".join(L).rstrip() + "\n"
