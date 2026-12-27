"""The by-day history on made-up snapshots, no saves needed."""
import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from witcher import days


def snap(file, day, books=(), kills=()):
    return {"file": file, "meta": {"day": day, "time": "10:00", "area": "Inn"}, "quests": {"list": [], "journal": [], "states": {}}, "world": [],
            "hero": {"books": list(books), "recipes": [], "abilities": [], "identified": [], "killList": list(kills), "dialogs": {},
                     "level": 1, "experience": 100, "gold": 5}}


class Days(unittest.TestCase):
    def test_fork_does_not_repeat_and_window_spans_days(self):
        snaps = [snap("a", 1), snap("b", 3, ["Book"], ["Dog", "Dog"]), snap("c", 3, ["Book"], ["Dog", "Dog"])]
        history, _, heads = days.timeline(snaps, [None, 0, 0])  # c reloads a and reads the same book again
        text = "\n".join(days.day_lines(history, heads))
        self.assertEqual(text.count("Books read"), 1)
        self.assertEqual(text.count("Dog 2"), 1)
        self.assertIn("### Day 1 to 3", text)
        self.assertEqual(text.count("<details>"), text.count("</details>"))


if __name__ == "__main__":
    unittest.main()
