"""lib.common.find also looks in Heroic's per-game prefixes."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib.common import find


class HeroicPrefixes(unittest.TestCase):
    def test_per_game_prefix_is_searched_with_the_default_pattern(self):
        with tempfile.TemporaryDirectory() as home:
            save = Path(home, "Games/Heroic/Prefixes/Some Game/pfx/drive_c/slot.sav")
            save.parent.mkdir(parents=True)
            save.write_bytes(b"x")
            with mock.patch.dict(os.environ, {"HOME": home}):
                found = find(("~/Games/Heroic/Prefixes/default/*/pfx/drive_c",), (".sav",))
            self.assertEqual(found, [str(save)])


if __name__ == "__main__":
    unittest.main()
