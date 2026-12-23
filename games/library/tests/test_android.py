import base64, gzip, json, os, struct, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import nrbf
from lib.common import SaveError
from save_to_md import load, saves


def s(text):
    return bytes([len(text)]) + text.encode()


def stream():
    """A SaveFile with one dictionary of strings, written record by record."""
    i = lambda x: struct.pack("<i", x)
    out = b"\x00" + i(1) + i(-1) + i(1) + i(0)
    out += b"\x0c" + i(2) + s("Game")
    out += b"\x05" + i(1) + s("SaveFile") + i(1) + s("customVars") + b"\x02" + i(2) + b"\x09" + i(3)
    out += b"\x04" + i(3) + s("System.Collections.Generic.Dictionary`2") + i(1) + s("KeyValuePairs") + b"\x02" + b"\x09" + i(4)
    out += b"\x10" + i(4) + i(3)
    pair = b"\x04" + i(-5) + s("KeyValuePair") + i(2) + s("key") + s("value") + b"\x01\x01"
    out += pair + b"\x06" + i(6) + s("totalTimePlayed") + b"\x06" + i(7) + s("3600.5")
    for n, (k, v) in enumerate((("stat_fire", "1"), ("stat_wheel", "0"))):
        out += b"\x01" + i(-8 - n) + i(-5) + b"\x06" + i(20 + 2 * n) + s(k) + b"\x06" + i(21 + 2 * n) + s(v)
    return out + b"\x0b"


class Cell(unittest.TestCase):
    def test_read(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "savedGames.gd")
            with open(path, "wb") as fh:
                fh.write(stream())
            reader = load("celltosingularity")
            self.assertEqual(saves(reader, [d]), [path])
            m = reader.read(path)
            self.assertEqual((m["seconds"], m["milestones"]), (3600, ["fire"]))
            self.assertIn("Play time", "\n".join(reader.md(m)))

    def test_damaged(self):
        data = stream()
        for bad in (data[:40], b"\x00" + b"\xff" * 40, b"not a save"):
            with self.assertRaises(SaveError):
                nrbf.load(bad)


class Unciv(unittest.TestCase):
    def test_plain_and_compressed(self):
        game = {"turns": 3, "gameId": "x", "civilizations": [
            {"civName": "Rome", "playerType": "Human", "cities": [{"name": "Rome"}], "statsHistory": {"1": "S4N2"}},
            {"civName": "Spain"}], "tileMap": {"tileList": [{"militaryUnit": {"name": "Warrior", "owner": "Rome"}}]}}
        plain = json.dumps(game).encode()
        with tempfile.TemporaryDirectory() as d:
            for name, data in (("Autosave", plain), ("Manual", base64.b64encode(gzip.compress(plain)))):
                with open(os.path.join(d, name), "wb") as fh:
                    fh.write(data)
            with open(os.path.join(d, "GameSettings"), "w") as fh:
                fh.write("{}")
            reader = load("unciv")
            found = saves(reader, [d])
            self.assertEqual(sorted(map(os.path.basename, found)), ["Autosave", "Manual"])
            for f in found:
                m = reader.read(f)
                self.assertEqual((m["units"]["Warrior"], m["history"][1]), (1, {"Score": 4, "Population": 2}))


if __name__ == "__main__":
    unittest.main()
