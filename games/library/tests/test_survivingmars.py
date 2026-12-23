"""A synthetic Surviving Mars pack: metadata, and a small Lua state in LZ4 chunks."""
import struct, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib.common import SaveError, combined
from readers import survivingmars as sm


class Obj(dict):
    def __init__(self, cls, **fields):
        super().__init__(fields)
        self.cls = cls


def number(n):
    if n in (0, 1):
        return bytes([0x11 + n])
    return b"\x1c" + struct.pack("<I", n) if n >= 0 else b"\x1d" + struct.pack("<I", -n)


def lua(v):
    if v is None:
        return b"\x01"
    if v is True or v is False:
        return b"\x02" if v else b"\x03"
    if isinstance(v, int):
        return number(v)
    if isinstance(v, str):
        return b"\x28" + bytes([len(v)]) + v.encode()
    name = f"class:{v.cls}" if isinstance(v, Obj) else None
    meta = b"\xc8" + bytes([len(name)]) + name.encode() if name else b"\x01"
    if isinstance(v, list):
        return b"\x58" + bytes([len(v)]) + meta + b"".join(map(lua, v)) + b"\x01"
    return b"\x51" + meta + b"".join(lua(k) + lua(x) for k, x in v.items()) + b"\x01"


def lz4(data):
    """One literals-only block per 1 KiB chunk, in the chunk envelope."""
    blocks = []
    for i in range(0, len(data), 1024):
        chunk = data[i : i + 1024]
        rest, extra = len(chunk) - 15, b""
        if rest >= 0:
            extra = b"\xff" * (rest // 255) + bytes([rest % 255])
        blocks.append(bytes([min(len(chunk), 15) << 4]) + extra + chunk)
    offset, table = 12 + 4 * len(blocks), b""
    for b in blocks:
        table += struct.pack("<I", offset)
        offset += len(b)
    return b"LZ4 " + struct.pack("<II", len(data), 1024) + table + b"".join(blocks)


def save(files, per_file=2):
    out, frags = bytearray(0x5C), []
    for data in files.values():
        frags.append((len(out), len(data)))
        out += data
    root = b"".join(struct.pack("<IIH", i + 2, 0, len(n)) + n.encode() for i, n in enumerate(files))
    frags.insert(0, (len(out), len(root)))
    out += root
    fs = len(out)
    for offset, length in frags:
        out += struct.pack("<II", offset, length) + bytes(8 * (per_file - 1))
    out[:4] = b"BPUL"
    struct.pack_into("<I", out, 8, per_file)
    struct.pack_into("<II", out, 0x1C, fs, len(out) - fs)
    return bytes(out)


META = """return {
\tdisplayname = "Red Home",
\telapsed_sols = 12,
\tmission_sponsor_id = "IMM",
\tplaytime = 7200000,
\tparadox_user_hash = "secret-account",
\tactive_mods = {
\t\t{ id = "a", title = T(5, "A mod"), version = 3 },
\t},
}
"""


def world(funding):
    colonist = Obj("Colonist", specialist="medic", traits={"Survivor": True}, stat_health=80000)
    depot = Obj("UniversalStorageDepot", stockpiled_amount={"Metals": 5000})
    deposit = Obj("SubsurfaceDepositWater", amount=4000, max_amount=9000, grade="High")
    root = {"UICity": {"funding": funding, "labels": {"Colonist": [colonist], "Building": [depot], "SubsurfaceDeposit": [deposit]},
                       "tech_status": {"AutonomousHubs": {"field": "Robotics", "researched": 1},
                                       "LiveFromMars": {"field": "Social", "points": 500000, "cost": 900}},
                       "research_queue": ["LiveFromMars"]},
            "MilestoneCompleted": {"FirstDome": 500, "FirstChild": False}}
    persist = b"engine sections LUA\0" + lua(root)
    return save({"savegame_metadata": META.encode(), "persist": lz4(persist)})


class SurvivingMars(unittest.TestCase):
    def test_report_and_history(self):
        with tempfile.TemporaryDirectory() as folder:
            a, b = Path(folder, "a.savegame.sav"), Path(folder, "b.savegame.sav")
            a.write_bytes(world(100_000_000))
            b.write_bytes(world(300_000_000))
            m = sm.read(str(a))
            text = "\n".join(sm.md(m))
            history = combined(sm, [str(a), str(b)])
        for part in ("# Surviving Mars: Red Home", "Funding (millions):** 100", "| A mod | 3 |", "Robotics: 1 of 1",
                     "Autonomous Hubs", "| Universal Storage Depot | 1 |", "| Metals | 5 |", "| Water | 4 | 9 | High |",
                     "Average health:** 80", "| medic | 1 |", "First Dome", "Live From Mars"):
            self.assertIn(part, text)
        self.assertNotIn("secret-account", text)
        self.assertIn("| Funding (millions) | 100 | 300 | +200 |", history)

    def test_damage(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder, "x.savegame.sav")
            p.write_bytes(b"nothing here" * 10)
            self.assertRaises(SaveError, sm.read, str(p))
            p.write_bytes(save({"savegame_metadata": META.encode(), "persist": b"no lua here"}))
            self.assertIn("could not be read", sm.read(str(p))["note"])
        self.assertEqual(sm.lz4_block(b"\x22ab\x02\x00", 99), b"abababab")


if __name__ == "__main__":
    unittest.main()
