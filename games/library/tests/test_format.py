"""Report format: empty columns, zero rows, chart scaling, tidy."""
import os, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib.common import chart, table, tidy


class Format(unittest.TestCase):
    def test_empty_column_dropped_first_kept(self):
        out = "\n".join(table(["Item", "Note", "Count"], [("a", None, 1), ("b", "", 2)]))
        self.assertIn("| Item | Count |", out)
        self.assertNotIn("Note", out)

    def test_none_cell_is_dash(self):
        self.assertIn("| a | - |", table(["Item", "Count"], [("a", None), ("b", 2)]))

    def test_zero_rows_move_to_one_line(self):
        out = table(["Name", "Value"], [(f"z{i}", 0) for i in range(5)] + [("keep", 3)])
        self.assertIn("| keep | 3 |", out)
        self.assertIn("Zero: z0, z1, z2, z3, z4.", out)
        self.assertNotIn("| z0", "\n".join(out))

    def test_only_zero_rows_give_only_the_line(self):
        self.assertEqual(table(["Name", "Value"], [(f"z{i}", 0) for i in range(5)]), ["Zero: z0, z1, z2, z3, z4.", ""])

    def test_fewer_than_five_zeros_stay(self):
        self.assertIn("| a | 0 |", table(["Name", "Value"], [("a", 0), ("b", 1)]))

    def test_chart_scaled_without_exponent(self):
        text = "\n".join(chart("Gold", list(range(3)), [2.7e6, 1.5e7, 3e7]))
        self.assertIn("(millions)", text)
        self.assertIn("line [2.7, 15, 30]", text)
        small = "\n".join(chart("Tiny", [0, 1], [1e-7, 0]))
        self.assertNotIn("e-", [l for l in small.split("\n") if l.startswith("  line")][0])

    def test_tidy_removes_empty_section_and_skips_fences(self):
        doc = "# T\n\n## Empty\n\n_none_\n\n## Full\n\nkept\n\n```\n## not a heading\n```\n"
        out = tidy(doc)
        self.assertNotIn("## Empty", out)
        self.assertIn("## Full", out)
        self.assertIn("## Nothing recorded\n\nEmpty\n", out)
        self.assertIn("## not a heading", out)

    def test_contents_after_about_for_long_document(self):
        doc = "# T\n\n## About this file\n\n- x\n\n" + "".join(f"## Part {i}\n\nbody\n\n" for i in range(10))
        out = tidy(doc)
        self.assertLess(out.index("## About this file"), out.index("## Contents"))
        self.assertLess(out.index("## Contents"), out.index("## Part 0"))
        self.assertIn("- [Part 3](#part-3)", out)


class SameName(unittest.TestCase):
    def test_zero_row_shares_a_name(self):
        rows = [("a", 0), ("b", 0), ("c", 0), ("d", 0), ("e", 0), ("a", 7)]
        self.assertIn("| a | 7 |", table(["Name", "Value"], rows))


class Nested(unittest.TestCase):
    def test_parent_of_an_empty_section_goes_too(self):
        out = tidy("# t\n\n## A\n\n_none_\n\n### B\n\n_none_\n\n## C\n\nx\n")
        self.assertNotIn("## A", out)
        self.assertNotIn("_none_", out)


class Runs(unittest.TestCase):
    def test_every_run_reported_and_only_changes_in_history(self):
        import types, save_to_md
        saves_ = {"a1": ("A", 1), "a2": ("A", 1), "b1": ("B", 2), "b2": ("B", 3)}
        with tempfile.TemporaryDirectory() as d:
            paths = []
            for i, name in enumerate(saves_):
                paths.append(os.path.join(d, name))
                open(paths[-1], "w").close()
                os.utime(paths[-1], (1_000_000 + i, 1_000_000 + i))
            reader = types.SimpleNamespace(
                NAME="X", SHARED=("World",), read=lambda p: os.path.basename(p),
                md=lambda m: [f"# X {saves_[m][0]}", "", "## World", "", "same", "", "## Own", "", m],
                row=lambda m: (saves_[m][0], {"Level": saves_[m][1]}), seen=lambda m: {})
            text = save_to_md.everything(reader, paths)
        now, timeline = text.split("# Part 2: timeline")
        self.assertIn("### Own", now)
        self.assertIn("_Run: A_", now)
        self.assertEqual(now.count("### World"), 1)
        self.assertIn("## B", timeline)
        self.assertNotIn("## A", timeline)


if __name__ == "__main__":
    unittest.main()
