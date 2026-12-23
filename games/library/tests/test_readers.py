"""Run from games/library: python3 -m unittest discover -s tests.
Real-save tests skip a game whose saves are not on this machine. The rest builds its own input."""
import os, struct, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib import es3, nbt
from lib.common import Cur, SaveError, combined, table
from lib.gvas import Gvas
from save_to_md import GAMES, browse, load, newest_report, saves


class RealSaves(unittest.TestCase):
    def test_newest_save_of_every_game(self):
        for game in GAMES:
            with self.subTest(game):
                reader = load(game)
                files = saves(reader)
                if not files:
                    continue
                self.assertTrue(newest_report(reader, files).startswith("# "))


def profile(counter):
    """The smallest Mass Effect 1 profile the reader accepts: no unlocks, one slot, one counter."""
    name = counter.encode() + b"\0"
    body = struct.pack("<IIII", 50, 0, 0, 0) + struct.pack("<I", 1) + struct.pack("<III", 0, 5, 25)
    body += struct.pack("<II", 1, len(name)) + name + struct.pack("<IIIII", 3, 25, 5, 0, 0)
    return body + struct.pack("<II", 7, 0)


class Synthetic(unittest.TestCase):
    def test_cursor_never_reads_past_the_end(self):
        with self.assertRaises(SaveError):
            Cur(b"ab").u32()

    def test_table_cells_cannot_break_the_table(self):
        self.assertIn("| a/b c |", table(["x"], [["a|b\nc"]])[2])

    def test_nbt(self):
        tag = lambda kind, name, value: bytes([kind]) + struct.pack(">H", len(name)) + name + value
        data = tag(10, b"", tag(3, b"XpLevel", struct.pack(">i", 30)) + b"\0")
        self.assertIn(30, nbt.load(data).values())

    def test_easy_save_3(self):
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        from cryptography.hazmat.primitives.hashes import SHA1
        from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

        entry = lambda key, kind, value: f'\t"{key}" : {{\r\n\t\t"__type" : "{kind}",\r\n\t\t"value" : {value}\r\n\t}}'
        plain = ("{\r\n" + ",\r\n".join([entry("Level", "int", 7), entry("Maps", "Dictionary", "{11:2,3:4\r\n\t}"),
                                           entry("Odd", "Outfit", "{{1:2}:{3:4}}")]) + "\r\n}").encode()
        pad = 16 - len(plain) % 16
        iv = bytes(range(16))
        key = PBKDF2HMAC(algorithm=SHA1(), length=16, salt=iv, iterations=100).derive(b"secret")
        lock = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "SaveFile.txt")
            Path(path).write_bytes(iv + lock.update(plain + bytes([pad]) * pad) + lock.finalize())
            values = es3.entries(es3.text(path, b"secret"))
            self.assertEqual(values["Level"], 7)
            self.assertEqual(values["Maps"], {11: 2, 3: 4})
            self.assertIsNone(values["Odd"])
            with self.assertRaises(SaveError):
                es3.text(path, b"wrong")

    def test_gvas_header_with_custom_versions(self):
        """The class name follows the custom version table: its count must be read before the cursor moves."""
        text = lambda s: struct.pack("<i", len(s) + 1) + s.encode() + b"\0"
        data = (b"GVAS" + struct.pack("<III", 3, 522, 1012) + struct.pack("<HHHI", 5, 5, 4, 1) + text("branch")
                + struct.pack("<II", 3, 2) + bytes(40) + text("Town_C") + b"\0" + text("None"))
        self.assertEqual(Gvas(data).class_name, "Town_C")

    def test_browse_and_history(self):
        with tempfile.TemporaryDirectory() as folder:
            for i, counter in enumerate(("LiftUses", "LiftUses")):
                sub = Path(folder, str(i))
                sub.mkdir()
                path = sub / "GamerProfile.pcsav"
                path.write_bytes(profile(counter))
                os.utime(path, (1_000_000 + i * 100, 1_000_000 + i * 100))
            text = browse("masseffect", folder)
            self.assertIn("| LiftUses | 3 | 25 | 5 |", text)
            self.assertIn("history of every save", text)
            self.assertIn("Saves read:** 2", combined(load("masseffect"), saves(load("masseffect"), [folder])))

    def test_unreadable_file_says_why(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "GamerProfile.pcsav").write_bytes(b"not a profile")
            with self.assertRaisesRegex(SaveError, "not a Mass Effect"):
                browse("masseffect", folder)


if __name__ == "__main__":
    unittest.main()
