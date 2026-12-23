#!/usr/bin/env python3
"""Learn EU4's binary field names from your own saves and write db/eu4_tokens.json (local file, not committed).

Binary saves store field names as 16-bit ids; text saves spell them out. Both are written by the same code in the
same order, so lining the two trees up reveals which id means which name. Needs at least one text save
(non-ironman, "compress" off or a debug save) and a few binary ones.

usage: eu4_tokens.py SAVE_OR_FOLDER..."""
import collections, difflib, glob, json, os, re, sys, time, zipfile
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


def label(doc, k):
    if k is None:
        return None
    return "tok:%d" % int(k) if isinstance(k, P.Tok) else "@date" if dated(k) else str(k)


def anchor(doc, block):
    """What identifies the same record in two saves: a relation's parties and start, or a block's first word."""
    items = doc.items(block)
    d = {str(k): v for k, v in items if k is not None}
    if "first" in d and "second" in d:
        return (str(d["first"]), str(d["second"]), str(P.date(d["start_date"]) if isinstance(d.get("start_date"), int) else d.get("start_date")))
    head = next((v for _, v in items if isinstance(v, str) and not isinstance(v, P.Tok)), None)
    return str(head) if head else None


def walk(bdoc, bblock, tdoc, tblock, votes, names, depth=0):
    """Line up the keys of one record. Named keys are fixed points; equally long runs between them map one to one."""
    b, t = bdoc.items(bblock), tdoc.items(tblock)
    bkeys = [label(bdoc, k) for k, _ in b]
    tkeys = [label(tdoc, k) for k, _ in t]
    pairs = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, bkeys, tkeys, autojunk=False).get_opcodes():
        if op == "equal" or op == "replace" and i2 - i1 == j2 - j1:
            for (bk, bv), (tk, tv) in zip(b[i1:i2], t[j1:j2]):
                if isinstance(bv, P.Tok) and tv in ("yes", "no") and label(bdoc, bk) == label(tdoc, tk):
                    votes[int(bv)][tv] += 1  # words used as values, such as yes and no
                if shape(bv) != shape(tv):
                    continue
                if isinstance(bk, P.Tok):
                    if tk is None or NUMBER.match(str(tk)) or dated(tk):
                        continue
                    votes[int(bk)][str(tk)] += 1
                pairs.append((bk, bv, tv))
    if depth > 4:
        return
    done = collections.Counter()
    for bk, bv, tv in pairs:
        if isinstance(bv, P.Block) and not dated(bk):
            done[label(bdoc, bk)] += 1
            if done[label(bdoc, bk)] <= 40:
                walk(bdoc, bv, tdoc, tv, votes, names, depth + 1)


def by_key(doc, block):
    return {str(k): v for k, v in doc.items(block) if k is not None and isinstance(v, P.Block)}


def past(doc, country):
    """{(date, key): value} of one country's history; what happened before the start is the same in every campaign."""
    out = {}
    history = by_key(doc, country).get("history")
    for k, v in doc.items(history) if history else []:
        if isinstance(v, P.Block) and dated(k):
            stamp = P.date(k) if isinstance(k, int) else str(k)
            out.update({(stamp, str(kk)): vv for kk, vv in doc.items(v) if kk is not None})
        elif k is not None:
            out[("", str(k))] = v
    return out


