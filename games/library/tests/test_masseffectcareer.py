"""Synthetic Mass Effect 2 and Mass Effect 1 (Legendary Edition) careers."""
import struct, sys, tempfile, unittest, zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from readers import masseffectcareer as career
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_masseffect3 import f, i, s, seal

SHEPARD = i(12) + f(5) + s("Jane") + i(0)  # level, experience, first name, localised surname


def me2():
    power = s("SFXPower_Reave") + f(2) + s("x") + i(0)
    body = (i(30) + s("") + f(60) + i(0) + s("BioP_Nor") + b"\x04" + i(0) + i(0, 1, 1, 2021) + bytes(28) + i(0) * 5
            + i(1) + s("SFXPawn_PlayerAdept") + SHEPARD + b"\x02\x01" + i(0) + s("") * 3 + b"\x00" + i(*[0] * 13) + i(0)
            + i(1) + power + i(0) + s("") * 6 + i(0) + i(500, 1, 2, 3, 4, 5, 6) + f(7) + s("") + i(0)
            + i(57, 5) + f(1, 2, 3, 4, 5)
            + i(1) + s("hench_vixen") + i(0) + i(10, 0) + s("") * 6 + s("")
            + (i(1, 1 << 3) + i(0) + i(0)) + i(0, 0, 0, 0, 0) + i(0) * 3 + i(0) + i(0))
    return seal(body)


def me1():
    item = i(1) + b"\x02" + i(9, 0, 0, 0) + i(0)
    talent = i(49, 3, 12, 0, 0, 0, 0, 0)
    body = (i(50) + s("id") + i(0, 1, 1, 2021) + i(0) * 3 + i(0, 0, 0, 0, 0) + i(0, 1, 1, 2021) + i(120)
            + i(1, 0) + b"\x02" + SHEPARD + b"\x01\x02" + i(0) + b"\x00" + i(1, 0) + s("") + i(0)
            + i(0) + i(1) + talent + i(1) + item + i(0, 0, 0) + i(900, 2) + f(1, 2) + s("") + i(0, 0) + f(0, 0) + b"\x00" + f(0)
            + bytes(38) + i(0, 0) + i(0) + i(0) + bytes(5) + s("") + f(0) + i(0) + s("") * 2 + s("BIOA_X") + s("MapX") + s("")
            + bytes(24) + i(0))
    packed = zlib.compress(body)
    return (career.MAGIC + i(1 << 17, len(packed), len(body), len(packed), len(body)) + packed + bytes(12))


class Careers(unittest.TestCase):
    def test_both_games(self):
        db = {"me1_items": {"1,9": "Test Pistol"}, "me2": [["rewards", "", {"booleans": {"3": "Found it", "4": "Not yet"}}]]}
        with tempfile.TemporaryDirectory() as folder:
            a, b = Path(folder, "two.pcsav"), Path(folder, "one.pcsav")
            a.write_bytes(me2())
            b.write_bytes(me1())
            self.assertEqual(len(career.find([folder])), 2)
            two, one = career.read(str(a)), career.read(str(b))
        text = "\n".join(career.md(two, db))
        for part in ("Mass Effect 2: Jane Shepard", "### Miranda", "Rewards: 1 of 2", "Imported Mass Effect 1 level:** 57"):
            self.assertIn(part, text)
        text = "\n".join(career.md(one, db))
        for part in ("Mass Effect 1: Jane Shepard", "| Throw | 3 of 12 |", "Test Pistol II", "Adept"):
            self.assertIn(part, text)
        self.assertEqual((career.row(one)[1]["Credits"], career.row(two)[1]["Credits"]), (900, 500))


if __name__ == "__main__":
    unittest.main()
