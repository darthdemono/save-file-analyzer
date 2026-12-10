"""The closing "About this file" block and the caller-supplied setup that goes in it.

Same idea as the FromSoftware reports: what the tool read from the save stays above, and what only the caller knows (store,
launcher, game and DLC versions, mods, OS) goes in a labelled Setup list, because a save cannot know which launcher started it.
Nothing here is printed unless the caller passes --meta or --meta-json, so the browser port's output is unchanged.
"""
import json
import re
from collections import OrderedDict

LABEL = {"dlc": "DLC", "os": "OS", "cpu": "CPU", "gpu": "GPU", "ram": "RAM", "id": "ID", "url": "URL", "fps": "FPS", "title_id": "Title ID", "content_id": "Content ID"}
PATH = re.compile(r"/(CUSA\d+)/(SPRJ\d+)/")


def _key(k: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", k.strip().lower()).strip("_")


def parse_meta(pairs, path=None) -> OrderedDict:
    """KEY=VALUE pairs (a repeated key becomes a list) over an optional JSON object file."""
    meta: OrderedDict = OrderedDict()
    if path:
        loaded = json.loads(open(path, encoding="utf-8").read())
        if not isinstance(loaded, dict):
            raise ValueError(f"{path}: expected a JSON object at the top level")
        for k, v in loaded.items():
            meta[_key(k)] = v
    for pair in pairs or []:
        if "=" not in pair:
            raise ValueError(f"--meta expects key=value, got {pair!r}")
        k, v = pair.split("=", 1)
        k, v = _key(k), v.strip()
        meta[k] = (meta[k] if isinstance(meta[k], list) else [meta[k]]) + [v] if k in meta else v
    return meta


def block(facts: list[str], meta) -> list[str]:
    """The details block: facts read from the files, then the supplied setup. Empty when no metadata was given."""
    if not meta:
        return []
    out = ["", "<details>", "<summary>About this file: how it was produced, and how far to trust it</summary>", ""] + facts
    out += ["", "**Setup**  _(supplied by the caller, not read from the save, which cannot know any of it)_", ""]
    for k, v in meta.items():
        shown = " · ".join(str(x) for x in v) if isinstance(v, list) else v
        out.append(f"- **{LABEL.get(k) or k.replace('_', ' ').capitalize()}:** {shown}")
    out += ["", "> Automated dump of the save by save-file-analyzer (https://github.com/darthdemono/save-file-analyzer). The decrypted bbport save is read at "
            "fixed offsets and through the event flag store, and every reading is checked against real saves.", "", "</details>", ""]
    return out


def where(path: str) -> list[str]:
    m = PATH.search(path or "")
    return [f"- **Title ID:** {m.group(1)}", f"- **Save folder:** {m.group(2)}"] if m else []
