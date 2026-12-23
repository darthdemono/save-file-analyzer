"""Shared helpers: binary cursor, Markdown tables, save discovery, combined report (charts, journey, history)."""
import glob, os, struct, time, zipfile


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


def table(head, rows):
    if not rows:
        return ["_none_", ""]
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    return out + ["| " + " | ".join(n(c) for c in r) + " |" for r in rows] + [""]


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
    for pat in roots:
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
    return ["```mermaid", "xychart-beta", f'  title "{title}"', f'  x-axis "{axis}" [' + ", ".join(str(labels[i]) for i in pick) + "]",
            "  line [" + ", ".join(f"{values[i]:.6g}" for i in pick) + "]", "```", ""]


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


def run_section(run, rows, firsts):
    head = list(dict.fromkeys(k for r in rows for k in r[2]))
    stretches = journey(rows)
    L = [f"## {run}", "", f"{len(rows)} save{'s' if len(rows) != 1 else ''}, {when(rows[0][0])} to {when(rows[-1][0])}.", ""]
    if len(rows) > 1:
        changed = []
        for h in head:
            first, last = rows[0][2].get(h), rows[-1][2].get(h)
            if first != last:
                delta = scalar(first) is not None and scalar(last) is not None
                changed.append((h, first, last, f"{last - first:+,.6g}" if delta else ""))
        L += ["### From first save to last", ""] + table(["Figure", "First", "Last", "Change"], changed)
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
    if 2 < len(stretches) <= 40:
        L += ["### Journey", "", "```mermaid", "flowchart TD"]
        for i, (a, b, cols, count) in enumerate(stretches):
            facts = "<br/>".join(f"{h} {n(v)}".replace('"', "'") for h, v in list(cols.items())[:4] if v not in (None, ""))
            L.append(f'  n{i}["{when(a)}<br/>{count} save{"s" if count > 1 else ""}<br/>{facts}"]')
        L += [f"  n{i} --> n{i + 1}" for i in range(len(stretches) - 1)] + ["```", ""]
    L += ["### Progression", "", "Saves in which none of these figures moved share a row.", ""] + stretch_table(head, stretches)
    start = rows[0][1]
    for cat, names in firsts.items():
        if not names:
            continue
        new = [(name, when(t), f) for name, (t, f) in sorted(names.items(), key=lambda kv: (kv[1][0], str(kv[0]))) if f != start]
        L += [f"### {cat}: {len(names)} seen", "", f"{len(names) - len(new)} already present in the first save.", ""]
        if new:
            L += table([cat, "First seen", "In save"], new)
    return L


def combined(reader, paths):
    """One document over many saves: per run, what changed, charts, a journey, progression and first appearances.
    reader.row(model) -> (run name, {column: value}); reader.seen(model) -> {category: names}.
    A reader whose files are separate matches rather than one save over time brings its own history(paths)."""
    if hasattr(reader, "history"):
        return reader.history(paths)
    runs, firsts, failed, newest = {}, {}, [], None
    for path in paths:
        try:
            m = reader.read(path)
        except (SaveError, OSError, ValueError, KeyError, IndexError, struct.error) as e:
            failed.append((base(path), str(e)[:160]))
            continue
        mt = mtime(path)
        run, cols = reader.row(m)
        runs.setdefault(run, []).append((mt, base(path), cols))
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
    L += ["A save carries no promise about when something happened: a thing is dated to the first save it appears in.", ""]
    if len(runs) > 1:
        L += ["## Runs at a glance", ""]
        L += table(["Run", "Saves", "First save", "Last save"],
                   [(run, len(rows), when(rows[0][0]), when(rows[-1][0])) for run, rows in ordered])
    for run, rows in ordered:
        L += run_section(run, rows, firsts.get(run, {}))
    if failed:
        L += ["## Not readable", ""] + table(["File", "Why"], failed)
    return "\n".join(L).rstrip() + "\n"
