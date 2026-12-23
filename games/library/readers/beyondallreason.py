"""Beyond All Reason replays (*.sdfz): gzipped Spring/Recoil demo files.

Layout from rts/System/LoadSave/demofile.h and DemoRecorder.cpp in beyond-all-reason/RecoilEngine:
header, start script, command stream, winning ally teams, player statistics, team statistics.
Player names and account numbers in the script are never read into the report. A replay does not say
which player recorded it."""
import gzip, re, struct, zlib
from collections import Counter

from lib.common import SaveError, base, blob, bullets, duration, table, when

NAME = "Beyond All Reason"
SUFFIXES = (".sdfz",)
ROOTS = ("~/.local/state/Beyond All Reason/demos", "~/.var/app/info.beyondallreason.bar/data/demos",
         "~/Games/Heroic/Prefixes/*/drive_c/users/*/AppData/Local/Programs/Beyond-All-Reason/data/demos",
         "/mnt/*/Backup/AppData/Local/Programs/Beyond-All-Reason/data/demos")
HEADER = struct.Struct("<16sii256s16sQ12i")
PLAYER = struct.Struct("<5i")  # commands, unit commands, mouse pixels, mouse clicks, key presses
TEAM = struct.Struct("<i12f7i")
FIELDS = ("frame", "metalUsed", "energyUsed", "metalProduced", "energyProduced", "metalExcess", "energyExcess", "metalReceived",
          "energyReceived", "metalSent", "energySent", "damageDealt", "damageReceived", "unitsProduced", "unitsDied",
          "unitsReceived", "unitsSent", "unitsCaptured", "unitsOutCaptured", "unitsKilled")
FRAMES_PER_SECOND = 30
TDF = re.compile(r"\[([^\]\n]*)\]\s*\{|(\})|([^=;{}\[\]]+)=([^;]*);")


def script_tree(text):
    root = {}
    stack = [root]
    for section, close, key, value in (m.groups() for m in TDF.finditer(text)):
        if section is not None:
            child = stack[-1][section.strip().lower()] = {}
            stack.append(child)
        elif close and len(stack) > 1:
            stack.pop()
        elif key:
            stack[-1][key.strip().lower()] = value.strip()
    return root.get("game", root)


def numbered(game, prefix):
    found = {int(k[len(prefix):]): v for k, v in game.items() if isinstance(v, dict) and re.fullmatch(prefix + r"\d+", k)}
    return dict(sorted(found.items()))


