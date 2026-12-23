"""Synthetic settings files for the online games: values land, logins stay out."""
import sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from readers import crossout, cs2, warframe


class OnlineSettings(unittest.TestCase):
    def test_values_read_and_logins_left_out(self):
        with tempfile.TemporaryDirectory() as folder:
            def put(name, text):
                path = Path(folder, name)
                path.write_text(text)
                return str(path)

            c = cs2.read(put("cs2_user_convars.vcfg", '"config"\n{\n"convars"\n{\n\t"sensitivity"\t"2.5"\n}\n}\n'))
            x = crossout.read(put("user_config.xml", '<UserConfig><CVars><MainView.RenderScale val="1"/></CVars></UserConfig>'))
            w = warframe.read(put("EE.cfg", "[Keys,/a]\nMOVE={\n    {\n        key=EN_W\n    }\n}\nGraphics.Width=800\n"
                                  "[DedicatedServerAccountSettings,/b]\nemail=a@b.c\n"))
        self.assertIn("**Mouse sensitivity:** 2.5", "\n".join(cs2.md(c)))
        self.assertIn("**Render scale:** 1", "\n".join(crossout.md(x)))
        text = "\n".join(warframe.md(w))
        self.assertIn("| MOVE | W |", text)
        self.assertNotIn("a@b.c", text)


if __name__ == "__main__":
    unittest.main()
