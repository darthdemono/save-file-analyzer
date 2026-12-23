"""A synthetic save slot in the game's record layout: a diver with one tool, a base with a locker."""
import json, struct, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.common import SaveError, combined
from readers import subnautica as S


def varint(n):
    out = bytearray()
    while n > 127:
        out.append(n & 127 | 128)
        n >>= 7
    return bytes(out + bytes([n]))


def chunk(b):
    return varint(len(b)) + b


def msg(*fields):
    """(number, value): int is a varint, float 32 bits, bytes or str a nested record."""
    out = b""
    for number, v in fields:
        if isinstance(v, int):
            out += varint(number << 3) + varint(v)
        elif isinstance(v, float):
            out += varint(number << 3 | 5) + struct.pack("<f", v)
        else:
            out += varint(number << 3 | 2) + chunk(v.encode() if isinstance(v, str) else v)
    return out


def place(x, y, z):
    return msg((1, msg((1, x), (2, y), (3, z))), (2, msg((4, 1.0))), (3, msg((1, 1.0), (2, 1.0), (3, 1.0))))


def obj(uid, parent="", cls="", **parts):
    head = msg((4, "Untagged"), (6, uid), *([(7, cls)] if cls else []), *([(8, parent)] if parent else []))
    out = chunk(head) + chunk(msg((1, len(parts))) if parts else b"")
    for name, body in parts.items():
        out += chunk(msg((1, "UnityEngine.Transform" if name == "Transform" else name), (2, 1))) + chunk(body)
    return out


def slot(folder, name, food):
    path = Path(folder, name)
    path.mkdir()
    header = {"gameTime": 3600 + food, "gameMode": 0, "userName": "Somebody", "machineName": "SOMEPC", "changeSet": 1}
    path.joinpath("gameinfo.json").write_text(json.dumps(header), encoding="utf-8-sig")
    bag = obj("root") + obj("tool", "root", "scanner-class", Pickupable=b"") + obj("hole", "tool") \
        + obj("cell", "hole", "battery-class", Battery=msg((2, 25.0), (3, 100.0)))
    diver = obj("p", Transform=place(1.0, -40.0, 1.0), Oxygen=msg((1, 45.0)), LiveMixin=msg((1, 80.0)),
                Survival=msg((2, float(food)), (3, 60.0)), Inventory=msg((2, bag)),
                Player=msg((5, 43), (5, 752), (8, msg((1, "Readme"), (2, msg((1, 2500.0)))))))
    story = obj("s", **{"Story.StoryGoalManager": msg((2, "Goal_Copper"))})
    entities = msg((1, 1), *((2, msg((1, n), (2, msg((3, data))))) for n, data in (("Player", diver), ("Story", story))))
    path.joinpath("scene-objects.bin").write_bytes(chunk(entities))
    # the locker hangs 1 m under a base at 100 m, and holds one item
    world = obj("base", Transform=place(0.0, -100.0, 0.0), Base=msg((3, 1), (3, 3), (3, 4))) \
        + obj("locker", "base", "locker-class", Transform=place(0.0, -1.0, 0.0), StorageContainer=b"",
              Constructable=msg((3000, msg((5, 1.0), (6, 1504))))) \
        + obj("inside", "locker") + obj("gold", "inside", "gold-class", Pickupable=b"")
    path.joinpath("global-objects.bin").write_bytes(chunk(msg((1, 1), (2, 4))) + chunk(msg((1, 4))) + world)
    return str(path)


class Subnautica(unittest.TestCase):
    def test_slot(self):
        with tempfile.TemporaryDirectory() as folder:
            a = slot(folder, "slot0000", 50)
            m = S.read(a)
            self.assertEqual((m["depth"], m["vitals"]["Food"], m["known"], m["goals"]), (40, 50.0, [43, 752], ["Goal_Copper"]))
            self.assertEqual([charge for _, charge in m["bag"]], [(25.0, 100.0)])
            self.assertEqual(m["world"]["bases"][0]["cells"], {"Rooms": 1, "Corridor pieces": 1})
            self.assertEqual([(where, d) for _, where, d, _ in m["world"]["containers"]], [("Base 1", 101)])
            text = "\n".join(S.md(m))
            self.assertIn("| 3 | Readme |", text)  # 2500 s of world clock is the third day
            self.assertNotIn("Somebody", text)
            self.assertNotIn("SOMEPC", text)
            b = slot(folder, "slot0001", 90)
            self.assertEqual(sorted(Path(f).parent.name for f in S.find([folder])), ["slot0000", "slot0001"])
            self.assertIn("Runs:** 2", combined(S, [a, b]))
            self.assertTrue(S.FOLDER_SAVE(a))

    def test_damaged(self):
        with tempfile.TemporaryDirectory() as folder:
            a = Path(slot(folder, "slot0000", 1))
            for name in ("global-objects.bin", "scene-objects.bin"):
                good = a.joinpath(name).read_bytes()
                a.joinpath(name).write_bytes(good[: len(good) // 2])
                with self.assertRaises(SaveError):
                    S.read(a)
                a.joinpath(name).write_bytes(good)


if __name__ == "__main__":
    unittest.main()
