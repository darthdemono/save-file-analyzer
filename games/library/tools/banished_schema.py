#!/usr/bin/env python3
"""Build db/banished_schema.json, the serializer layout of every Banished game object, from the
schema sources of github.com/tanepiper/unbanished (Apache-2.0).

  python3 tools/banished_schema.py <checkout>/crates/formats/src/savegame_schema
"""
import json, re, sys
from pathlib import Path

TOKEN = re.compile(r'//[^\n]*|"(?:\\.|[^"\\])*"|[A-Za-z_][A-Za-z0-9_]*(?:::[A-Za-z_][A-Za-z0-9_]*)*|\d+|[^\sA-Za-z0-9_]')


def expr(tokens, i, consts):
    """(value, next index) for the expression starting at tokens[i]."""
    t = tokens[i]
    if t == "&":
        return expr(tokens, i + 1, consts)
    if t in "[(":
        close, items, i = "]" if t == "[" else ")", [], i + 1
        while tokens[i] != close:
            value, i = expr(tokens, i, consts)
            items.append(value)
            if tokens[i] == ",":
                i += 1
        return items, i + 1
    if t.startswith('"'):
        return json.loads(t), i + 1
    if t.isdigit():
        return int(t), i + 1
    name = t.rsplit("::", 1)[-1]
    if i + 1 < len(tokens) and tokens[i + 1] == "(":
        args, i = expr(tokens, i + 1, consts)
        if name == "ptr_list":
            return ["List", args[0], [["Ptr", "entity"]]], i
        return [name, *args], i
    return ("@", name), i + 1


def resolve(value, consts):
    if isinstance(value, tuple):
        return resolve(consts[value[1]], consts)
    if isinstance(value, list):
        return [resolve(v, consts) for v in value]
    return value


def main(folder):
    consts, tables = {}, []
    for path in sorted(Path(folder).glob("*.rs")):
        tokens = [t for t in TOKEN.findall(path.read_text()) if not t.startswith("//")]
        for i, t in enumerate(tokens):
            if t not in ("const", "static") or tokens[i + 1] == "fn" or tokens[i + 2] != ":":
                continue
            name, j, depth = tokens[i + 1], i + 3, 0
            while depth or tokens[j] != "=":
                depth += (tokens[j] in "([") - (tokens[j] in ")]")
                j += 1
            value, _ = expr(tokens, j + 1, consts)
            if name == "SCHEMAS":
                tables.append(value)
            else:
                consts[name] = value
    types = {}
    for table in tables:
        for entry in table:
            if isinstance(entry, list) and len(entry) == 2 and isinstance(entry[0], str):
                types[entry[0]] = resolve(entry[1], consts)
    blocks = {k: resolve(v, consts) for k, v in consts.items()
              if k in ("ACHIEVEMENTS", "TOWN", "JOBS", "TOOLS", "CALENDAR", "EVENT_LOG", "ENVIRONMENT", "MINIMAP")}
    out = Path(__file__).resolve().parent.parent / "db" / "banished_schema.json"
    out.write_text(json.dumps(dict(types=types, blocks=blocks), separators=(",", ":")) + "\n")
    print(out, len(types), "types,", len(blocks), "blocks")


if __name__ == "__main__":
    main(sys.argv[1])
