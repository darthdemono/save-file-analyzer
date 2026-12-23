"""Ids to names and time units for Frostpunk. The table is built by tools/frostpunk_names.py from your install."""
import json, os, re

DB = os.path.join(os.path.dirname(__file__), "..", "db", "frostpunk_names.json")
UNIT = 1 << 32  # game times are 32.32 fixed point; a day is 300 units, midnight of day 1 is 0
NEVER = 9223372036854775807
_db = None


def db():
    global _db
    if _db is None:
        try:
            with open(DB, encoding="utf-8") as fh:
                _db = json.load(fh)
        except OSError:
            _db = dict(names={}, shown={}, texts={})
    return _db


def name(guid):
    """What the game shows for an id, else the developer name, else the id itself."""
    if not isinstance(guid, str) or not guid.strip("0"):
        return ""
    d = db()
    return d["shown"].get(guid) or d["names"].get(guid) or (guid[:8] if re.fullmatch("[0-9a-f]{32}", guid) else guid)


def internal(guid):
    """The developer name, which separates entries that share a display text."""
    return db()["names"].get(guid) or name(guid)


def when(t):
    if not isinstance(t, int) or not 0 < t < NEVER // 2:
        return ""
    units = t / UNIT
    return f"day {int(units // 300) + 1}, {int(units % 300 / 12.5):02d}:{int(units % 12.5 / 12.5 * 60):02d}"


def day(t):
    return int(t / UNIT // 300) + 1 if isinstance(t, int) and 0 < t < NEVER // 2 else ""


def text(key, args=()):
    """A localised string with its {placeholders} filled."""
    if not isinstance(key, str) or not key:
        return ""
    out = db()["texts"].get(key.lstrip("@"), key.split("/")[-1] if "/" in key else key)
    for a in args or []:
        parts = a.get("Value", {}).get("Texts") if isinstance(a.get("Value"), dict) else None
        words = [str(x.get("String", "")) for x in parts if isinstance(x, dict)] if isinstance(parts, list) else []
        if words:
            out = out.replace("{" + a.get("Key", "") + "}", " ".join(words))
    return re.sub(r"\|#[^|]*\|", "", out)


def pairs(value):
    return [(x.get("Key"), x.get("Value")) for x in value or [] if isinstance(x, dict)]


def num(v):
    return round(v, 3) if isinstance(v, float) else v if isinstance(v, (int, str, bool)) else ""


def dicts(value):
    return [x for x in value or [] if isinstance(x, dict)]
