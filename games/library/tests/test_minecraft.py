import sys, tempfile, unittest, zlib, struct
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.minecraft_chunks import paletted, scan


def tag(name, value):
    """Just enough NBT writing for the fixture."""
    def head(t):
        return struct.pack(">BH", t, len(name)) + name.encode()
    if isinstance(value, str):
        return head(8) + struct.pack(">H", len(value)) + value.encode()
    if isinstance(value, int):
        return head(3) + struct.pack(">i", value)
    if isinstance(value, dict):
        return head(10) + b"".join(tag(k, v) for k, v in value.items()) + b"\0"
    body = b"".join(tag("", v)[3:] for v in value)
    return head(9) + struct.pack(">Bi", 10 if value else 0, len(value)) + body


class Chunks(unittest.TestCase):
    def test_paletted_stops_at_the_cell_count(self):
        # 4 bits, palette of 2: cells 0 and 1 are index 1, the other 4094 are index 0
        self.assertEqual(paletted({"palette": [0, 1], "data": [0x11] + [0] * 255}, 4096, 4), {0: 4094, 1: 2})
        self.assertEqual(paletted({"palette": [0]}, 64, 1), {0: 64})

    def test_scan_counts_blocks_and_contents(self):
        chunk = tag("", {"Status": "minecraft:full",
                         "sections": [{"block_states": {"palette": [{"Name": "minecraft:stone"}]}}],
                         "block_entities": [{"id": "minecraft:chest", "Items": [{"id": "minecraft:apple", "count": 3}]}]})
        body = zlib.compress(chunk)
        record = struct.pack(">IB", len(body) + 1, 2) + body
        record += bytes(-len(record) % 4096)
        header = (2).to_bytes(3, "big") + bytes([len(record) // 4096]) + bytes(8188)
        with tempfile.TemporaryDirectory() as world:
            (Path(world) / "region").mkdir()
            (Path(world) / "region" / "r.0.0.mca").write_bytes(header + record)
            dims, skipped = scan(world)
        self.assertEqual(skipped, {})
        self.assertEqual(dims["overworld"]["blocks"], Counter({"minecraft:stone": 4096}))
        self.assertEqual(dims["overworld"]["stored"], Counter({"minecraft:apple": 3}))


if __name__ == "__main__":
    unittest.main()
