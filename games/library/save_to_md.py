#!/usr/bin/env python3
"""Read a game's saves into Markdown or JSON.

  save_to_md.py <game>                      newest save found on this machine
  save_to_md.py <game> FILE [-o out.md]     one save (out.json writes JSON)
  save_to_md.py <game> FOLDER... [-o ...]   every save under the folders, as one history
  save_to_md.py <game> --publish DIR        write <game>_playthrough.md and (combined).md into DIR
"""
import argparse, importlib, json, os, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.common import SaveError, base, bullets, combined, drop_sections, find, mtime, split, tidy, when

GAMES = sorted(p.stem for p in (Path(__file__).parent / "readers").glob("[a-z]*.py"))


def load(game):
    return importlib.import_module("readers." + game)


def saves(reader, paths=()):
    if paths and hasattr(reader, "find"):
        return reader.find(list(paths))
    if hasattr(reader, "find"):
        return reader.find(reader.ROOTS)
    return find(paths or reader.ROOTS, reader.SUFFIXES)


def report(reader, path):
    text = "\n".join(reader.md(reader.read(path))).rstrip() + "\n"
    return text


def about(reader, files):
    newest = files[-1]
    roots = sorted({os.path.dirname(split(f)[0]) for f in files})
    rows = [("Game", reader.NAME), ("Save files on disk", len(files)),
            ("Newest save", f"{base(newest)} ({when(mtime(newest))})"),
            ("Folders", ", ".join(roots[:6]) + (f" and {len(roots) - 6} more" if len(roots) > 6 else "")),
            ("Made by", "Save File Analyzer; every figure below is read or worked out from these files"), ("Generated", time.strftime("%d-%m-%Y"))]
    return "\n".join(["## About this file", "", *bullets(rows)])


def with_about(text, block):
    head, _, rest = text.partition("\n")
    return f"{head}\n\n{block}\n{rest.lstrip()}"


def newest_report(reader, files):
    """Report of the newest readable save. Games with several characters or worlds get the newest of each."""
    if hasattr(reader, "latest"):
        return "\n".join(report(reader, f) for f in reader.latest(files))
    error = None
    for f in reversed(files):
        try:
            return report(reader, f)
        except (SaveError, OSError, ValueError, KeyError, IndexError) as e:
            error = e
            print(f"skipping {f}: {e}", file=sys.stderr)
    raise SaveError(f"no readable save: {error}")


def current_state(reader, files, parts, history):
    """Like the FromSoftware timelines: the newest state of every run in full first, then the history. Headings move one level down."""
    runs = parts.get("runs", {})
    if len(runs) > 1 and not hasattr(reader, "latest"):
        texts = []
        for run, path in runs.items():
            text = report(reader, path)
            if texts:  # world-wide lists the reader names in SHARED are printed once, with the newest run
                text = drop_sections(text, getattr(reader, "SHARED", ()))
            title, _, rest = text.partition("\n")
            texts.append(f"{title}\n\n_Run: {run}_\n{rest.rstrip()}\n")
        now = "\n".join(texts)
    else:
        now = newest_report(reader, files)
    now = "\n".join([*parts.get("overview", []), now])
    now = re.sub(r"(?m)^(#{1,5}) (?!Runs at a glance$)", r"#\1 ", now)
    title, _, rest = history.partition("\n")
    return f"{title}\n\n# Part 1: current state\n\n{now.rstrip()}\n\n# Part 2: timeline\n\n{rest.lstrip()}"


def everything(reader, files):
    if hasattr(reader, "everything"):  # the reader lays out its whole combined report itself
        return reader.everything(files)
    parts = {}
    history = combined(reader, files, parts)
    return current_state(reader, files, parts, history)


def publish(reader, key, out_dir):
    files = saves(reader)
    if not files:
        raise SaveError("no saves found")
    if hasattr(reader, "current"):
        files = reader.current(files)
    block, out = about(reader, files), Path(out_dir)
    for name, text in ((f"{key}_playthrough.md", newest_report(reader, files)),
                       (f"{key}_playthrough(combined).md", everything(reader, files))):
        if text:
            (out / name).write_text(tidy(with_about(text, block)))
            print(f"{out / name}: {(out / name).stat().st_size:,} bytes")


def browse(game, folder):
    """The browser page's entry point: everything found under one folder, as one Markdown document."""
    reader = load(game)
    files = saves(reader, [folder])
    if not files:
        raise SaveError(f"no {reader.NAME} save among these files")
    if len(files) > 1:
        return tidy(everything(reader, files))
    return tidy(newest_report(reader, files))


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("game", choices=GAMES)
    a.add_argument("paths", nargs="*")
    a.add_argument("-o")
    a.add_argument("--publish", metavar="DIR")
    a = a.parse_args()
    reader = load(a.game)
    try:
        if a.publish:
            return publish(reader, a.game, a.publish)
        if len(a.paths) > 1 or (a.paths and os.path.isdir(a.paths[0]) and not getattr(reader, "FOLDER_SAVE", lambda p: False)(a.paths[0])):
            out = tidy(combined(reader, saves(reader, a.paths)))
        else:
            files = a.paths or saves(reader)[-1:]
            if not files:
                raise SaveError("no save found; pass a path")
            if a.o and a.o.endswith(".json"):
                out = json.dumps(reader.read(files[0]), indent=1, default=list, ensure_ascii=False)
            else:
                out = tidy(report(reader, files[0]))
    except (SaveError, OSError) as e:
        sys.exit(str(e))
    Path(a.o).write_text(out) if a.o else sys.stdout.write(out)


if __name__ == "__main__":
    main()
