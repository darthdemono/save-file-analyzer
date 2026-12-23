"""A synthetic vault, encrypted the way the game does it."""
import base64, json, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.common import SaveError, combined
from readers import falloutshelter as F

try:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
except ImportError:
    Cipher = None


def save(folder, name, caps):
    dweller = {"serializeId": 1, "name": "Ada", "lastName": "Test", "gender": 1, "rarity": "Legendary",
               "experience": {"currentLevel": 7}, "stats": {"stats": [{"value": i} for i in range(8)]},
               "health": {"healthValue": 100, "maxHealth": 120}, "equipedWeapon": {"id": "Pistol_Test"}}
    vault = {"VaultName": "101", "storage": {"resources": {"Nuka": caps}},
             "rooms": [{"type": "Cafeteria", "row": 1, "col": 2, "dwellers": [1]}],
             "inventory": {"items": [{"id": "ToyCar", "type": "Junk"}]}}
    data = json.dumps({"vault": vault, "dwellers": {"dwellers": [dweller]}, "deviceName": "SOMEPC"}).encode()
    data += bytes([16 - len(data) % 16]) * (16 - len(data) % 16)
    e = Cipher(algorithms.AES(F.KEY), modes.CBC(F.IV)).encryptor()
    path = Path(folder, name)
    path.write_bytes(base64.b64encode(e.update(data) + e.finalize()))
    return str(path)


@unittest.skipIf(Cipher is None, "cryptography not installed")
class FalloutShelter(unittest.TestCase):
    def test_report_and_history(self):
        with tempfile.TemporaryDirectory() as folder:
            a, b = save(folder, "Vault1.sav", 10), save(folder, "Vault2.sav", 20)
            Path(folder, "other.sav").write_text("x")
            self.assertEqual(sorted(F.find([folder])), [a, b])
            text = "\n".join(F.md(F.read(a)))
            self.assertIn("| Ada Test | 7 | Legendary | F | 1 | 2 | 3 | 4 | 5 | 6 | 7 |", text)
            self.assertNotIn("SOMEPC", text)
            self.assertIn("Saves read:** 2", combined(F, [a, b]))

    def test_not_a_save(self):
        with tempfile.TemporaryDirectory() as folder:
            bad = Path(folder, "Vault1.sav")
            for content in (b"", b"not base64 !!", base64.b64encode(bytes(32))):
                bad.write_bytes(content)
                with self.assertRaises(SaveError):
                    F.read(str(bad))


if __name__ == "__main__":
    unittest.main()
