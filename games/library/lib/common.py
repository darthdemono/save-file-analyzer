"""Shared helpers: binary cursor, Markdown tables, save discovery, combined report (charts, journey, history)."""
import glob, math, os, re, struct, time, zipfile


class SaveError(Exception):
    pass


class Cur:
    """Little-endian cursor over bytes. Raises SaveError instead of reading past the end."""

    def __init__(self, data, pos=0):
        self.d, self.p = data, pos

    def raw(self, n):
        if n < 0 or self.p + n > len(self.d):
            raise SaveError(f"read of {n} bytes at {self.p} passes the end ({len(self.d)})")
        out = self.d[self.p : self.p + n]
        self.p += n
        return out

    def u(self, fmt):
        return struct.unpack("<" + fmt, self.raw(struct.calcsize(fmt)))[0]

    def u8(self): return self.u("B")
    def u16(self): return self.u("H")
    def u32(self): return self.u("I")
    def u64(self): return self.u("Q")
    def i32(self): return self.u("i")
    def f32(self): return self.u("f")
    def done(self): return self.p >= len(self.d)

    def wstr(self):
        return self.raw(self.u16()).decode("utf-8", "replace")


def n(v):
    if v is None:
        return "unknown"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, float):
        return f"{int(v):,}" if v.is_integer() else f"{v:,.2f}"
    if isinstance(v, int):
        return f"{v:,}"
    return str(v).replace("|", "/").replace("\n", " ")


def plain(v, sign=False, comma=True):
    """A number with no exponent: 2700000 not 2.7e+06, 0.00001 not 1e-05."""
    if v == 0 or v != v:
        return "0"
    d = 6 if abs(v) >= 1e-3 else min(30, 3 - math.floor(math.log10(abs(v))))
    s = f"{v:{'+' if sign else ''}{',' if comma else ''}.{d}f}"
    return s.rstrip("0").rstrip(".") if "." in s else s


def table(head, rows):
    if not rows:
        return ["_none_", ""]
    nought = lambda r: len(head) == 2 and type(r[1]) in (int, float) and r[1] == 0
    zero = [r[0] for r in rows if nought(r)]
    if len(zero) >= 5:
        rows = [r for r in rows if not nought(r)]
    else:
        zero = []
    keep = [0] + [i for i in range(1, len(head)) if any(r[i] not in (None, "") for r in rows)]
    out = []
    if rows:
        out = ["| " + " | ".join(head[i] for i in keep) + " |", "|" + "---|" * len(keep)]
        out += ["| " + " | ".join("-" if r[i] is None else n(r[i]) for i in keep) + " |" for r in rows] + [""]
    if zero:
        out += [f"Zero: {', '.join(n(z) for z in zero)}.", ""]
    return out


def bullets(pairs):
    return [f"- **{k}:** {n(v)}" for k, v in pairs if v not in (None, "", [])] + [""]


def when(ts):
    return time.strftime("%d-%m-%Y %H:%M", time.localtime(ts)) if ts else "unknown"


def duration(seconds):
    s = int(seconds)
    return f"{s // 3600}h {s % 3600 // 60:02d}m"


def split(path):
    """"a.zip!member" -> ("a.zip", "member"); plain paths have no member."""
    head, sep, member = path.partition(".zip!")
    return (head + ".zip", member) if sep else (path, None)


def blob(path):
    real, member = split(path)
    if member is None:
        with open(real, "rb") as fh:
            return fh.read()
    with zipfile.ZipFile(real) as z:
        return z.read(member)


def mtime(path):
    real, member = split(path)
    if member is None:
        return os.path.getmtime(real)
    with zipfile.ZipFile(real) as z:
        return time.mktime(z.getinfo(member).date_time + (0, 0, -1))


def base(path):
    real, member = split(path)
    if os.path.basename(real) == "level.dat":  # Minecraft: the world folder is the save
        return os.path.basename(os.path.dirname(real))
    return os.path.basename(real) + ("!" + member if member else "")


def find(roots, suffixes):
    """Every file with one of the suffixes under the root patterns, oldest first, same file once."""
    seen, out = set(), []
    # Heroic keeps either one shared default prefix or one per game, so look in both
    for pat in dict.fromkeys(p for r in roots for p in (r, r.replace("/Prefixes/default/*/", "/Prefixes/*/"))):
        for root in glob.glob(os.path.expanduser(pat)):
            walk = [(os.path.dirname(root), [], [os.path.basename(root)])] if os.path.isfile(root) else os.walk(root)
            for d, _, files in walk:
                for f in files:
                    p = os.path.join(d, f)
                    if not f.lower().endswith(tuple(s.lower() for s in suffixes)):
                        continue
                    st = os.stat(p)
                    key = (f, st.st_size, int(st.st_mtime))
                    if key not in seen:
                        seen.add(key)
                        out.append(p)
    return sorted(out, key=mtime)


