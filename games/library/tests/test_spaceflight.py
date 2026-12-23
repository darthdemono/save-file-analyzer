"""A synthetic Spaceflight Simulator world folder."""
import json, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib.common import SaveError, combined
from readers import spaceflight as sfs


def world(root, name):
    files = {"Persistent/WorldState.txt": {"worldTime": 1000500.0, "playerAddress": "null"},
             "Persistent/Version.txt": "1.6",
             "Persistent/Rockets.txt": [{"rocketName": "Probe one", "location": {"address": "Moon", "position": {"x": 3, "y": 4},
                                         "velocity": {"x": 0, "y": 2}}, "parts": [{"n": "Fuel Tank", "N": {"fuel_percent": 0.5}},
                                                                                  {"n": "Capsule", "T": {"astronaut": None}}]}],
             "Persistent/Branches.txt": {"0": {"E": [["Height", "1000010.5", "1000"], ["Planet", "1000400", "Moon", "0"]], "C": []}},
             "Persistent/Challenges.txt": ["Reach_10km"],
             "Persistent/Achievements.txt": [{"type": 7, "value": 5000}, {"type": 2, "value": 0, "planet": "Moon"}],
             "WorldSettings.txt": {"cheats": {"noGravity": True}, "playtime": {"totalPlayTime_Seconds": 3600}},
             "RevertLaunch/WorldState.txt": {"worldTime": 1.0}}
    for rel, data in files.items():
        path = Path(root, name, rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))
    return str(Path(root, name, "Persistent", "WorldState.txt"))


class Spaceflight(unittest.TestCase):
    def test_world(self):
        with tempfile.TemporaryDirectory() as root:
            path = world(root, "First")
            self.assertEqual(sfs.find([root]), [path])
            m = sfs.read(path)
            text = "\n".join(sfs.md(m))
            history = combined(sfs, [path])
        for part in ("# Spaceflight Simulator: First", "| Probe one | Moon | 5 | 2 | 2 | 0 | 50% |", "Reach 10km",
                     "Highest height milestone (m):** 5,000", "noGravity", "**Controlled craft:** none"):
            self.assertIn(part, text)
        self.assertIn("## First", history)

    def test_rejects_other_json(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root, "WorldState.txt")
            for text in ("{}", "not json"):
                path.write_text(text)
                self.assertRaises(SaveError, sfs.read, str(path))


if __name__ == "__main__":
    unittest.main()