def by_position(texts, binaries, names):
    """A second method that needs no scoring: find the same country, trade node or relation in a text and a binary save."""
    votes = collections.defaultdict(collections.Counter)
    for tpath, tdocs in texts:
        tdoc = tdocs["gamestate"]
        ttop = by_key(tdoc, tdoc.root)
        for bpath, bdocs in binaries:
            bdoc = bdocs["gamestate"]
            bdoc.names = names
            btop = {}
            for k, v in bdoc.items(bdoc.root):
                btop.setdefault(str(k), v)
            tc, bc = by_key(tdoc, ttop["countries"]), by_key(bdoc, btop["countries"])
            both = sorted(set(tc) & set(bc), key=lambda x: -(bc[x][1] - bc[x][0]))[:40]
            for tag in both:
                walk(bdoc, bc[tag], tdoc, tc[tag], votes, names, 1)
            for tag in set(tc) & set(bc):  # values that are names themselves, such as a government or a culture
                ours = past(tdoc, tc[tag])
                for key, value in past(bdoc, bc[tag]).items():
                    other = ours.get(key)
                    if isinstance(value, P.Tok) and isinstance(other, str) and re.match(r"^[a-z][a-z0-9_]*$", other):
                        votes[int(value)][other] += 1
            nodes = lambda d, top: {anchor(d, v): v for _, v in d.items(top["trade"]) if isinstance(v, P.Block)}
            tn, bn = nodes(tdoc, ttop), nodes(bdoc, btop)
            for name in set(tn) & set(bn):
                walk(bdoc, bn[name], tdoc, tn[name], votes, names, 2)
            relations = collections.defaultdict(list)
            for k, v in tdoc.items(ttop["diplomacy"]):
                relations[anchor(tdoc, v)].append((str(k), v))
            for k, v in bdoc.items(btop["diplomacy"]):
                same_parties = relations.get(anchor(bdoc, v), [])
                if len(same_parties) == 1:  # one relation between them from that day: it has to be this one
                    if isinstance(k, P.Tok):
                        votes[int(k)][same_parties[0][0]] += 1
                    walk(bdoc, v, tdoc, same_parties[0][1], votes, names, 4)
    claimed = {}
    for token, counter in votes.items():
        name, weight = counter.most_common(1)[0]
        if weight >= 3 and weight >= 0.8 * sum(counter.values()) and weight > claimed.get(name, (0, 0))[1]:
            claimed[name] = (token, weight)
    names = dict(names)
    for name, (token, _) in claimed.items():
        if token in names:
            continue
        holders = [i for i, n in names.items() if n == name]
        if any(votes.get(i) and votes[i].most_common(1)[0][0] == name for i in holders):
            continue
        for i in holders:  # the first method guessed this name for another id; matching records is stronger evidence
            del names[i]
        names[token] = name
    return names


def relation_kinds(docs, names=None):
    """{kind: (how often, its usual field names)} over the diplomacy blocks of several saves."""
    seen = collections.defaultdict(collections.Counter)
    for doc in docs:
        if names is not None:
            doc.names = names
        for k, v in doc.items(doc.root):
            if str(k) == "diplomacy":
                for kind, block in doc.items(v):
                    seen[kind][frozenset(str(f) for f, _ in doc.items(block))] += 1
    return {kind: (sum(c.values()), c.most_common(1)[0][0]) for kind, c in seen.items()}


def by_shape(texts, binaries, names):
    """Relation kinds that no two campaigns share: told apart by which fields they carry and how common they are."""
    text = relation_kinds([d["gamestate"] for _, d in texts])
    binary = relation_kinds([d["gamestate"] for _, d in binaries], names)
    # a relation name learned elsewhere but never seen as a relation was learned wrong: free it
    seen = {str(k) for k in binary if not isinstance(k, P.Tok)}
    names = dict(names)
    taken = set(seen)
    for fields in {f for _, f in binary.values()}:
        while True:
            ours = sorted(((n, int(k)) for k, (n, f) in binary.items()
                           if f == fields and isinstance(k, P.Tok) and int(k) not in names), reverse=True)
            theirs = sorted(((n, str(k)) for k, (n, f) in text.items() if f == fields and str(k) not in taken), reverse=True)
            clear = lambda rows: len(rows) == 1 or rows[0][0] > 5 * rows[1][0]  # one clear leader
            if not (ours and theirs and clear(ours) and clear(theirs)):
                break
            names = {i: n for i, n in names.items() if n != theirs[0][1]}
            names[ours[0][1]] = theirs[0][1]
            taken.add(theirs[0][1])
    return names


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
    campaigns = set()  # binary saves are taken one per campaign: different campaigns show different fields
    for f in sorted(files, key=os.path.getmtime, reverse=True):
        docs = documents(f)
        if not any(d.binary for d in docs.values()):
            if len(texts) < 5:
                texts.append((f, docs))
            continue
        if len(texts) >= 5 and len(binaries) >= 6:
            break
        campaign = re.split(r"[ _\d]", os.path.basename(f))[0]
        if len(binaries) < 6 and campaign not in campaigns:
            campaigns.add(campaign)
            binaries.append((f, docs))
    if not texts or not binaries:
        sys.exit("need at least one text save and one binary save")
    print(f"learning from {len(texts)} text and {len(binaries)} binary saves", flush=True)
    names = learn(texts, binaries)
    for round_ in range(3):
        before = len(names)
        names = by_position(texts, binaries, names)
        print(f"by position, round {round_ + 1}: {len(names)} field ids named", flush=True)
        if len(names) == before:
            break
    names = by_shape(texts, binaries, names)
    print(f"by field set: {len(names)} field ids named", flush=True)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({str(k): v for k, v in sorted(names.items())}, separators=(",", ":")))
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main(sys.argv[1:])