def scalar(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def chart(title, labels, values, axis="save, oldest first"):
    step = max(1, len(values) // 40)  # mermaid cannot draw hundreds of points; keep about forty, newest included
    pick = sorted({*range(0, len(values), step), len(values) - 1})
    top = max(abs(values[i]) for i in pick)
    e = 0  # power of ten divided out, so mermaid never sees exponent notation
    if top >= 1e7:
        e = 6 if top < 1e9 else 9 if top < 1e12 else 12 if top < 1e15 else 3 * (math.floor(math.log10(top)) // 3)
    suffix = {0: "", 6: " (millions)", 9: " (billions)", 12: " (trillions)"}.get(e, f" (x 10^{e})")
    return ["```mermaid", "xychart-beta", f'  title "{title}{suffix}"', f'  x-axis "{axis}" [' + ", ".join(str(labels[i]) for i in pick) + "]",
            "  line [" + ", ".join(plain(values[i] / 10 ** e, comma=False) for i in pick) + "]", "```", ""]


def journey(rows):
    """One box per stretch of saves in which no tracked column moved, joined in time order."""
    stretches = []
    for t, _, cols in rows:
        if stretches and stretches[-1][2] == cols:
            stretches[-1][1], stretches[-1][3] = t, stretches[-1][3] + 1
        else:
            stretches.append([t, t, cols, 1])
    return stretches


def stretch_table(head, stretches):
    body = [[when(a) + (f" to {when(b)}" if count > 1 else ""), count, *[cols.get(h) for h in head]] for a, b, cols, count in stretches]
    return table(["When (file time)", "Saves", *head], body)


def run_section(run, rows, firsts, alone=False):
    """What changed over one run. Nothing when nothing did, unless it is the only run."""
    head = list(dict.fromkeys(k for r in rows for k in r[2]))
    stretches = journey(rows)
    L = []
    if len(stretches) > 1:
        changed = []
        for h in head:
            first, last = rows[0][2].get(h), rows[-1][2].get(h)
            if first != last:
                delta = scalar(first) is not None and scalar(last) is not None
                changed.append((h, first, last, plain(last - first, sign=True) if delta else ""))
        L += ["### From first save to last", ""] + table(["Figure", "First", "Last", "Change"], changed)
    if len(stretches) > 2:
        labels = range(1, len(rows) + 1)  # dates repeat, and mermaid merges equal labels
        charts = []
        for h in head:
            if "#" in h:  # a save or slot number is a label, not a quantity
                continue
            values = [scalar(r[2].get(h)) for r in rows]
            if None not in values and len(set(values)) > 1:
                charts += chart(h, labels, values)
            if charts.count("xychart-beta") == 6:
                break
        if charts:
            L += ["### Over time", ""] + charts
        if len(stretches) <= 40:
            L += ["### Journey", "", "```mermaid", "flowchart TD"]
            for i, (a, b, cols, count) in enumerate(stretches):
                facts = "<br/>".join(f"{h} {n(v)}".replace('"', "'") for h, v in list(cols.items())[:4] if v not in (None, ""))
                L.append(f'  n{i}["{when(a)}<br/>{count} save{"s" if count > 1 else ""}<br/>{facts}"]')
            L += [f"  n{i} --> n{i + 1}" for i in range(len(stretches) - 1)] + ["```", ""]
    if len(stretches) > 2 or (alone and not L):
        L += ["### Progression", ""] + stretch_table(head, stretches)
    start = rows[0][1]
    for cat, names in firsts.items():
        new = [(name, when(t), f) for name, (t, f) in sorted(names.items(), key=lambda kv: (kv[1][0], str(kv[0]))) if f != start]
        if new:
            L += [f"### {cat}: {len(new)} new since the first save", ""] + table([cat, "First seen", "In save"], new)
    if not L:
        return []
    return [f"## {run}", "", f"{len(rows)} save{'s' if len(rows) != 1 else ''}, {when(rows[0][0])} to {when(rows[-1][0])}.", ""] + L


def overview(ordered):
    """One row per run with the figures of its newest save, newest run first; runs with other columns get their own table."""
    kinds = {}
    for run, rows in reversed(ordered):
        cols = rows[-1][2]
        kinds.setdefault(tuple(cols), []).append((run, len(rows), when(rows[-1][0]), *cols.values()))
    L = ["## Runs at a glance", ""]
    for head, body in kinds.items():
        L += table(["Run", "Saves", "Last saved", *head], body)
    return L


def combined(reader, paths, parts=None):
    """One document over many saves: per run, what changed, charts, a journey, progression and first appearances.
    reader.row(model) -> (run name, {column: value}); reader.seen(model) -> {category: names}.
    A reader whose files are separate matches rather than one save over time brings its own history(paths).
    A dict passed as parts receives "runs" ({run: newest file}, newest run first) and "overview" (left out of the text)."""
    if hasattr(reader, "history"):
        return reader.history(paths)
    runs, firsts, newest_of, failed, newest = {}, {}, {}, [], None
    for path in paths:
        try:
            m = reader.read(path)
        except (SaveError, OSError, ValueError, KeyError, IndexError, struct.error) as e:
            failed.append((base(path), str(e)[:160]))
            continue
        mt = mtime(path)
        run, cols = reader.row(m)
        runs.setdefault(run, []).append((mt, base(path), cols))
        if run not in newest_of or mt >= newest_of[run][0]:
            newest_of[run] = (mt, path)
        for cat, names in reader.seen(m).items():
            seen = firsts.setdefault(run, {}).setdefault(cat, {})
            for name in names:
                seen.setdefault(name, (mt, base(path)))
        newest = (mt, path, run)
    if not newest:
        raise SaveError("no readable save: " + "; ".join(f"{a}: {b}" for a, b in failed[:5]))
    for rows in runs.values():
        rows.sort(key=lambda r: r[0])
    ordered = sorted(runs.items(), key=lambda kv: kv[1][-1][0])
    L = [f"# {reader.NAME}: history of every save", ""]
    L += bullets([("Saves read", sum(map(len, runs.values()))), ("Saves not readable", len(failed)),
                  ("Runs", len(runs)), ("Newest save", f"{base(newest[1])} ({when(newest[0])})")])
    if parts is not None:
        parts["runs"] = {run: newest_of[run][1] for run, _ in reversed(ordered)}
        parts["overview"] = overview(ordered) if len(runs) > 1 else []
    elif len(runs) > 1:
        L += overview(ordered)
    for run, rows in reversed(ordered):
        L += run_section(run, rows, firsts.get(run, {}), alone=len(runs) == 1)
    if failed:
        L += ["## Not readable", ""] + table(["File", "Why"], failed)
    return "\n".join(L).rstrip() + "\n"


_SECTION = re.compile(r"^(#{1,5}) (.+?)\s*$")


def _in_code(lines):
    """For each line: True inside a fenced block, the fence lines included."""
    out, inside = [], False
    for ln in lines:
        if ln.lstrip().startswith("```"):
            inside = not inside
            out.append(True)
        else:
            out.append(inside)
    return out


def _anchor(text):
    """GitHub heading anchor: lower case, letters, digits, spaces, - and _ only, spaces to -."""
    return re.sub(r"[^\w\- ]", "", text.lower()).replace(" ", "-")


def drop_sections(text, names):
    """The document without the named headings and everything under them ("Armies (3)" matches "Armies")."""
    out, skip = [], 0
    for line in text.split("\n"):
        m = _SECTION.match(line)
        if m and (not skip or len(m[1]) <= skip):
            skip = len(m[1]) if re.sub(r" \(.*\)$", "", m[2]) in names else 0
        if not skip:
            out.append(line)
    return "\n".join(out)


def tidy(text):
    """Finished document: empty sections go into one 'Nothing recorded' list; 10 or more ## headings get a Contents list."""
    lines = text.rstrip("\n").split("\n")
    code = _in_code(lines)
    keep, removed = [True] * len(lines), []
    for i, ln in reversed(list(enumerate(lines))):  # inner sections first, so a parent of empty ones empties too
        m = _SECTION.match(ln)
        if code[i] or not m or len(m.group(1)) < 2:
            continue
        nxt = next((k for k in range(i + 1, len(lines)) if lines[k].strip()), None)
        if nxt is None or code[nxt] or lines[nxt].strip() != "_none_":
            continue
        after = next((k for k in range(nxt + 1, len(lines)) if lines[k].strip() and keep[k]), len(lines))
        h = None if after == len(lines) or code[after] else _SECTION.match(lines[after])
        if after == len(lines) or (h and len(h.group(1)) <= len(m.group(1))):
            for k in range(i, after):
                keep[k] = False
            removed.insert(0, m.group(2))
    lines = [ln for ln, k in zip(lines, keep) if k]
    while lines and not lines[-1].strip():
        lines.pop()
    have = {m.group(2) for ln in lines if (m := _SECTION.match(ln))}  # filled elsewhere, say for another character
    if removed := [name for name in dict.fromkeys(removed) if name not in have]:
        lines += ["", "## Nothing recorded", "", ", ".join(removed)]
    code = _in_code(lines)
    h2 = [k for k, ln in enumerate(lines) if not code[k] and ln.startswith("## ")]
    if len(h2) >= 10:
        first = next(k for k in h2 if lines[k] != "## About this file")
        lines[first:first] = ["## Contents", "", "@@CONTENTS@@", ""]
        code = _in_code(lines)
        seen, items = {}, []
        listing = True  # the timeline repeats every run's name: one link stands for all of it
        for k, ln in enumerate(lines):
            if not code[k] and ln == "# Part 2: timeline":
                items.append("- [Part 2: timeline](#part-2-timeline)")
                listing = False
            m = None if code[k] else _SECTION.match(ln)
            if not m:
                continue
            s = _anchor(m.group(2))
            seen[s] = seen.get(s, 0) + 1
            anchor = s if seen[s] == 1 else f"{s}-{seen[s] - 1}"
            if listing and m.group(1) == "##" and k != first:
                items.append(f"- [{m.group(2)}](#{anchor})")
        p = lines.index("@@CONTENTS@@")
        lines[p:p + 1] = items
    return "\n".join(lines) + "\n"
