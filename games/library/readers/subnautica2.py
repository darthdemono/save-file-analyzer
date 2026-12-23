"""Subnautica 2: save slot header, settings files and the game's offline telemetry log (a plain event list).
The world itself is Oodle (Kraken) compressed, which the Python standard library cannot unpack."""
import json, os, re, struct
from collections import Counter

from lib.common import SaveError, blob, bullets, duration, table
from lib.gvas import Gvas, flatten

NAME = "Subnautica 2"
SUFFIXES = (".sav",)
_TAIL = "AppData/Local/Subnautica2/Saved/SaveGames"
ROOTS = (f"~/Games/Heroic/Prefixes/Subnautica 2/drive_c/users/*/{_TAIL}", f"/mnt/*/Backup/{_TAIL}", f"/mnt/*/{_TAIL}")
SKIP = re.compile("sonar_|client_install_guid|_id$|_guid$")  # account and machine identifiers stay out of reports


def events(data):
    """(name, fields) records: length, name, length, JSON."""
    p, out = 0, []
    while p + 8 <= len(data):
        size = struct.unpack_from("<I", data, p)[0]
        if not 0 < size <= 4096 or p + 4 + size + 4 > len(data):
            p += 1
            continue
        name = data[p + 4 : p + 4 + size].rstrip(b"\0")
        length = struct.unpack_from("<I", data, p + 4 + size)[0]
        start = p + 8 + size
        body = data[start : start + length]
        if not (name.replace(b"_", b"").isalnum() and body[:1] == b"{"):
            p += 1
            continue
        try:
            out.append((name.decode(), json.loads(body.rstrip(b"\0"))))
        except ValueError:
            pass
        p = start + length
    return out


def read(path):
    data = blob(path)
    name = os.path.basename(path)
    m = {"file": name, "bytes": len(data)}
    if "offlinetelemetry" in name:
        log = events(data)
        if not log:
            raise SaveError("no events in the telemetry log")
        return dict(m, kind="log", events=[(n, {k: v for k, v in f.items() if not SKIP.search(k)}) for n, f in log])
    g = Gvas(data)
    props = g.properties()
    m.update(kind="slot" if "savegame_" in name else "settings", engine=g.engine, branch=g.branch, cls=g.class_name.split("/")[-1])
    m["values"] = [(k, v) for k, v in flatten(props) if not re.search("(?i)userid|accountid|token|guid|email", k)]
    m["compressedBlocks"] = data.count(b"\xc1\x83\x2a\x9e")
    return m


def playing(log):
    """The last event logged inside a world; the lobby and shutdown events carry no day."""
    return next((f for _, f in reversed(log) if str(f.get("day_number", "")).isdigit()), log[-1][1])


def md(m):
    title = {"log": "play log", "slot": "save slot", "settings": "settings"}[m["kind"]]
    L = [f"# Subnautica 2 {title}: {m['file']}", "", f"_Source: `{m['file']}`_", ""]
    if m["kind"] != "log":
        L += bullets([("Engine", m["engine"]), ("Game build branch", m["branch"]), ("Save class", m["cls"]), ("Size", f"{m['bytes']:,} bytes")])
        L += table(["Name", "Value"], m["values"])
        if m["compressedBlocks"]:
            L += ["## Not decoded", "", f"The world (position, inventory, base, story) is stored in {m['compressedBlocks']} Oodle-compressed "
                  "blocks, which need the game's proprietary library to unpack.", ""]
        return L
    log = m["events"]
    last = playing(log)
    L += bullets([("Events logged", len(log)), ("First event", log[0][1].get("event_time")), ("Last event", last.get("event_time")),
                  ("Latest in-game day", last.get("day_number")), ("Game mode", last.get("game_mode")), ("Map", last.get("map_name")),
                  ("Game time", duration(float(last.get("game_time_seconds", 0))))])
    L += ["## Events by type", ""] + table(["Event", "Times"], Counter(n for n, _ in log).most_common())
    common = set(log[0][1])
    rows = []
    for n, f in log:
        detail = ", ".join(f"{k}={v}" for k, v in f.items() if k not in common and v not in ("", None))
        rows.append((f.get("day_number"), f.get("time_of_day"), n, detail))
    L += ["## Every event", ""] + table(["Day", "Time of day", "Event", "Details"], rows)
    L += ["## Fields of the latest event", ""] + table(["Field", "Value"], sorted(last.items()))
    return L


def latest(files):
    newest = {}
    for f in files:
        base = os.path.basename(f)
        if "savegame_" in base or "GameTelemetry" in base:
            newest[base] = f
    return list(newest.values())


def row(m):
    if m["kind"] == "log":
        last = playing(m["events"])
        return "Play log", {"Events": len(m["events"]), "In-game day": last.get("day_number"), "Last event": last.get("event_time")}
    return f"{m['kind'].title()} {m['file'].split('_live_')[0]}", {"Bytes": m["bytes"], "Values": len(m["values"])}


def seen(m):
    return {}
