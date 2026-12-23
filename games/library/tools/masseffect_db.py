#!/usr/bin/env python3
"""Fetch the Mass Effect plot and item names into db/masseffect.json.

Source: KarlitosVII/trilogy-save-editor, databases/*.ron, CeCILL 2.1. The output is
their data, so keep it out of git. Run: python3 tools/masseffect_db.py [folder with the .ron files]
"""
import json, re, sys, urllib.request
from pathlib import Path

BASE = "https://raw.githubusercontent.com/KarlitosVII/trilogy-save-editor/6451f23d1fba62358328dce4e87733970f36ebf1/databases/"
OUT = Path(__file__).resolve().parent.parent / "db" / "masseffect.json"
TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|-?\d+|[A-Za-z_]\w*|[(){}\[\]:,]')


def ron(text):
    """The subset of RON these files use. Named structs drop their name; (a: 1) and {k: v} become dicts."""
    toks = [t for t in TOKEN.findall(text) if not t.startswith("//")]
    pos = 0

    def value():
        nonlocal pos
        t = toks[pos]
        pos += 1
        if t[0] == '"':
            return json.loads(t)
        if t[0].isdigit() or t[0] == "-":
            return int(t)
        if t[0].isalpha() or t[0] == "_":
            return value() if pos < len(toks) and toks[pos] in "({" else t
        close = {"(": ")", "{": "}", "[": "]"}[t]
        items, keyed = [], False
        while toks[pos] != close:
            item = value()
            if toks[pos] == ":":
                pos += 1
                keyed = True
                if isinstance(item, dict):  # a struct used as a map key, as in the item table
                    item = ",".join(str(v) for v in item.values())
                items.append((item, value()))
            else:
                items.append(item)
            if toks[pos] == ",":
                pos += 1
        pos += 1
        if keyed or t == "{":
            return dict(items)
        if t == "(" and len(items) == 1:
            return items[0]
        return items

    return value()


def groups(db):
    """[section, group, {booleans, integers, variables}] for a plot database, whatever its nesting."""
    out = []
    for section, body in db.items():
        if "booleans" in body or "integers" in body:
            out.append([section, "", body])
        else:
            out += [[section, group, cat] for group, cat in body.items()]
    return out


def main():
    def get(name):
        if len(sys.argv) > 1:
            return (Path(sys.argv[1]) / name).read_text(encoding="utf-8")
        with urllib.request.urlopen(BASE + name, timeout=60) as r:
            return r.read().decode("utf-8")

    out = {game: groups(ron(get(f"{game}_plot_db.ron"))) for game in ("me1", "me2", "me3")}
    out["me1_items"] = ron(get("me1_item_db.ron"))
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    print(f"{OUT}: " + ", ".join(f"{k} {len(v)}" for k, v in out.items()))


if __name__ == "__main__":
    main()
