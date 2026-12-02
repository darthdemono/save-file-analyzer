"""db_bb/chalice_dungeons.json from the Bloodborne Fandom wiki (CC BY-SA 3.0): for each Chalice Dungeon page, the chalices
that open it, the boss of each layer and the loot of each layer. Needs the network:
    python3 tools/gen_wiki_chalices.py db_bb
Text is facts only (names and counts); every entry keeps its page URL for attribution."""
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://bloodborne.fandom.com/api.php"
UA = {"User-Agent": "save-file-analyzer data import (github.com/darthdemono/save-file-analyzer)"}


def get(params: dict) -> dict:
    url = API + "?" + urllib.parse.urlencode({**params, "format": "json"})
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
        return json.load(r)


def link(s: str) -> str:
    return re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s).strip()


def section(text: str, name: str) -> str:
    m = re.search(r"^==\s*" + name + r"\s*==\s*$(.*?)(?=^==[^=]|\Z)", text, re.M | re.S)
    return m.group(1) if m else ""


def parse(title: str, text: str) -> dict:
    bosses = []
    for line in section(text, "Bosses").splitlines():
        m = re.match(r"\*\s*(.+?)\s*\(Layer (\d+)\)", line)
        if m:
            bosses.append({"layer": int(m.group(2)), "boss": link(m.group(1))})
    loot, cur = {}, None
    for line in section(text, "Loot").splitlines():
        m = re.match(r"'''Layer (\d+):?'''", line.strip())
        if m:
            cur = m.group(1)
            loot[cur] = []
        elif cur and line.startswith("*"):
            loot[cur].append(link(line.lstrip("* ")))
    chalices = [link(x.lstrip("* ")) for x in section(text, "Required Chalice").splitlines() if x.startswith("*")]
    return {"url": "https://bloodborne.fandom.com/wiki/" + title.replace(" ", "_"), "chalices": chalices, "bosses": bosses, "loot": loot}


def main(dest: Path):
    titles = [m["title"] for m in get({"action": "query", "list": "categorymembers", "cmtitle": "Category:Chalice Dungeons", "cmlimit": 100})["query"]["categorymembers"] if not m["title"].startswith("Category:") and m["title"] != "Chalice Dungeons"]
    out = {}
    for t in titles:
        text = get({"action": "parse", "page": t, "prop": "wikitext", "redirects": 1})["parse"]["wikitext"]["*"]
        d = parse(t, text)
        if d["bosses"]:
            out[t] = d
        time.sleep(0.3)
    doc = {"source": "Bloodborne Wiki (Fandom), CC BY-SA 3.0, https://bloodborne.fandom.com/wiki/Bloodborne_Wiki:Copyrights", "retrieved": time.strftime("%Y-%m-%d"), "dungeons": out}
    (dest / "chalice_dungeons.json").write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(len(out), "dungeons,", sum(len(v["loot"]) for v in out.values()), "layer loot lists")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
