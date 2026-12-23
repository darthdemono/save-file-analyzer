#!/usr/bin/env python3
"""Build db/frostpunk_names.json from your own Frostpunk install: names for the ids stored in saves, and the
English texts. The result holds game content, so it stays on your machine (gitignored).

Usage: python3 tools/frostpunk_names.py "<Frostpunk install folder>"
Archive layout as documented by github.com/Mystik738/frostract (MIT)."""
import collections, json, os, re, struct, sys, zlib

CLASSLIKE = re.compile(r"^(@|Frostpunk\w+$)|^\w+(Expression|Effect|Requirement|Template|Trigger|Objective|Modification|Component|Rule|Hook)\d*$")
DEFINITION = re.compile(rb"\x01([ -~]{1,90}?)\x00(?=(.{16}))", re.S)


# fallbacks, used only for ids the main pattern missed: "name, id" in template lists and "id, name" in requirements
FALLBACKS = ((re.compile(rb"(?<=\x01\x00\x00\x00)([ -~]{3,90}?)\x00(?=(.{16}))", re.S), 1, 2),
             (re.compile(rb"(?=(.{16})\x01([ -~]{3,90}?)\x00)", re.S), 2, 1))


def entries(game, name):
    with open(os.path.join(game, name + ".idx"), "rb") as fh:
        index = fh.read()
    with open(os.path.join(game, name + ".dat"), "rb") as data:
        for i in range(struct.unpack_from("<Q", index, 3)[0]):
            _, size, _, at, packed = struct.unpack_from("<4sQQQB", index, 11 + 29 * i)
            data.seek(at)
            blob = data.read(size)
            if packed:
                try:
                    blob = zlib.decompressobj(31).decompress(blob)
                except zlib.error:
                    pass
            yield blob


def language(blob):
    """{key: text} of one localisation file."""
    out, p = {}, 8
    for _ in range(struct.unpack_from("<I", blob, 4)[0]):
        n = struct.unpack_from("<H", blob, p)[0]
        key, p = blob[p + 2 : p + 2 + n].decode("latin-1"), p + 2 + n
        n = struct.unpack_from("<H", blob, p)[0]
        out[key], p = blob[p + 2 : p + 2 + 2 * n].decode("utf-16-le", "replace"), p + 2 + 2 * n
    return out


def english(game):
    for blob in entries(game, "localizations"):
        try:
            texts = language(blob)
        except (struct.error, UnicodeError):
            continue
        if texts.get("General/LongMonthNames/January") == "January":
            return texts
    raise SystemExit("no English localisation found")


def main(game):
    texts = english(game)
    found = collections.defaultdict(collections.Counter)
    shown, spare = {}, [collections.defaultdict(collections.Counter) for _ in FALLBACKS]
    for archive in ("common", "templates"):
        for blob in entries(game, archive):
            for (pattern, name_at, id_at), bucket in zip(FALLBACKS, spare):
                for m in pattern.finditer(blob):
                    name = m.group(name_at).decode("latin-1")
                    if len(set(m.group(id_at))) >= 10 and not CLASSLIKE.search(name):
                        bucket[m.group(id_at).hex()][name] += 1
            for m in DEFINITION.finditer(blob):
                guid, name = m.group(2), m.group(1).decode("latin-1")
                if len(set(guid)) < 10 or CLASSLIKE.search(name):
                    continue
                found[guid.hex()][name] += 1
                key = re.search(rb"\x01@([ -~]{3,150}?)\x00", blob[m.end() + 16 : m.end() + 200])
                if key and (text := texts.get(key.group(1).decode("latin-1"))):
                    shown.setdefault(guid.hex(), text)
    names = {}
    for bucket in (*reversed(spare), found):  # later buckets win
        names.update({g: c.most_common(1)[0][0] for g, c in bucket.items()})
    out = os.path.join(os.path.dirname(__file__), "..", "db", "frostpunk_names.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump({"names": names, "shown": shown, "texts": texts}, fh, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(names)} names, {len(shown)} display texts, {len(texts)} strings -> {os.path.normpath(out)}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
