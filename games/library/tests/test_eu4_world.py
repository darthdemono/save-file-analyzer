import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from readers import eu4

SAVE = """EU4txt
date="1470.1.1"
player="BBB"
diplomacy={
  alliance={ first="BBB" second="CCC" start_date=1450.1.1 }
  guarantee={ first="CCC" second="BBB" start_date=1451.1.1 end_date=1460.1.1 }
  casus_belli={ type="cb_core" first="BBB" second="CCC" start_date=1452.1.1 } }
trade={ node={ definitions="nile" total=200.000 current=10.000 retention=0.500 top_power={ "BBB" } top_power_values={ 50.000 }
  BBB={ val=50.000 province_power=40.000 money=3.000 has_trader=yes trading_policy="maximize_profit" } } }
countries={ BBB={
  estate={ type="estate_church" loyalty=40.000 territory=10.000 granted_privileges={ { "estate_church_land_rights" 1446.1.1 } }
    influence_modifier={ value=5.000 desc="EST_VAL_DIET" date=1480.1.1 } }
  loan={ lender="---" interest=4.000 amount=100 expiry_date=1475.1.1 } }
  CCC={ name="Own Name" } }
"""
LOC = """l_english:
 BBB:0 "Bee"
 nile:0 "Nile"
 estate_church:0 "Clergy"
 estate_church_land_rights:0 "$ESTATE_NAME$ Land Rights"
 EST_VAL_DIET:0 "Diet: $VAL|Y$§Y%§!"
 cb_core:1 "§YReconquest§!"
 maximize_profit:0 "Maximize Profit"
"""


class World(unittest.TestCase):
    def test_names_links_trade_estates_loans(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "t.eu4")
            Path(path).write_text(SAVE)
            Path(d, "localisation").mkdir()
            Path(d, "localisation", "a_l_english.yml").write_text(LOC, encoding="utf-8-sig")
            with mock.patch.object(eu4, "CACHE", Path(d) / "cache"), mock.patch.dict(os.environ, {"EU4_GAME": d}):
                text = "\n".join(eu4.md(eu4.read(path)))
        self.assertIn("# EU4: Bee (BBB)", text)
        force, ended = text.split("### In force")[1].split("### Ended")
        self.assertIn("| Alliance | Own Name (CCC) |", force)
        self.assertNotIn("Guarantee", force)
        self.assertIn("| Guarantee | Own Name (CCC) | theirs toward us |", ended)
        self.assertIn("| Reconquest | 1452.1.1 |", text)
        self.assertIn("| Nile | 25.0% |", text)
        self.assertIn("Maximize Profit", text)
        self.assertIn("| Clergy | Clergy Land Rights | 1446.1.1 |", text)
        self.assertIn("| Clergy | Diet |", text)
        self.assertIn("## Loans", text)


if __name__ == "__main__":
    unittest.main()
