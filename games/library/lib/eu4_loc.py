"""Display names from the game's own localisation files. Nothing is copied to disk; with no install, ids become words."""
import glob, os, re
from functools import lru_cache
from pathlib import Path

_DIR = "Europa Universalis IV"
INSTALLS = (f"~/Games/{_DIR}/files/game-root", f"~/.local/share/Steam/steamapps/common/{_DIR}",
            f"/mnt/*/SteamLibrary/steamapps/common/{_DIR}")
LINE = re.compile(r'^\s*([^\s:#]+):\d*\s*"(.*)"')


def words(v):
    """Game ids as words, comma lists piece by piece: naval_supplies -> Naval supplies. Other values pass through."""
    if not isinstance(v, str):
        return v
    return ", ".join(p.replace("_", " ")[:1].upper() + p.replace("_", " ")[1:] for p in v.split(", "))


def root():
    env = os.environ.get("EU4_GAME")
    for pattern in ([env] if env else INSTALLS):
        for hit in sorted(glob.glob(os.path.expanduser(pattern))):
            if os.path.isdir(os.path.join(hit, "localisation")):
                return hit
    return None


@lru_cache(maxsize=2)
def _load(game):
    out = {}
    folder = Path(game, "localisation")
    for path in [*sorted(folder.glob("*_l_english.yml")), *sorted(folder.glob("replace/**/*_l_english.yml"))]:
        for line in path.read_text("utf-8-sig", errors="replace").splitlines():
            m = LINE.match(line)
            if m:
                out[m.group(1)] = m.group(2)
    return out


def loc():
    game = root()
    return _load(game) if game else {}


def _text(key, known_, depth=0):
    def sub(m):
        inner = m.group(1)
        # VAL is a number the game fills in (and also the Valencia tag), so it is never looked up
        return _text(inner, known_, depth + 1) if inner != "VAL" and inner in known_ and depth < 3 else m.group(0)

    return re.sub(r"\$([^$|]+)\$", sub, known_[key])


def text(key, **fill):
    """The game's name for a key, else None. fill replaces placeholders such as ESTATE_NAME."""
    table = loc()
    if key not in table:
        return None
    raw = _text(key, {**table, **fill} if fill else table)
    raw = re.sub(r"§.|£[^£ ]*£", "", raw)
    # scripted words such as [Root.GetBurghersName]: show what the call asks for. The agenda province is filled in by the caller.
    raw = re.sub(r"\[(?!agenda_province)[\w.]*?\.Get(\w+?)(?:Name)?\]", lambda m: re.sub(r"(?<=[a-z])(?=[A-Z])", " ", m.group(1)), raw)
    return re.sub(r"[:\s]*[+]?\$[^$]*\$%?", "", raw).strip() or None


def name(key, **fill):
    """The game's name, else the id as words."""
    if not isinstance(key, str):
        return key
    return text(key, **fill) or words(key)


def known(value):
    """Name the comma separated pieces the game has a name for; everything else stays as it is."""
    if not isinstance(value, str):
        return value
    return ", ".join(p if p in ("yes", "no", "") else text(p) or p for p in value.split(", "))


def country(tag, custom=None):
    """"Name (TAG)", else TAG. custom: names the save itself holds (custom and colonial nations)."""
    if tag == "---":
        return "none"
    title = (custom or {}).get(tag) or text(tag)
    return f"{title} ({tag})" if title else tag
