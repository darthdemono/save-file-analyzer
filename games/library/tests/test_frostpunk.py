import os, struct, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import frostpunk_entities as fe


class Entities(unittest.TestCase):
    def test_id_lists_and_assignment_groups(self):
        a, b = b"a" * 16, b"b" * 16
        self.assertEqual(fe.ids(struct.pack("<I", 2) + a + b), [a, b])
        self.assertEqual(fe.ids(struct.pack("<I", 2) + a), [])
        data = struct.pack("<I", 2) + b"Home\0" + struct.pack("<I", 0) + b"Work\0" + struct.pack("<I", 1) + b
        self.assertEqual(fe.groups(data), {"Home": [], "Work": [b]})
        self.assertEqual(fe.groups(None), {})

    def test_name_list(self):
        layer, guid = b"L" * 16, b"G" * 16
        blob = b"\x01\x05\x08Tent*7\0" + guid + layer + b"T" * 16
        blob = b"\0" * 100 + blob
        self.assertEqual(fe.names(blob, 0, len(blob), {layer}), {guid: ("\x08Tent*7".lstrip("\x08"), (b"T" * 16).hex())})


if __name__ == "__main__":
    unittest.main()
