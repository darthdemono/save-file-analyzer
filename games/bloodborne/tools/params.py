"""Read the game's own param tables (gameparam.parambnd.dcx) from the user's install.

Row layout comes from the paramdef XML that ships in Paramdex (soulsmods/Paramdex, BB/Defs), which are the
game's own paramdefs. Nothing here is copied from a game file into the repository: run it against your own
dump and it writes JSON next to the app. Usage:
    python3 tools/params.py <dvdroot_ps4> <Paramdex/BB/Defs> <out dir> [ParamName ...]
"""
import json
import re
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gamefiles  # noqa: E402

SIZES = {"s8": 1, "u8": 1, "s16": 2, "u16": 2, "s32": 4, "u32": 4, "f32": 4, "b32": 4, "dummy8": 1, "fixstr": 1, "fixstrW": 2}
FMT = {"s8": "<b", "u8": "<B", "s16": "<h", "u16": "<H", "s32": "<i", "u32": "<I", "f32": "<f", "b32": "<i"}
DEF = re.compile(r"^\s*(\w+)\s+(\w+)(?:\[(\d+)\])?(?::(\d+))?(?:\s*=\s*(.+))?\s*$")


def load_def(path: Path):
    """[(name, type, count, bits)] for one paramdef XML, plus its ParamType string."""
    root = ET.parse(path).getroot()
    ptype = root.findtext("ParamType")
    fields = []
    for f in root.iter("Field"):
        m = DEF.match(f.get("Def"))
        t, name, count, bits, _ = m.groups()
        fields.append((name, t, int(count) if count else 1, int(bits) if bits else None))
    return ptype, fields


def row_size(fields) -> int:
    off = bits_used = 0
    prev = None
    for name, t, n, bits in fields:
        if bits is None:
            off += SIZES[t] * n
            prev = None
        else:
            tt = "u8" if t == "dummy8" else t
            width = SIZES[tt] * 8
            if prev is None or prev[0] != tt or prev[1] + bits > width:
                off += SIZES[tt]
                prev = [tt, 0]
            prev[1] += bits
    return off


def decode(row: bytes, fields) -> dict:
    out, off, prev = {}, 0, None
    for name, t, n, bits in fields:
        if bits is None:
            prev = None
            if t == "dummy8":
                off += n
            elif t in ("fixstr", "fixstrW"):
                raw = row[off:off + SIZES[t] * n]
                out[name] = raw.decode("utf-16-le" if t == "fixstrW" else "shift_jis", "replace").split("\x00")[0]
                off += SIZES[t] * n
            elif n == 1:
                out[name] = struct.unpack_from(FMT[t], row, off)[0]
                off += SIZES[t]
            else:
                out[name] = list(struct.unpack_from("<%d%s" % (n, FMT[t][1]), row, off))
                off += SIZES[t] * n
        else:
            tt = "u8" if t == "dummy8" else t
            width = SIZES[tt] * 8
            if prev is None or prev[0] != tt or prev[1] + bits > width:
                prev = [tt, 0, struct.unpack_from(FMT[tt], row, off)[0] & ((1 << width) - 1), off]
                off += SIZES[tt]
            out[name] = (prev[2] >> prev[1]) & ((1 << bits) - 1)
            prev[1] += bits
    return out


def read_param(blob: bytes, fields):
    """{row id: {field: value}} from one 64-bit PARAM file (header: strings offset u32, row count u16 at 0x0A, rows from 0x40)."""
    count = struct.unpack_from("<H", blob, 0x0A)[0]
    rows = [struct.unpack_from("<IxxxxQQ", blob, 0x40 + 24 * i) for i in range(count)]
    size = row_size(fields)
    return {rid: decode(blob[data:data + size], fields) for rid, data, _ in rows}


def load(dvdroot: Path, defs: Path, only=None) -> dict:
    by_type = {}
    for p in defs.glob("*.xml"):
        t, f = load_def(p)
        by_type[t] = (p.stem, f)
    entries = gamefiles.bnd(gamefiles.dcx((dvdroot / "param/gameparam/gameparam.parambnd.dcx").read_bytes()))
    out = {}
    for _, name, blob in entries:
        stem = Path(name.replace("\\", "/")).stem
        if only and stem not in only:
            continue
        ptype = blob[0x0C:0x2C].split(b"\x00")[0].decode("ascii")
        if ptype not in by_type:
            continue
        out[stem] = read_param(blob, by_type[ptype][1])
    return out


if __name__ == "__main__":
    dvd, defs, dest, *only = sys.argv[1:]
    data = load(Path(dvd), Path(defs), set(only) or None)
    Path(dest).mkdir(parents=True, exist_ok=True)
    for stem, rows in data.items():
        (Path(dest) / (stem + ".json")).write_text(json.dumps({str(k): v for k, v in rows.items()}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(stem, len(rows))
