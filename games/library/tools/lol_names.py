#!/usr/bin/env python3
"""Build db/lol.json (champion, item, spell and rune names) from Riot's public Data Dragon.

  lol_names.py [version]    e.g. 16.4.1; the newest one by default"""
import json, sys, urllib.request
from pathlib import Path

CDN = "https://ddragon.leagueoflegends.com"


def get(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.load(r)


def main():
    version = sys.argv[1] if len(sys.argv) > 1 else get(f"{CDN}/api/versions.json")[0]
    data = lambda name: get(f"{CDN}/cdn/{version}/data/en_US/{name}.json")
    runes = {}
    for tree in data("runesReforged"):
        runes[str(tree["id"])] = tree["name"]
        runes.update({str(r["id"]): r["name"] for slot in tree["slots"] for r in slot["runes"]})
    out = {"version": version,
           "champions": {k.lower(): v["name"] for k, v in data("champion")["data"].items()},
           "items": {k: v["name"] for k, v in data("item")["data"].items()},
           "spells": {v["key"]: v["name"] for v in data("summoner")["data"].values()},
           "runes": runes}
    path = Path(__file__).resolve().parent.parent / "db" / "lol.json"
    path.write_text(json.dumps(out, ensure_ascii=False))
    print(f"{path}: {version}, " + ", ".join(f"{len(v)} {k}" for k, v in out.items() if k != "version"))


if __name__ == "__main__":
    main()
