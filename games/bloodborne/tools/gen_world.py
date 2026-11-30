#!/usr/bin/env python3
"""Regenerate db_bb/world.json: the gates, NPC quest blocks, cutscenes and key events the save's event flags record.
usage: python3 tools/gen_world.py PARTY_FLAGS_INC EVENT_DIR [--map-names]

PARTY_FLAGS_INC is gpu/shim/party/party_flags.inc from hazeyxd23/bloodborne_pc_windows_port: a table, produced from the game's own
event scripts, that sorts flag id ranges into categories (shortcut_door, npc_quest, cutscene_seen, key_event) and names the script
event that owns each range ("m24_01_00_00 ev 12410110 door/lever/elevator"). It is read as data, never run. EVENT_DIR is the game's
dvdroot_ps4/event folder: the matching .emeld files hold the developers' own (Japanese) name of each event, which is kept as "jp"
and shown in English from db_bb/world_en.json (a JP -> EN table, written once, extended when new names turn up)."""
import json
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tools.gamefiles import dcx  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ROW = re.compile(r'\{(\d+)u, (\d+)u, Category::(\w+), "(.*)"\},')
EV = re.compile(r"m(\d\d)_(\d\d)_00_00 ev (\d+)")
# NPC blocks of 20 flags named in the engine's own notes (docs/party/*.md of the same repo)
# what the engine notes say a bit of the block means; a set bit with no note is reported as "state bit N" and nothing more is claimed
NPC_BLOCKS = [
    ("Annalise (Vilebloods)", 1040, 1059, {1040: "on the throne", 1041: "hostile", 1042: "the flesh"}),
    ("Alfred (Cainhurst)", 1340, 1359, {1347: "summons handed over"}),
    ("Eileen the Crow", 1360, 1379, {1366: "Henryk killed alone", 1367: "Henryk killed together"}),
    ("Valtr (League)", 1790, 1809, {1790: "dead", 1791: "successor", 1792: "talk state", 1800: "talk state", 1801: "talk state", 1805: "hostile"}),
]


def utf16z(b: bytes, at: int) -> str:
    e = at
    while e + 1 < len(b) and b[e:e + 2] != b"\0\0":
        e += 2
    return b[at:e].decode("utf-16le", "replace")


def emeld(path: Path) -> dict[int, str]:
    raw = path.read_bytes()
    b = dcx(raw) if raw[:4] == b"DCX\0" else raw
    if b[:4] != b"ELD\0":
        return {}
    cnt, off = struct.unpack_from("<qq", b, 0x10)
    so, = struct.unpack_from("<q", b, 0x48)
    return {struct.unpack_from("<q", b, off + i * 16)[0]: utf16z(b, so + struct.unpack_from("<q", b, off + i * 16 + 8)[0]) for i in range(cnt)}


def main() -> None:
    inc, events = Path(sys.argv[1]), Path(sys.argv[2])
    names = {p.name.split(".")[0]: emeld(p) for p in events.glob("m??_??_00_00.emeld.dcx")}
    en_path = ROOT / "db_bb" / "world_en.json"
    en = json.loads(en_path.read_text(encoding="utf-8")) if en_path.exists() else {}
    lamps = json.loads((ROOT / "db_bb" / "lamps.json").read_text(encoding="utf-8"))
    area_names: dict[str, list[str]] = {}
    for x in lamps:
        a, b = x["flag"] // 100_000 % 100, x["flag"] // 10_000 % 10
        area_names.setdefault(f"{a}_{b}", []).append(x["name"])
    out = {"areas": {k: " / ".join(v[:3]) for k, v in sorted(area_names.items())}, "gates": [], "cutscenes": [], "keyEvents": [], "npcBlocks": [{"name": n, "first": a, "last": b, "meaning": {str(k): v for k, v in mm.items()}} for n, a, b, mm in NPC_BLOCKS], "npcFlags": []}
    jp: set[str] = set()
    for line in inc.read_text(encoding="utf-8").splitlines():
        m = ROW.match(line.strip())
        if not m:
            continue
        first, last, cat, note = int(m[1]), int(m[2]), m[3], m[4]
        if last - first > 200 or cat not in ("shortcut_door", "cutscene_seen", "key_event", "npc_quest"):
            continue
        e = EV.search(note)
        ev = int(e[3]) if e else 0
        area = f"{int(e[1])}_{int(e[2])}" if e else ""
        if not area and first >= 10_000_000:
            area = f"{first // 100_000 % 100}_{first // 10_000 % 10}"
        jname = names.get(f"m{int(area.split('_')[0]):02d}_{int(area.split('_')[1]):02d}_00_00", {}).get(ev, "") if area and ev else ""
        if jname:
            jp.add(jname)
        for f in range(first, last + 1):
            row = {"flag": f, "area": area, "event": ev, "jp": jname}
            if cat == "shortcut_door":
                out["gates"].append(row)
            elif cat == "cutscene_seen":
                out["cutscenes"].append(row)
            elif cat == "key_event":
                out["keyEvents"].append({**row, "note": note})
            elif cat == "npc_quest" and f >= 10_000:
                out["npcFlags"].append(row)
    for sect in ("gates", "cutscenes", "keyEvents", "npcFlags"):
        for r in out[sect]:
            r["en"] = en.get(r["jp"], "")
    out["untranslated"] = sorted(j for j in jp if j not in en)
    (ROOT / "db_bb" / "world.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print({k: len(v) for k, v in out.items() if isinstance(v, list)}, "untranslated JP names:", len(out["untranslated"]))


if __name__ == "__main__":
    main()
