"""Among Us: settings.amogus. Levels, statistics and cosmetics are kept on the server, not in this file."""
import json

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


def shown(key, value):
    if key.endswith("Options") and isinstance(value, str):
        return f"binary block, {len(value)} characters (not decoded)"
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
    return L


def row(m):
    return "Settings", {"Language": m.get("language", {}).get("currentLanguage")}


def seen(m):
    return {}
