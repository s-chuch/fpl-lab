import json, subprocess, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import data_age

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)


def js(offset, hours_old, extra_stamp=True):
    stamp = (NOW - timedelta(hours=hours_old)).strftime("%Y-%m-%d %H:%M")
    pad = json.dumps({"pad": "x" * offset})[1:-1]
    tail = ',"ai_team":{"generated_at":"2020-01-01T00:00:00+00:00"}' if extra_stamp else ""
    return 'window.FPL_DATA = {' + pad + ',"generated_at":"' + stamp + ' UTC"' + tail + '};'


class DataAge(unittest.TestCase):
    def test_stamp_beyond_8500_bytes(self):
        text = js(8500, 5)
        self.assertGreater(text.index('"generated_at"'), 8500)
        self.assertEqual(data_age.age_hours(text, NOW), 5)

    def test_stamp_beyond_100000_bytes(self):
        text = js(100000, 13)
        self.assertGreater(text.index('"generated_at"'), 100000)
        self.assertEqual(data_age.age_hours(text, NOW), 13)

    def test_first_stamp_wins_over_nested_one(self):
        self.assertEqual(data_age.age_hours(js(10, 2), NOW), 2)

    def test_unreadable_gives_99_and_9999(self):
        self.assertEqual(data_age.age_hours("window.FPL_DATA = {}", NOW), 99)
        self.assertEqual(data_age.age_hours('{"generated_at":"garbage"}', NOW), 99)
        self.assertEqual(data_age.age_minutes("", NOW), 9999)

    def test_minutes(self):
        self.assertEqual(data_age.age_minutes(js(9000, 1), NOW), 60)

    def test_cli_prints_hours(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "data.js"
            stamp = (datetime.now(timezone.utc) - timedelta(hours=7, minutes=5)).strftime("%Y-%m-%d %H:%M")
            p.write_text('x' * 20000 + '"generated_at":"' + stamp + ' UTC"')
            out = subprocess.run([sys.executable, str(ROOT / "data_age.py"), str(p)], capture_output=True, text=True).stdout
            self.assertEqual(out.strip(), "7")
            out = subprocess.run([sys.executable, str(ROOT / "data_age.py"), str(Path(d) / "missing.js")], capture_output=True, text=True).stdout
            self.assertEqual(out.strip(), "99")


class WorkflowsHaveNoByteCap(unittest.TestCase):
    def test_no_fixed_size_reads(self):
        for f in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
            text = f.read_text()
            self.assertNotIn("read(4000)", text, f.name)
            self.assertNotIn("read(2000)", text, f.name)
            self.assertNotRegex(text, r"\.read\(\d+\)", f.name)

    def test_watchdog_and_live_use_the_helper(self):
        for n in ("watchdog.yml", "live.yml"):
            self.assertIn("data_age.py data.js", (ROOT / ".github" / "workflows" / n).read_text())


if __name__ == "__main__":
    unittest.main()
