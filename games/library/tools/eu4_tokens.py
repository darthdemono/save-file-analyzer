#!/usr/bin/env python3
"""Learn EU4's binary field names from your own saves and write db/eu4_tokens.json (local file, not committed).

Binary saves store field names as 16-bit ids; text saves spell them out. Both are written by the same code in the
same order, so lining the two trees up reveals which id means which name. Needs at least one text save
(non-ironman, "compress" off or a debug save) and a few binary ones.

usage: eu4_tokens.py SAVE_OR_FOLDER..."""
import collections, glob, json, os, re, sys, time, zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib import paradox as P

DATE = re.compile(r"^-?\d{1,4}\.\d{1,2}\.\d{1,2}$")
NUMBER = re.compile(r"^-?\d+(\.\d+)?$")
OUT = Path(__file__).resolve().parent.parent / "db" / "eu4_tokens.json"
LIMIT = 4  # blocks of one kind compared per save pair
DEADLINE = [0.0]  # end of the time budget of the current save pair
BUDGET = 25  # seconds per save pair and round


def documents(path):
    """{part: parser} for one save."""
    with open(path, "rb") as fh:
        head = fh.read(6)
    if head[:2] == b"PK":
        z = zipfile.ZipFile(path)
        parts = {n: z.read(n) for n in z.namelist() if n in ("meta", "gamestate")}
    else:
        parts = {"gamestate": Path(path).read_bytes()}
    return {n: (P.Binary(d, start=6) if d[:6] == b"EU4bin" else P.Text(d, start=6)) for n, d in parts.items()}


def shape(v):
    if isinstance(v, P.Block):
        return "block"
    if isinstance(v, bool) or v in ("yes", "no"):
        return "bool"
    if isinstance(v, int) and 43_000_000 < v < 80_000_000:
        return "date"
    if isinstance(v, (int, float)):
        return "number"
    if DATE.match(v):
        return "date"
    return "number" if NUMBER.match(v) else "text"


def same(a, b):
    """Do a binary value and a text value say the same thing?"""
    if isinstance(a, P.Block) or isinstance(b, P.Block):
        return False
    if isinstance(a, bool):
        return b == ("yes" if a else "no")
    if shape(a) == "date" and isinstance(a, int):
        return P.date(a) == b
    if isinstance(a, (int, float)):
        return bool(NUMBER.match(b)) and abs(float(b) - a) < 0.002
    return a == b


def keys_kind(doc, block):
    """What a block is keyed by, from its first entry: country tags, numbers, names or nothing (a list)."""
    memo = doc.__dict__.setdefault("kinds", {})
    if block not in memo:
        memo[block] = _keys_kind(doc, block)
    return memo[block]


def _keys_kind(doc, block):
    first = doc.items(P.Block((block[0], min(block[1], block[0] + 600))))[:1]
    if not first or first[0][0] is None:
        return "list"
    key = str(first[0][0])
    if not isinstance(first[0][0], P.Tok) and re.match(r"^(---|[A-Z][A-Z0-9]{2})$", key):
        return "tags"
    return "numbers" if NUMBER.match(key) else "names"


def dated(key):
    """History entries are keyed by date, which differs between campaigns: all date keys count as one key."""
    return isinstance(key, int) and 43_000_000 < key < 80_000_000 or isinstance(key, str) and bool(DATE.match(key))


def score(bk, bv, tk, tv, bdoc, tdoc):
    if dated(bk) or dated(tk):
        return 2 if dated(bk) and dated(tk) and shape(bv) == shape(tv) else 0
    if isinstance(bk, P.Tok):
        if tk is None or NUMBER.match(tk) or shape(bv) != shape(tv):
            return 0
        if isinstance(bv, P.Block):
            kind = keys_kind(bdoc, bv)
            return 0 if kind != keys_kind(tdoc, tv) else 6 if kind == "tags" else 3 if kind == "numbers" else 1
        return 4 if same(bv, tv) and shape(tv) != "bool" else 1
    if (bk is None) != (tk is None) or (bk is not None and str(bk) != tk):
        return 0
    if shape(bv) != shape(tv):
        return 0
    return 5 if bk is not None else 3 if same(bv, tv) else 0.5


def match(b, t, bdoc, tdoc):
    """Best order-preserving pairing of two item lists."""
    n, m = len(b), len(t)
    table = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            s = score(*b[i], *t[j], bdoc, tdoc)
            best = max(table[i + 1][j], table[i][j + 1])
            table[i][j] = max(best, table[i + 1][j + 1] + s) if s else best
    i = j = 0
    while i < n and j < m:
        s = score(*b[i], *t[j], bdoc, tdoc)
        if s and table[i][j] == table[i + 1][j + 1] + s:
            yield b[i], t[j], s
            i, j = i + 1, j + 1
        elif table[i + 1][j] >= table[i][j + 1]:
            i += 1
        else:
            j += 1


