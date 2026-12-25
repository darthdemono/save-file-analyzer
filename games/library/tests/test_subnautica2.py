"""Asset names, depth and what is carried versus stored."""
import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import sn2_world as W
from readers import subnautica2 as S


class Subnautica2(unittest.TestCase):
    def test_names_and_depth(self):
        self.assertEqual(W.name("DA_CopperWire_ItemType"), "Copper Wire")
        self.assertEqual(W.name("/Game/x/BP_SolarPanel.BP_SolarPanel_C"), "Solar Panel")
        self.assertEqual(W.depth([0, 0, -12019.8]), 120)
        self.assertIsNone(W.depth(None))

    def test_event_counters_keep_the_larger_copy(self):
        tracked = {}
        W.track(tracked, "EventTracker.Craft|None|UWECraftingRecipe:DA_WaterRecipe", 72)
        W.track(tracked, "EventTracker.Craft|None|UWECraftingRecipe:DA_WaterRecipe", 3)
        W.track(tracked, "EventTracker.Die|Player|", 12)
        self.assertEqual(tracked, {"Craft": {"Water Recipe": 72}, "Die": {"Player": 12}})

    def test_carried_and_stored(self):
        items = [{"InventoryId": 1, "ItemType": "DA_Salt_ItemType", "Count": 2}, {"InventoryId": 9, "ItemType": "DA_Salt_ItemType", "Count": 5}]
        self.assertEqual(S.carried({"items": items, "own": {1}}), ({"Salt": 2}, {"Salt": 5}))

    def test_building_is_not_scenery(self):
        self.assertTrue(S.BUILT.search("BP_SolarPanel"))
        self.assertTrue(S.FOUND.search("BP_Freesia_BasePlant"))
        self.assertFalse(S.BUILT.search("BP_Freesia_BasePlant"))


if __name__ == "__main__":
    unittest.main()
