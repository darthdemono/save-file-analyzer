"""Among Us: settings.amogus. Levels, statistics and cosmetics are kept on the server, not in this file."""
import base64, json, re, struct

from lib.common import SaveError, blob, bullets, table

NAME = "Among Us"
SUFFIXES = ("settings.amogus",)
_TAIL = "AppData/LocalLow/Innersloth/Among Us"
ROOTS = (f"~/Games/Heroic/Prefixes/Among Us/drive_c/users/steamuser/{_TAIL}", f"/mnt/*/Backup/{_TAIL}", f"/mnt/*/{_TAIL}")


def flatten(value, path=()):
    if isinstance(value, dict):
        for k, v in value.items():
            yield from flatten(v, path + (k,))
    else:
        yield ".".join(path), value


def read(path):
    data = json.loads(blob(path).decode("utf-8-sig"))
    if not isinstance(data, dict) or "gameplay" not in data:
        raise SaveError("not an Among Us settings file")
    return data


MAPS = {0: "The Skeld", 1: "Mira HQ", 2: "Polus", 4: "Airship", 5: "The Fungle"}
KILL = {0: "Short", 1: "Medium", 2: "Long"}


def options(value):
    """The start of a host or search option block: version, message length and tag, then the game settings.
    Only the fields up to voting time are read; the role settings after them are left alone."""
    try:
        b = base64.b64decode(value)
        length, mode = struct.unpack_from("<H", b, 1)[0], b[4]
        if length != len(b) - 4 or mode not in (1, 2):
            return []
        players, _, map_id, speed, crew, imp = struct.unpack_from("<BIBfff", b, 7)
        rows = [("Mode", "Classic" if mode == 1 else "Hide and seek"), ("Max players", players), ("Map", MAPS.get(map_id)),
                ("Player speed", f"{speed:g}x"), ("Crewmate vision", f"{crew:g}x"), ("Impostor vision", f"{imp:g}x")]
        if mode == 2:
            common, long, short = b[25:28]
            return rows + [("Common / long / short tasks", f"{common} / {long} / {short}")]
        kill, common, long, short, meetings, impostors, distance, talk, vote = struct.unpack_from("<fBBBiBBii", b, 25)
        return rows + [("Kill cooldown (s)", f"{kill:g}"), ("Common / long / short tasks", f"{common} / {long} / {short}"),
                       ("Emergency meetings", meetings), ("Impostors", impostors), ("Kill distance", KILL.get(distance)),
                       ("Discussion time (s)", talk), ("Voting time (s)", vote)]
    except (ValueError, IndexError, struct.error):
        return []


def shown(key, value):
    if key.endswith("Options") and isinstance(value, str):
        return "below" if options(value) else f"binary block, {len(value)} characters (not decoded)"
    if isinstance(value, list):
        return ", ".join(map(str, value)) or "none"
    return value


def md(m):
    mp, audio = m.get("multiplayer", {}), m.get("audio", {})
    L = [f"# {NAME}: settings", "", "## At a glance", ""]
    L += bullets([("Language", m.get("language", {}).get("currentLanguage")), ("Cross play", mp.get("crossPlay")),
                  ("Friend invites", mp.get("allowFriendInvites")), ("Chat censored", mp.get("censorChat")),
                  ("Streamer mode", m.get("gameplay", {}).get("streamerMode")),
                  ("Music / ambience / effects volume", " / ".join(f"{audio.get(k, 0):.0%}" for k in ("musicVolume", "ambienceVolume", "sfxVolume"))),
                  ("Lobby filter tags", ", ".join(mp.get("gameFilterTags", [])))])
    L += ["Levels, match statistics, beans and cosmetics are kept on Innersloth's servers, so there is no progress to report.", ""]
    for section, body in m.items():
        if isinstance(body, dict):
            L += [f"## {section.capitalize()}", ""] + table(["Setting", "Value"], [(k, shown(k, v)) for k, v in flatten(body)])
    for key, value in mp.items():
        if key.endswith("Options") and isinstance(value, str) and (rows := options(value)):
            title = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", key.removesuffix("Options")).capitalize()
            L += [f"## {title} options", ""] + table(["Setting", "Value"], rows)
    return L


def row(m):
    return "Settings", {"Language": m.get("language", {}).get("currentLanguage")}


def seen(m):
    return {}