def thin(items):
    """Keep a few of each repeated key, so long runs (hundreds of rebel factions) do not push the rest out of reach."""
    if sum(1 for k, _ in items if k is not None and not isinstance(k, P.Tok) and NUMBER.match(str(k))) > 40:
        return items[:600]
    count, out = collections.Counter(), []
    for k, v in items:
        same_key = "@date" if dated(k) else k
        count[same_key] += 1
        if k is None or count[same_key] <= (60 if same_key == "@date" else 6):
            out.append((k, v))
    return out[:600]


def align(bdoc, bblock, tdoc, tblock, votes, seen, depth=0, parent="root"):
    if time.time() > DEADLINE[0]:
        return
    b, t = bdoc.items(bblock), tdoc.items(tblock)
    literal = {str(k): (k, v) for k, v in b if k is not None and not isinstance(k, P.Tok) and not dated(k)}
    if len(literal) > 40:  # keyed tables such as countries: join on the key itself
        pairs = [(literal[k], (k, v), 5) for k, v in t if k in literal and isinstance(v, P.Block)]
        # the largest entries carry the most fields (a played nation, not an empty tag)
        pairs.sort(key=lambda p: -(p[1][1][1] - p[1][1][0]))
        pairs = pairs[:14]
    else:
        pairs = match(thin(b), thin(t), bdoc, tdoc)
    for (bk, bv), (tk, tv), s in pairs:
        if isinstance(bk, P.Tok):
            votes[int(bk)][tk] += s
        if isinstance(bv, P.Tok) and tv is not None and not isinstance(tv, P.Block) and re.match(r"^[a-z][a-z0-9_]*$", tv):
            votes[int(bv)][tv] += 0.5
        if isinstance(bv, P.Block) and isinstance(tv, P.Block) and depth < 7:
            # one budget for all country tags and province numbers, not one per key
            keyed = tk and (NUMBER.match(tk) or re.match(r"^(---|[A-Z][A-Z0-9]{2})$", tk))
            label = (parent, "#" if keyed else "@date" if dated(tk) else tk)
            seen[label] += 1
            if seen[label] <= (60 if label[1] == "@date" else 12 if keyed else LIMIT):
                align(bdoc, bv, tdoc, tv, votes, seen, depth + 1, label[1])


def learn(texts, binaries):
    names = {int(k): v for k, v in json.loads(OUT.read_text()).items()} if OUT.exists() else {}
    for round_ in range(3):
        votes = collections.defaultdict(collections.Counter)
        for tpath, tdocs in texts:
            for bpath, bdocs in binaries:
                for part in tdocs.keys() & bdocs.keys():
                    bdocs[part].names = names
                    DEADLINE[0] = time.time() + BUDGET
                    align(bdocs[part], bdocs[part].root, tdocs[part], tdocs[part].root, votes, collections.Counter())
        claimed = {}
        for token, counter in votes.items():
            name, weight = counter.most_common(1)[0]
            if weight >= 2 and weight >= 0.55 * sum(counter.values()) and weight > claimed.get(name, (0, 0))[1]:
                claimed[name] = (token, weight)
        names = {**names, **{token: name for name, (token, _) in claimed.items() if name not in names.values()}}
        OUT.parent.mkdir(exist_ok=True)
        OUT.write_text(json.dumps({str(k): v for k, v in sorted(names.items())}, separators=(",", ":")))
        print(f"round {round_ + 1}: {len(names)} field ids named", flush=True)
    return names


def main(args):
    files = []
    for a in args:
        files += [a] if os.path.isfile(a) else glob.glob(os.path.join(glob.escape(a), "**", "*.eu4"), recursive=True)
    texts, binaries = [], []
    for f in sorted(files, key=os.path.getmtime, reverse=True):
        docs = documents(f)
        bucket = binaries if any(d.binary for d in docs.values()) else texts
        if len(bucket) < (5 if bucket is texts else int(os.environ.get("EU4_BINARIES", 4))):
            bucket.append((f, docs))
    if not texts or not binaries:
        sys.exit("need at least one text save and one binary save")
    print(f"learning from {len(texts)} text and {len(binaries)} binary saves", flush=True)
    names = learn(texts, binaries)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({str(k): v for k, v in sorted(names.items())}, separators=(",", ":")))
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main(sys.argv[1:])
