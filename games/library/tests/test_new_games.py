"""Synthetic files for League of Legends, Among Us and Far Cry 3."""
import json, struct, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib.common import combined
from readers import amongus, farcry3, leagueoflegends as lol


def replay(folder, name, players):
    meta = json.dumps({"gameLength": 600000, "statsJson": json.dumps(players)}).encode()
    path = Path(folder, name)
    path.write_bytes(b"RIOT\x02\x00" + bytes(8) + bytes([4]) + b"16.4" + b"x" * 64 + meta + struct.pack("<I", len(meta)))
    return str(path)


def player(uid, team, win, **extra):
    return {"PUUID": uid, "TEAM": team, "WIN": win, "SKIN": "Warwick", "RIOT_ID_GAME_NAME": "n-" + uid, **extra}


class NewGames(unittest.TestCase):
    def test_replay_owner_bots_and_history(self):
        with tempfile.TemporaryDirectory() as folder:
            me = player("me", "100", "Win", CHAMPIONS_KILLED="4", NUM_DEATHS="2", ASSISTS="2")
            a = replay(folder, "EUW1-1.rofl", [me, player("other", "200", "Fail")])
            b = replay(folder, "EUW1-2.rofl", [me, player("", "200", "Fail"), player("", "200", "Fail")])
            m = lol.read(b)
            self.assertEqual((m["me"]["PUUID"], lol.against(m)), ("me", "bots"))
            text = combined(lol, [a, b])
        self.assertIn("**Matches with your player known:** 2", text)
        self.assertNotIn("n-other", text)

    def test_settings_readers_leave_account_tokens_out(self):
        with tempfile.TemporaryDirectory() as folder:
            among = Path(folder, "settings.amogus")
            among.write_text(json.dumps({"gameplay": {"streamerMode": False}, "audio": {"sfxVolume": 0.5}}))
            fc = Path(folder, "GamerProfile.xml")
            fc.write_text('<GamerProfile><SoundProfile Language="English"/><UplayProfile LockString="token"/></GamerProfile>')
            Path(folder, "TutorialProfile.xml").write_text('<TutorialProfile fTotalPlayTime="5"><Subject sName="Aim" fLastUsedTotalTime="1"/></TutorialProfile>')
            self.assertIn("50%", "\n".join(amongus.md(amongus.read(str(among)))))
            text = "\n".join(farcry3.md(farcry3.read(str(fc))))
        self.assertIn("**Tutorial lessons used:** 1 of 1", text)
        self.assertNotIn("token", text)


if __name__ == "__main__":
    unittest.main()
