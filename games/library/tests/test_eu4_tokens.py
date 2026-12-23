"""The field-set step of tools/eu4_tokens.py: relation kinds are told apart by their fields and how common they are."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import eu4_tokens as T
from lib import paradox as P


class ByShape(unittest.TestCase):
    def test_clear_leaders_are_named_and_the_rest_left_alone(self):
        plain = frozenset({"first", "second", "start_date"})
        access = plain | {"enforce_peace"}
        text = {"royal_marriage": (267, plain), "warning": (8, plain), "support_independence": (5, plain),
                "military_access": (300, access)}
        binary = {P.Tok(1): (259, plain), P.Tok(2): (9, plain), P.Tok(3): (8, plain), P.Tok(4): (85, access)}
        docs = [("save", {"gamestate": None})]
        with mock.patch.object(T, "relation_kinds", side_effect=[text, binary]):
            names = T.by_shape(docs, docs, {9: "military_access"})  # 9 is an earlier wrong guess
        self.assertEqual(names, {1: "royal_marriage", 4: "military_access"})


class Past(unittest.TestCase):
    def test_dated_and_undated_history_values(self):
        doc = P.Text(b"AAA={ history={ government=monarchy 1400.1.1={ religion=sunni } } }")
        country = dict(doc.items(doc.root))["AAA"]
        self.assertEqual(T.past(doc, country), {("", "government"): "monarchy", ("1400.1.1", "religion"): "sunni"})


if __name__ == "__main__":
    unittest.main()
