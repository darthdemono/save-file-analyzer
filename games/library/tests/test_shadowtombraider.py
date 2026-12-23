"""Synthetic save: header, one region's counters, objective states and unlock flags land where the reader looks."""
import struct, sys, tempfile, unittest, zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib.common import SaveError
from readers import shadowtombraider as st


def block(kind, size, *puts):
    body = bytearray(size)
    struct.pack_into("<I", body, 0, kind | size << 6)
    for at, fmt, *values in puts:
        struct.pack_into("<" + fmt, body, at, *values)
    return bytes(body)


def save():
    at = st.REGIONS_AT + 4
    regions = block(16, at + 2 * st.REGION_SIZE + 4, (st.REGIONS_AT, "I", 2),
                    (at + 4, "I", 0xB02CF2FD), (at + 4 * st.FOUND, "I", 1), (at + 4 * st.TOTAL, "I", 2),
                    (at + st.REGION_SIZE + 4, "I", st.NOT_A_PLACE), (at + st.REGION_SIZE + 4 * st.TOTAL, "I", 9))
    goals = block(15, 24 + 28 * 3, (16, "I", 3), (28, "I", 2), (56, "I", 1))
    player = block(17, 1060, (16, "I", 1), (32 + 5, "B", 3), (32 + 6, "B", 2))
    body = goals + regions + player
    data = bytearray(st.SIZE)
    struct.pack_into("<HHBBBBBB", data, 8, 2022, 0, 6, 4, 16, 11, 39, 41)
    struct.pack_into("<II", data, 24, 3600, 0xB02CF2FD)
    struct.pack_into("<f", data, 40, 12.5)
    struct.pack_into("<I", data, st.INFO_AT, len(body))
    data[st.INFO_AT + 4 : st.INFO_AT + 4 + len(body)] = body
    return zlib.compress(bytes(data))


class ShadowTombRaider(unittest.TestCase):
    def test_counters(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "save1.dat")
            path.write_bytes(save())
            m = st.read(str(path))
            self.assertEqual(st.find([folder]), [str(path)])
        self.assertEqual(st.totals(m)["Relics"], (1, 2))  # the record that is not a place is left out
        self.assertEqual((m["percent"], m["region"], m["unlocks"]), (12.5, "Cozumel", [5]))
        text = "\n".join(st.md(m))
        self.assertIn("## At a glance", text)
        self.assertIn("**Story and side objectives passed:** 1 of 3 entries", text)
        self.assertEqual(st.row(m)[1]["Play minutes"], 60)

    def test_refuses_other_data(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "save1.dat")
            for data in (b"not zlib", zlib.compress(b"short")):
                path.write_bytes(data)
                with self.assertRaises(SaveError):
                    st.read(str(path))


if __name__ == "__main__":
    unittest.main()
