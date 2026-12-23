"""A synthetic demo file with two teams, one human and one AI."""
import gzip, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib.common import SaveError, combined
from readers import beyondallreason as bar

SCRIPT = """[game]
{
  [player0] { name=SecretName; accountid=12345; team=0; spectator=0; }
  [player1] { name=Watcher; spectator=1; }
  [ai0] { name=Bot; shortname=BARb; team=1; }
  [team0] { allyteam=0; side=Armada; teamleader=0; }
  [team1] { allyteam=1; side=Cortex; teamleader=0; }
  [modoptions] { startmetal=1000; }
  mapname=Test Map 1.0;
  gametype=Beyond All Reason test;
}
"""


def stats(frame, metal):
    return bar.TEAM.pack(frame, 0, 0, metal, *[0] * 9, 3, 1, 0, 0, 0, 0, 2)


def demo():
    script = SCRIPT.encode()
    stream = b"commands"
    winners = b"\x00"
    players = bar.PLAYER.pack(10, 20, 3000, 40, 50) + bar.PLAYER.pack(0, 0, 0, 0, 0)
    teams = (2).to_bytes(4, "little") + (1).to_bytes(4, "little") + stats(450, 100) + stats(18000, 900) + stats(18000, 500)
    header = bar.HEADER.pack(b"spring demofile\0", 5, bar.HEADER.size, b"test-engine", bytes(16), 1700000000, len(script), len(stream),
                             600, 700, 2, len(players), bar.PLAYER.size, 2, len(teams), bar.TEAM.size, 15, len(winners))
    return gzip.compress(header + script + stream + winners + players + teams)


class BeyondAllReason(unittest.TestCase):
    def test_report_and_history(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder, "a.sdfz")
            p.write_bytes(demo())
            text = "\n".join(bar.md(bar.read(str(p))))
            history = combined(bar, [str(p)])
        for part in ("# Beyond All Reason: Test Map 1.0", "| 1 | 1 | Armada | Player 1 | won |", "| 2 | 2 | Cortex | BARb (AI) | lost |",
                     "| 1 | 900 |", "| Player 1 | 10 | 20 | 3,000 | 40 | 50 |", "| startmetal | 1000 |", "| 5:00 | 100 | 0 |",
                     "| 10:00 | 900 | 500 |"):
            self.assertIn(part, text)
        for secret in ("SecretName", "12345", "Watcher"):
            self.assertNotIn(secret, text + history)
        self.assertIn("| Test Map 1.0 | 1 | 0h 10m |", history)

    def test_damage(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder, "a.sdfz")
            p.write_bytes(demo()[:50])
            self.assertRaises(SaveError, bar.read, str(p))
            p.write_bytes(gzip.compress(b"something else" * 40))
            self.assertRaises(SaveError, bar.read, str(p))


if __name__ == "__main__":
    unittest.main()
