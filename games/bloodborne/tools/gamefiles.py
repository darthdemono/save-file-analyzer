#!/usr/bin/env python3
"""Read Bloodborne's own message files (item.msgbnd.dcx) and write the name tables the analyzer ships in db_bb/.

  python3 tools/gamefiles.py list  <msg dir>/engus         # the FMG tables inside item.msgbnd.dcx
  python3 tools/gamefiles.py names <msg dir>/engus db_bb   # write db_bb/names.json

The DCX / BND4 / FMG readers are the minimal ones from the fromsoftware reader's tools, kept here so this repo stays standalone.
Names are never typed by hand: they are read from the install.
"""
import json
import re
import struct
import sys
import zlib
from pathlib import Path


def dcx(data: bytes) -> bytes:
    if data[:4] != b"DCX\0":
        return data
    if data[0x28:0x2C] != b"DFLT":
        raise ValueError(f"DCX compression {data[0x28:0x2C]!r} is not zlib; Bloodborne's message files are DFLT")
    dca = data.index(b"DCA\0")
    return zlib.decompress(data[dca + int.from_bytes(data[dca + 4:dca + 8], "big"):])


def bnd(data: bytes) -> list[tuple[int, str, bytes]]:
    """(id, name, bytes) for every file of a BND4 (the format of *.msgbnd)."""
    data = dcx(data)
    if data[:4] != b"BND4":
        raise ValueError(f"not a BND4 ({data[:4]!r})")
    e = ">" if data[0x09] else "<"
    count = struct.unpack_from(e + "i", data, 0x0C)[0]
    header = struct.unpack_from(e + "q", data, 0x10)[0]
    stride = struct.unpack_from(e + "q", data, 0x20)[0]
    unicode_names, fmt = data[0x30], data[0x31]
    out = []
    for n in range(count):
        p = header + n * stride
        size = struct.unpack_from(e + "q", data, p + 0x08)[0]
        off_at = 0x18 if fmt & 0x20 else 0x10
        offset, file_id, name_off = struct.unpack_from(e + "Iii", data, p + off_at)
        name = ""
        if name_off:
            if unicode_names:
                end = data.find(b"\0\0", name_off)
                while (end - name_off) % 2:
                    end = data.find(b"\0\0", end + 1)
                name = data[name_off:end].decode("utf-16-le", "replace")
            else:
                name = data[name_off:data.find(b"\0", name_off)].decode("shift_jis", "replace")
        out.append((file_id, name, data[offset:offset + size]))
    return out


def msb_treasures(blob: bytes) -> list[tuple[int, int]]:
    """(event id, item lot id) of every treasure of a Bloodborne MSB map file, in event id order.
    Header: "MSB ", then a chain of param lists from 0x10, each {i32 unk, i32 count, i64 name offset, i64 entry offsets
    [count - 1], i64 next list}. An event entry is {i64 name, i32 event id, i32 type, ..., i64 base data, i64 type data};
    type 4 is a treasure and the fifth i32 of its type data is the item lot."""
    d, at, out = dcx(blob), 0x10, []
    while at:
        count, name = struct.unpack_from("<i", d, at + 4)[0], struct.unpack_from("<q", d, at + 8)[0]
        offs = struct.unpack_from("<%dq" % count, d, at + 16)
        if d[name:name + 32].decode("utf-16-le", "replace").startswith("EVENT_PARAM_ST"):
            for o in offs[:-1]:
                eid, kind = struct.unpack_from("<ii", d, o + 8)
                if kind == 4:
                    data = struct.unpack_from("<q", d, o + 32)[0]
                    out.append((eid, struct.unpack_from("<i", d, o + data + 16)[0]))
        at = offs[-1]
    return sorted(out)


def fmg(blob: bytes) -> dict[int, str]:
    e = ">" if blob[1] else "<"
    wide = blob[2] == 2
    groups = struct.unpack_from(e + "i", blob, 0x0C)[0]
    if wide:
        str_off, at, stride = struct.unpack_from(e + "q", blob, 0x18)[0], 0x28, 16
    else:
        str_off, at, stride = struct.unpack_from(e + "i", blob, 0x14)[0], 0x1C, 12
    out = {}
    for _ in range(groups):
        idx, first, last = struct.unpack_from(e + "iii", blob, at)
        at += stride
        for j in range(last - first + 1):
            o = str_off + (idx + j) * (8 if wide else 4)
            so = struct.unpack_from(e + ("q" if wide else "i"), blob, o)[0]
            if so:
                end = blob.find(b"\0\0", so)
                while (end - so) % 2:
                    end = blob.find(b"\0\0", end + 1)
                out[first + j] = blob[so:end].decode("utf-16-le", "replace")
    return out


def tables(msg_dir: Path, bundle: str = "item") -> dict[str, dict[int, str]]:
    p = msg_dir / f"{bundle}.msgbnd.dcx"
    return {Path(name.replace("\\", "/")).stem: fmg(blob) for _, name, blob in bnd(p.read_bytes())}


if __name__ == "__main__":
    cmd, msg = sys.argv[1], Path(sys.argv[2])
    t = tables(msg)
    if cmd == "list":
        for k, v in sorted(t.items()):
            print(f"{k:34}{len(v):6} entries, e.g. {next(iter(v.items()), None)}")
    elif cmd == "names":
        out = Path(sys.argv[3])
        out.mkdir(exist_ok=True)
        keep = {"goods": "アイテム名", "weapons": "武器名", "armor": "防具名"}   # the FMG tables are named in Japanese: item, weapon, protector
        junk = re.compile(r"^(\*|NOT NEEDED|%null%|en\d+|\s*)$")   # unused rows the game ships as placeholders
        res = {k: {str(i): s for i, s in t.get(v, {}).items() if not junk.match(s)} for k, v in keep.items()}
        (out / "names.json").write_text(json.dumps(res, ensure_ascii=False, indent=0, sort_keys=True))
        eff = {str(i): x for i, x in tables(msg, "menu").get("魔石効果", {}).items() if not junk.match(x)}   # the gem effect texts, in menu.msgbnd
        (out / "gem_effects.json").write_text(json.dumps(eff, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
        ev = tables(msg, "menu").get("イベントテキスト", {})
        # lamp names are event text ids 7000AABn; the lamp-lit flag is 7AAB02nn (area AA, block B, lamp n of that map)
        lamps = [{"flag": 70_000_000 + (i - 70_000_000) // 10 * 10_000 + 200 + (i - 70_000_000) % 10, "name": x.strip()}
                 for i, x in sorted(ev.items()) if 70_002_110 <= i <= 70_003_602 and not junk.match(x)]
        (out / "lamps.json").write_text(json.dumps(lamps, ensure_ascii=False, indent=0) + "\n")
        print({k: len(v) for k, v in res.items()}, {"gemEffects": len(eff), "lamps": len(lamps)})
