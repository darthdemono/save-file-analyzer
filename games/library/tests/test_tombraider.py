"""Synthetic save: the inventory, upgrade flags and objectives land where the reader looks."""
import struct, sys, tempfile, unittest, zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from readers import tombraider as tr


def chunk(kind, body):
    return struct.pack("<I", kind | (len(body) + 4) << 6) + body


class TombRaider(unittest.TestCase):
    def test_weapons_upgrades_objectives(self):
        checkpoint = bytearray(0x7CD4)
        put = lambda at, *v: struct.pack_into("<%dI" % len(v), checkpoint, at - tr.FIRST - 4, *v)
        put(tr.GUARD_AT, 1, 18)
        put(tr.INVENTORY_AT, 1, 247, 247)
        put(tr.INVENTORY_AT + 208, 8)
        put(tr.RESOURCES_AT, 1, tr.SALVAGE, 55)
        player = bytearray(0x228)
        player[0x4B - 4 + 19] = 1  # pistol Silencer
        struct.pack_into("<H", player, 0x21A - 4, 1)
        struct.pack_into("<H", player, 0x222 - 4, 1)
        goals = bytes(8) + struct.pack("<IIIIII", 7, 2, 7, 2, 9, 0)
        body = chunk(7, bytes(checkpoint)) + chunk(15, bytes(player)) + chunk(17, goals)
        data = bytearray(tr.FIRST) + body + bytes(16)
        struct.pack_into("<I", data, tr.SIZE_AT, len(body))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "save1.dat")
            path.write_bytes(zlib.compress(bytes(data)))
            m = tr.read(str(path))
        self.assertEqual(tr.row(m)[1]["Salvage"], 55)
        self.assertEqual(tr.seen(m)["Weapons"], ["Semi-Auto Pistol"])
        self.assertEqual(tr.seen(m)["Weapon upgrades"], ["Pistol: Silencer"])
        self.assertIn("**Story objectives passed:** 1 of 2", "\n".join(tr.md(m)))


if __name__ == "__main__":
    unittest.main()