def read(path):
    try:
        data = gzip.decompress(blob(path))
    except (OSError, EOFError, zlib.error):
        raise SaveError("not a gzipped replay, or cut short")
    if len(data) < HEADER.size or data[:15] != b"spring demofile":
        raise SaveError("not a Spring/Recoil demo file")
    (_, version, header_size, engine, _, started, script_size, stream_size, game_time, wall_time, players, player_size,
     player_elem, teams, team_size, team_elem, period, winners_size) = HEADER.unpack_from(data)
    if version != 5 or header_size != HEADER.size:
        raise SaveError(f"demo file version {version} with a {header_size} byte header is not supported")
    game = script_tree(data[header_size : header_size + script_size].decode("utf-8", "replace"))
    m = {"path": str(path), "engine": engine.split(b"\0")[0].decode("ascii", "replace"), "time": started, "length": game_time,
         "wall": wall_time, "period": period, "map": game.get("mapname", "unknown"), "game": game.get("gametype", "unknown"),
         "options": game.get("modoptions", {}), "winners": [], "players": [], "history": {}, "complete": stream_size > 0}
    seats = numbered(game, "player")
    m["spectators"] = sum(1 for p in seats.values() if p.get("spectator") == "1")
    humans, ais = {}, {}
    for number, p in seats.items():
        if p.get("spectator") != "1" and p.get("team", "").isdigit():
            humans.setdefault(int(p["team"]), []).append(number)
    for a in numbered(game, "ai").values():
        if a.get("team", "").isdigit():
            ais.setdefault(int(a["team"]), []).append(a.get("shortname", "AI"))
    alias = {number: f"Player {i}" for i, number in enumerate((n for team in sorted(humans) for n in humans[team]), 1)}
    m["teams"] = [{"team": t, "ally": int(info.get("allyteam", 0) or 0), "side": info.get("side") or "unknown",
                   "who": ", ".join([alias[n] for n in humans.get(t, [])] + [f"{a} (AI)" for a in ais.get(t, [])]) or "none"}
                  for t, info in numbered(game, "team").items()]
    m["humans"], m["ais"] = len(alias), sorted(a for names in ais.values() for a in names)
    if not m["complete"]:
        return m
    p = header_size + script_size + stream_size
    m["winners"] = sorted(data[p : p + winners_size])
    p += winners_size
    if player_elem == PLAYER.size and p + player_size <= len(data):
        for number in range(min(players, player_size // PLAYER.size)):
            if number in alias:
                m["players"].append((alias[number], *PLAYER.unpack_from(data, p + number * PLAYER.size)))
        m["players"].sort(key=lambda r: int(r[0].split()[1]))
    p += player_size
    if team_elem == TEAM.size and teams > 0 and p + team_size <= len(data) and team_size >= 4 * teams:
        counts = struct.unpack_from(f"<{teams}I", data, p)
        if 4 * teams + TEAM.size * sum(counts) != team_size:
            raise SaveError("team statistics do not add up")
        p += 4 * teams
        for team, count in enumerate(counts):
            m["history"][team] = [dict(zip(FIELDS, TEAM.unpack_from(data, p + i * TEAM.size))) for i in range(count)]
            p += count * TEAM.size
    return m


def matchup(m):
    sizes = Counter(t["ally"] for t in m["teams"])
    return " v ".join(str(v) for _, v in sorted(sizes.items())) or "unknown"


def winner(m):
    if not m["winners"]:
        return "not recorded"
    return ", ".join(f"ally team {a + 1}" for a in m["winners"])


def md(m):
    L = [f"# {NAME}: {m['map']}", "", f"_Source: `{base(m['path'])}`_", "", "## At a glance", ""]
    L += bullets([("Map", m["map"]), ("Played", when(m["time"])), ("Game time", clock(m["length"])), ("Real time", clock(m["wall"])),
                  ("Teams", matchup(m)), ("Human players", m["humans"]), ("AI players", ", ".join(m["ais"])),
                  ("Spectators", m["spectators"]), ("Winner", winner(m)), ("Game version", m["game"]), ("Engine", m["engine"])])
    if not m["complete"]:
        L += ["The recording was not closed properly, so it holds no result and no statistics.", ""]
    L += ["## Teams", ""]
    L += table(["Team", "Ally team", "Faction", "Played by", "Result"],
               [(t["team"] + 1, t["ally"] + 1, t["side"], t["who"], ("won" if t["ally"] in m["winners"] else "lost") if m["winners"] else "unknown")
                for t in m["teams"]])
    final = {t: h[-1] for t, h in m["history"].items() if h}
    for title, columns in (("Economy", (("Metal made", "metalProduced"), ("Metal used", "metalUsed"), ("Metal wasted", "metalExcess"),
                                        ("Energy made", "energyProduced"), ("Energy used", "energyUsed"), ("Energy wasted", "energyExcess"))),
                           ("Sharing", (("Metal sent", "metalSent"), ("Metal received", "metalReceived"), ("Energy sent", "energySent"),
                                        ("Energy received", "energyReceived"), ("Units given", "unitsSent"), ("Units got", "unitsReceived"))),
                           ("Combat", (("Units built", "unitsProduced"), ("Units lost", "unitsDied"), ("Units killed", "unitsKilled"),
                                       ("Captured", "unitsCaptured"), ("Damage dealt", "damageDealt"), ("Damage taken", "damageReceived")))):
        L += [f"## {title}", ""] + table(["Team", *(c for c, _ in columns)],
                                         [(t + 1, *(round(f[key]) for _, key in columns)) for t, f in sorted(final.items())])
    if any(len(h) > 1 for h in m["history"].values()):
        step = max(300, (m["length"] // 1500 + 1) * 300)  # at most about six marks
        for title, key in (("Metal made over time", "metalProduced"), ("Units killed over time", "unitsKilled")):
            rows = []
            for mark in range(step, m["length"] + step, step):
                at = [next((r for r in reversed(m["history"].get(t, [])) if r["frame"] <= mark * FRAMES_PER_SECOND), None) for t in sorted(final)]
                rows.append((clock(min(mark, m["length"])), *(round(r[key]) if r else 0 for r in at)))
            L += [f"## {title}", ""] + table(["Time", *(f"Team {t + 1}" for t in sorted(final))], rows)
    L += ["## Player input", ""] + table(["Player", "Commands", "Unit commands", "Mouse pixels", "Mouse clicks", "Key presses"], m["players"])
    options = [(k, v if len(v) <= 60 else f"set, {len(v)} characters") for k, v in sorted(m["options"].items())]
    L += ["## Game options", ""] + table(["Option", "Value"], options)
    L += ["Not decoded: the command stream (orders, build order, unit positions, chat). Player names are left out on purpose.", ""]
    return L


def clock(seconds):
    return f"{seconds // 60}:{seconds % 60:02d}"


def row(m):
    return m["map"], {"Game time (min)": round(m["length"] / 60), "Players": m["humans"] + len(m["ais"])}


def seen(m):
    return {"Maps": [m["map"]], "Factions": sorted({t["side"] for t in m["teams"]}), "AI opponents": sorted(set(m["ais"]))}


def history(paths):
    matches, failed = [], []
    for path in paths:
        try:
            matches.append(read(path))
        except (SaveError, OSError, ValueError, struct.error) as e:
            failed.append((base(path), str(e)[:160]))
    if not matches:
        raise SaveError("no readable replay: " + "; ".join(f"{a}: {b}" for a, b in failed[:5]))
    matches.sort(key=lambda m: m["time"])
    total = sum(m["length"] for m in matches)
    L = [f"# {NAME}: history of every replay", "", "## At a glance", ""]
    L += bullets([("Replays read", len(matches)), ("Replays not readable", len(failed)), ("Game time", duration(total)),
                  ("Against or with AI", sum(1 for m in matches if m["ais"])), ("From", when(matches[0]["time"])), ("To", when(matches[-1]["time"]))])
    L += ["## Matches", ""]
    L += table(["Played", "Map", "Length", "Teams", "AI", "Winner"],
               [(when(m["time"]), m["map"], clock(m["length"]), matchup(m), ", ".join(sorted(set(m["ais"]))) or "none", winner(m)) for m in matches])
    maps = Counter(m["map"] for m in matches)
    L += ["## Maps", ""] + table(["Map", "Matches", "Game time"],
                                 [(k, v, duration(sum(m["length"] for m in matches if m["map"] == k))) for k, v in maps.most_common()])
    if failed:
        L += ["## Not readable", ""] + table(["File", "Reason"], failed)
    return "\n".join(L)
