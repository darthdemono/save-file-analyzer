import os
import tempfile
import unittest
from pathlib import Path

from readers import eu4

SAVE = """EU4txt
date="1470.1.1"
player="BBB"
countries={ BBB={ history={
    1440.1.1={ monarch={ name="First" ADM=1 DIP=2 MIL=3 } }
    1450.1.1={ changed_tag_from="AAA" }
    1455.1.1={ some_idea=yes monarch_heir={ name="Second" ADM=4 DIP=4 MIL=4 } } }
  ledger={ totalexpensetable={ 80 20 } lastmonthincometable={ 5 } } } }
idea_dates={ some_idea=1455.1.1 }
nation_size_statistics={
  ledger_data={ name="AAA" data={ 1445=2 } }
  ledger_data={ name="BBB" data={ 1445=9 1460=3 } }
  ledger_data={ name="CCC" data={ 1445=5 1460=1 } } }
provinces={
  -1={ name="Gain" history={ owner="CCC" 1446.1.1={ owner="AAA" } } }
  -2={ name="Loss" history={ owner="AAA" 1460.1.1={ owner="CCC" } } } }
previous_war={ name="Test War" outcome=2
  history={ 1452.1.1={ add_attacker="BBB" add_defender="CCC" }
    1453.1.1={ battle={ name="Field" location=1 result=yes attacker={ infantry=10 losses=4 country="BBB" } defender={ cavalry=5 losses=7 country="CCC" } } }
    1454.1.1={ rem_attacker="BBB" } }
  participants={ tag="BBB" losses={ members={ 60 40 0 0 0 0 0 0 0 } } }
  participants={ tag="CCC" losses={ members={ 7 0 0 0 0 0 0 0 0 } } } }
"""


class Timeline(unittest.TestCase):
    def test_tag_switch_territory_war(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "t.eu4")
            Path(path).write_text(SAVE)
            old, eu4.CACHE = eu4.CACHE, Path(d) / "cache"
            try:
                m = eu4.read(path)
            finally:
                eu4.CACHE = old
        t = m["timeline"]
        self.assertEqual([c[1:] for c in t["changes"]], [["Gained", "CCC", "Gain"], ["Lost", "CCC", "Loss"]])
        self.assertEqual(t["held"], 1)
        # 1445 belongs to AAA, not to the AI that held BBB then
        self.assertEqual([(r["year"], r["provinces"], r["provincesRank"]) for r in t["yearly"]], [(1445, 2, 3), (1460, 3, 1)])
        w = m["wars"][0]
        self.assertEqual((w["result"], w["won"], w["lost"], w["menLost"], w["attrition"], w["enemyLost"]), ("Won", 1, 0, 100, 40, 7))
        self.assertEqual([r[1] for r in t["rulers"]], ["First", "Second"])
        self.assertEqual(t["ideas"], [["1455.1.1", "some_idea"]])
        text = "\n".join(eu4.md(m))
        for heading in ("Where to improve", "Timeline", "Territory changes", "Wars (1)", "Costliest battles", "Money"):
            self.assertIn("## " + heading, text)
        self.assertIn("Interest in lifetime spending:** 20.0%", text)


if __name__ == "__main__":
    unittest.main()
