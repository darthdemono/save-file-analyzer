"""A synthetic Mass Effect 3 save with almost every list empty."""
import struct, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib.common import SaveError, combined
from readers import masseffect3 as me3


def i(*values):
    return struct.pack(f"<{len(values)}i", *values)


def f(*values):
    return struct.pack(f"<{len(values)}f", *values)


def s(text):
    return i(len(text) + 1) + text.encode() + b"\0" if text else i(0)


def seal(body):
    return body + struct.pack("<I", me3.crc(body))


def save(level=30):
    power = s("SFXPower_Warp") + f(6) + i(1, 2, 3, 0, 0, 0) + s("x") + i(0)
    squad = s("hench_marine") + i(1) + power + i(level, 0) + s("") * 6 + s("") + i(0, 0, 0)
    body = (i(59) + s("") + f(3725) + i(0) + s("BioP_Nor") + s("None") + b"\x04" + i(0) + i(3600, 2, 1, 2020)
            + bytes(28) + i(0) * 6
            + i(1) + s("SFXGame.SFXPawn_PlayerAdept_NonCombat") + i(0, 0, 0) + i(level) + f(5) + s("Jane") + i(0)
            + b"\x02\x01" + i(3) + s("") * 3 + b"\x00" + i(*[0] * 13) + i(0) + i(0)
            + i(1) + power + i(1, 7, 250) + i(0, 0) + s("SFXWeapon_Pistol_Talon") + s("") * 5 + s("") * 2 + i(0, 0) + f(100)
            + i(1000, 5, 0, 0, 0, 0, 0) + f(50) + i(4) + s("CODE") + bytes(20)
            + i(1) + squad
            + i(1, 1 << 5) + i(1, 10159, 233) + i(0) + i(0, 0, 0, 0, 0) + i(0, 0, 0) + i(1) + s("ShownHint") + i(1)
            + i(0, 0, 0, 0, 0) + b"\x00" + i(0, 0))
    return seal(body)


DB = {"me3": [["general", "", {"booleans": {"5": "Flag five", "6": "Flag six"}, "integers": {"10159": "Paragon Points"}}],
              ["weapons_powers", "Pistols", {"booleans": {"5": "Talon", "6": "Eagle"}, "integers": {},
                                             "variables": {"SFXWeapon_Pistol_Talon": "M-358 Talon"}}]]}


class MassEffect3(unittest.TestCase):
    def test_read_report_and_history(self):
        with tempfile.TemporaryDirectory() as folder:
            a, b = Path(folder, "a.pcsav"), Path(folder, "b.pcsav")
            a.write_bytes(save(30))
            b.write_bytes(save(31))
            Path(folder, "GamerProfile.pcsav").write_bytes(i(50) + bytes(20))
            self.assertEqual(len(me3.find([folder])), 2)
            m = me3.read(str(a))
            self.assertEqual((m["intact"], m["player"]["level"], m["player"]["war_assets"]), (True, 30, {7: 250}))
            text = "\n".join(me3.md(m, DB))
            history = combined(me3, [str(a), str(b)])
        for part in ("Jane Shepard", "M-358 Talon", "Pistols: 1 of 2", "Flag five", "Paragon Points | 233", "### James", "**Class:** Adept"):
            self.assertIn(part, text)
        self.assertIn("| Level | 30 | 31 | +1 |", history)

    def test_rejects_other_files(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder, "cut.pcsav")
            for data in (save()[:200], i(50) + bytes(100), seal(save()[:-4] + bytes(8))):
                p.write_bytes(data)
                self.assertRaises(SaveError, me3.read, str(p))


if __name__ == "__main__":
    unittest.main()
