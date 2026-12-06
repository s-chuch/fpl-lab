import sys, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import understat, signals, check_data


class UnderstatDown(unittest.TestCase):
    def test_maintenance_page_gives_a_clear_error(self):
        class R:
            headers = {}
            def read(self): return b"<html>We will come back soon</html>"
            def __enter__(self): return self
            def __exit__(self, *a): return False
        with mock.patch.object(understat.urllib.request, "urlopen", return_value=R()):
            with self.assertRaises(RuntimeError) as c:
                understat._get("/x", "/y")
        self.assertIn("maintenance page", str(c.exception))

    def test_available_never_raises(self):
        with mock.patch.object(understat, "_get", side_effect=RuntimeError("down")):
            ok, note = understat.available()
        self.assertFalse(ok); self.assertIn("down", note)

    def test_fpl_fallback_is_not_recorded_in_the_track_record(self):
        boot = {"elements": [], "events": []}
        log = signals.update_volume_log({}, {"source": "fpl", "goal": [{"eid": 1, "name": "A", "club": "X"}], "assist": []}, {"next_gw": 20}, boot)
        self.assertNotIn("gw20", log)

    def test_check_data_warns_but_does_not_fail(self):
        d = {"_health": {"understat": {"ok": True, "empty": True, "since": "2026-11-06 10:00 UTC", "note": "maintenance page"}}}
        probs = [p for p in check_data.check("data.js", d) if "nderstat" in p]
        self.assertEqual(probs, [])


if __name__ == "__main__":
    unittest.main()
