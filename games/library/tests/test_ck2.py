"""Synthetic save: ruler, family, titles, realm, vassal, claim and war come out; the name table turns numbers into names."""
import sys, tempfile, unittest, zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from lib.common import SaveError
from readers import ck2
import ck2_names

SAVE = """CK2txt
version="3.3.5.1"
date="800.6.1"
player={ id=2 type=66 }
player_name="Real Person"
dynasties={ 7={ name="Testing" culture="saxon" religion="catholic" } }
character={
 1={ bn="Old" dnt=7 b_d="740.1.1" d_d="790.1.1" }
 2={ bn="Alfred" dnt=7 b_d="770.7.1" fat=1 att={ 5 6 7 8 9 } traits={ 2 } wealth=12.5 player_name="Real Person"
     claim={ title={ title=k_wessex } pressed=yes } spouse=4 }
 3={ bn="Edith" fem=yes dnt=7 b_d="795.1.1" fat=2 }
 4={ bn="Emma" fem=yes b_d="772.1.1" }
 5={ bn="Ulf" b_d="760.1.1" }
}
title={
 c_derby={ holder=2 history={ 769.1.1={ holder={ 2 inheritance } } } }
 b_derby={ holder=2 liege=c_derby de_jure_liege=c_derby }
 c_chester={ holder=5 liege=c_derby }
 b_chester={ holder=5 liege=c_chester de_jure_liege=c_chester }
}
provinces={
 1={ name="Derby" culture=saxon religion=catholic max_settlements=3 b_derby={ type=castle ca_wall_1=yes levy={ archers_f={ 10 20 } } } }
 2={ name="Chester" culture=saxon religion=catholic max_settlements=2 b_chester={ type=city } }
}
active_war={ name="War for Chester" attacker=5 defender=2 casus_belli={ casus_belli=cb_claim } }
"""


def write(folder, text, zipped=True):
    path = Path(folder, "game.ck2")
    if zipped:
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("game.ck2", text)
    else:
        path.write_bytes(text.encode("cp1252"))
    return str(path)


class Crusader(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.table, ck2.TABLE = ck2.TABLE, Path(self.folder.name, "none.json")

    def tearDown(self):
        ck2.TABLE = self.table
        self.folder.cleanup()

    def test_realm_family_and_war(self):
        for zipped in (True, False):
            m = ck2.read(write(self.folder.name, SAVE, zipped))
        self.assertEqual((m["ruler"], m["age"], m["dynasty"]), ("Alfred of Testing", 29, "Testing"))
        self.assertEqual([p["name"] for p in m["realm"]], ["Derby", "Chester"])
        self.assertEqual([p["own"] for p in m["realm"]], [True, False])
        self.assertEqual((m["realm"][0]["levy"], m["realm"][0]["full"]), (10, 20))
        self.assertEqual(m["vassals"][0][:3], ("Ulf", "County of Chester", 1))
        self.assertEqual(m["claims"], [("Kingdom of Wessex", "yes", "no", "")])
        self.assertEqual([(r[0], r[1]) for r in m["family"]],
                         [("Father", "Old of Testing"), ("Spouse", "Emma"), ("Child", "Edith of Testing")])
        self.assertEqual(m["succession"], [("769.1.1", "Alfred of Testing", "Inheritance")])
        self.assertEqual((m["wars"][0]["mine"], m["wars"][0]["cause"]), ("defender", "Claim"))
        self.assertEqual(m["traits"], ["trait 2"])
        text = "\n".join(ck2.md(m))
        self.assertIn("## At a glance", text)
        self.assertNotIn("Real Person", text)
        self.assertEqual(ck2.row(m)[0], "House Testing")

    def test_name_table_from_an_install(self):
        install = Path(self.folder.name, "game")
        for sub, name, text in (("common/traits", "00.txt", "# first\nbrave={ a=1 }\nshy={ b=2 }\n"),
                                ("common/dynasties", "00.txt", '9={ name="Old House" }\n'),
                                ("localisation", "a.csv", "shy;Bashful;x\n")):
            Path(install, sub).mkdir(parents=True)
            Path(install, sub, name).write_text(text)
        t = ck2_names.build([install])
        self.assertEqual((t["traits"], t["dynasties"]["9"], t["loc"]["shy"]), (["brave", "shy"], "Old House", "Bashful"))

    def test_refuses_ironman_and_other_files(self):
        for text in ("CK2bin\x00\x01", "EU4txt\n"):
            with self.assertRaises(SaveError):
                ck2.read(write(self.folder.name, text, False))


if __name__ == "__main__":
    unittest.main()
