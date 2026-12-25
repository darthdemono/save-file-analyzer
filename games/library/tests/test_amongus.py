import base64, struct, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from readers import amongus


def block(mode, tail):
    body = struct.pack("<BBBBIBfff", mode, 0, 0, 10, 256, 2, 1.0, 1.0, 1.5) + tail
    return base64.b64encode(struct.pack("<BHB", 12, len(body), 0) + body).decode()


class Options(unittest.TestCase):
    def test_classic(self):
        rows = dict(amongus.options(block(1, struct.pack("<fBBBiBBii", 45, 1, 1, 2, 1, 2, 1, 15, 120))))
        self.assertEqual((rows["Map"], rows["Impostors"], rows["Kill distance"], rows["Voting time (s)"]), ("Polus", 2, "Medium", 120))

    def test_not_a_block(self):
        self.assertEqual(amongus.options("aGVsbG8="), [])
        self.assertEqual(amongus.options(""), [])


if __name__ == "__main__":
    unittest.main()
