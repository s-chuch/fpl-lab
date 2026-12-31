"""Every local script / stylesheet tag in the dashboards carries ?v=<hash of the file>."""
import re, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import stamp_versions as sv

UNSTAMPED = set()          # live-data.js is loaded by loadLive() with ?t=, so no tag is exempt today
TAG = re.compile(r"""<(?:script|link)\b[^>]*?\b(?:src|href)="([^":]+)\"""")


class Stamp(unittest.TestCase):
    def test_a_tag_without_a_version_gets_one(self):
        h = sv.digest("changelog.js")
        self.assertEqual(sv.stamp('<script src="changelog.js"></script>'), f'<script src="changelog.js?v={h}"></script>')
        self.assertEqual(sv.stamp('<script src="changelog.js?v=old"></script>'), f'<script src="changelog.js?v={h}"></script>')

    def test_idempotent_and_leaves_other_links_alone(self):
        for t in ('<a href="index.html">x</a>', '<script src="https://x.test/a.js"></script>', '<script src="not-there.js"></script>'):
            self.assertEqual(sv.stamp(t), t)
        once = sv.stamp('<link rel="stylesheet" href="dashboard.css">')
        self.assertEqual(sv.stamp(once), once)

    def test_every_local_tag_in_the_pages_is_stamped(self):
        for page in sv.PAGES:
            html = (ROOT / page).read_text()
            local = TAG.findall(html)
            self.assertTrue(any(u.startswith("changelog.js") for u in local), page)
            for u in local:
                name = u.split("?")[0]
                self.assertTrue((ROOT / name).is_file(), f"{page}: {name} does not exist")
                if name not in UNSTAMPED:
                    self.assertRegex(u, r"\?v=[0-9a-f]{8}$", f"{page}: {u}")

    def test_live_data_is_only_loaded_with_a_time_query(self):
        for page in sv.PAGES:
            self.assertNotIn("live-data.js", (ROOT / page).read_text())
        self.assertIn('"live-data.js?t="', (ROOT / "dashboard-common.js").read_text())


if __name__ == "__main__":
    unittest.main()
