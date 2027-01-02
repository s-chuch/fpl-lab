"""changelog.js (kept as strict JSON after the assignment): valid shape, newest first, loaded by both pages, watched by the refresh workflow."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load():
    s = (ROOT / "changelog.js").read_text()
    body = s[s.index("window.FPL_CHANGELOG"):]
    body = body[body.index("{"): body.rindex("}") + 1]
    return json.loads(body)


def key(v):
    return tuple(int(x) for x in v.split("."))


class Changelog(unittest.TestCase):
    def test_shape_and_order(self):
        c = load()
        self.assertRegex(c["version"], r"^\d+\.\d+\.\d+$")
        rel = c["releases"]
        self.assertEqual(c["version"], rel[0]["version"])               # header = newest release
        vs = [key(r["version"]) for r in rel]
        self.assertEqual(vs, sorted(vs, reverse=True))
        self.assertEqual(len(set(vs)), len(vs))
        for r in rel:
            self.assertRegex(r["date"], r"^\d{4}-\d{2}-\d{2}$")
            self.assertTrue(r["title"] and r["changes"])
            for ch in r["changes"]:
                for f in ("area", "text", "test"):
                    self.assertTrue(ch.get(f), f"{r['version']} missing {f}")

    def test_loaded_by_pages_and_workflow(self):
        for page in ("index.html", "bacalhau.html"):
            self.assertIn('src="changelog.js', (ROOT / page).read_text())
        self.assertIn('"changelog.js"', (ROOT / ".github/workflows/refresh.yml").read_text())


if __name__ == "__main__":
    unittest.main()


class NewsExaLine(unittest.TestCase):
    def test_exa_paused_line_sits_inside_the_how_this_works_list(self):
        s = (ROOT / "dashboard-common.js").read_text()
        i = s.index("const exaLine=")
        line = s[i:s.index("\n", i)]
        self.assertIn("<li>Exa team news is paused", line)
        foot = s[s.index("<summary>How this works</summary><ul><li>Every line"):]
        foot = foot[:foot.index("\n")]
        self.assertRegex(foot, r"<ul>.*\$\{exaLine\}</ul>")      # a bare <li> outside a list draws a big bullet on iPhone
