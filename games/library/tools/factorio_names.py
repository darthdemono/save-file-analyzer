#!/usr/bin/env python3
"""Write db/factorio.json (the game's English names) from your own Factorio install. Not committed.

  factorio_names.py <game folder>/data [folder of mod .zip files]

Reads only the locale .cfg files."""
import glob, io, json, os, re, sys, zipfile
from pathlib import Path

SECTIONS = {"technology-name": "technology", "item-name": "item", "entity-name": "entity", "fluid-name": "fluid",
            "equipment-name": "equipment"}


def cfg(text, out):
    section = None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            section = SECTIONS.get(line[1:-1])
        elif section and "=" in line and not line.startswith(("#", ";")):
            key, value = line.split("=", 1)
            out[section].setdefault(key, value.strip())


def resolve(names):
    """Names such as "__ENTITY__lab__ productivity" point at other names."""
    def sub(m):
        kind = m.group(1).lower()
        return names.get(kind, {}).get(m.group(2)) or m.group(2).replace("-", " ")

    for table in names.values():
        for key, value in table.items():
            table[key] = re.sub(r"__(ENTITY|ITEM|FLUID|TECHNOLOGY)__(.+?)__", sub, value)


def main(data, mods=None):
    names = {s: {} for s in SECTIONS.values()}
    for f in sorted(glob.glob(os.path.join(data, "*", "locale", "en", "*.cfg"))):
        cfg(Path(f).read_text(encoding="utf-8-sig"), names)
    for f in sorted(glob.glob(os.path.join(mods, "*.zip"))) if mods else []:
        with zipfile.ZipFile(f) as z:
            for member in z.namelist():
                if re.fullmatch(r"[^/]+/locale/en/[^/]+\.cfg", member):
                    cfg(z.read(member).decode("utf-8-sig", "replace"), names)
    resolve(names)
    version = json.loads(Path(data, "base", "info.json").read_text())["version"]
    out = Path(__file__).resolve().parent.parent / "db" / "factorio.json"
    out.write_text(json.dumps({"source": f"Factorio {version} data folder and the mods' locale files",
                               "names": names}, ensure_ascii=False, sort_keys=True,
                              separators=(",", ":")) + "\n", encoding="utf-8")
    print(out, out.stat().st_size, "bytes", {k: len(v) for k, v in names.items()})


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(*sys.argv[1:3])
