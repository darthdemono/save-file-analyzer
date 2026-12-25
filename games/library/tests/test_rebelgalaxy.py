"""Mission sorting, rewards and name tidying."""
import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from readers import rebelgalaxy as R


class RebelGalaxy(unittest.TestCase):
    def test_mission_kind_and_reward(self):
        self.assertEqual(R.kind("Red Devil Bounty"), "Bounty on a named pirate")
        self.assertEqual(R.kind("Guild Haul: Munitions"), "Cargo haul")
        self.assertEqual(R.kind("The Wrong Turn"), "Other named contract")
        self.assertEqual(R.reward("pays 14,972 credits, up to 30,000 credits"), 30000)
        self.assertIsNone(R.reward("no money here"))

    def test_current_career_follows_the_game_world(self):
        saves = {"old": ["x", "y", "z"], "before": ["a", "b", "c"], "now": ["a", "b", "c", "d"]}
        real, R.read = R.read, lambda f: {"stations": saves[f]}
        try:
            self.assertEqual(R.current(["old", "before", "now"]), ["before", "now"])
        finally:
            R.read = real

    def test_guild_rank(self):
        self.assertEqual([R.rank(v) for v in (499, 500, 668, 711, 1000)], [0, 1, 4, 5, 10])

    def test_names(self):
        self.assertEqual(R.post("Asteroidstationneutral2"), "Neutral")
        self.assertEqual(R.post("Stationnmilitary"), "Military")
        self.assertEqual(R.post("Stationsmugglingoutpost"), "Smuggling outpost")
        self.assertEqual(R.weapon("Particlelaserturret"), "Particle laser turret")


if __name__ == "__main__":
    unittest.main()
