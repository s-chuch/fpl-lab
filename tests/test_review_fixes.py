import re
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import ai_team
import chips

ROOT = Path(__file__).resolve().parent.parent


class TripleCaptainInPlay(unittest.TestCase):
    def test_line_from_live_picks_when_gameweek_not_finished(self):
        def get(url):
            if "picks" in url:
                return {"picks": [{"element": 1, "multiplier": 3, "is_captain": True}]}
            return {"elements": [{"id": 1, "stats": {"total_points": 7}}]}
        with mock.patch.object(chips, "get", get):
            out = chips.build_chip_net({"3xc_h2": 20}, [], {}, {"elements": [{"id": 1, "web_name": "A"}]}, 1)
        self.assertEqual(out["3xc_h2"]["net"], 7)


class AiFreeTransfersAfterChip(unittest.TestCase):
    def ft_into_gw20(self, chip, ft_after):
        seen = {}

        class Stop(Exception):
            pass

        def make_plan(gw, deadline, vals, state, *a, **k):
            seen["ft"] = state["ft"]
            raise Stop

        state = {"version": ai_team.VERSION, "squad": [], "buys": {}, "bank": 0, "ft": 2, "history": {},
                 "plan": {"gw": 19, "locked": True, "chip": chip, "ft_before": 2, "ft_after": ft_after,
                          "squad": [], "buys": {}, "bank": 0}}
        ctx = {"now": datetime(2027, 1, 2, tzinfo=timezone.utc), "deadline_state": {"next_gw": 20},
               "boot": {"events": [{"id": 20, "deadline_time": "2027-01-05T18:00:00Z"}], "elements": []},
               "fix_scan": lambda gw: {}}
        with mock.patch.object(ai_team, "make_plan", make_plan), mock.patch.object(ai_team, "player_values", lambda *a, **k: {}):
            with self.assertRaises(Stop):
                ai_team.update(state, ctx)
        return seen["ft"]

    def test_free_hit_and_wildcard_add_no_transfer(self):
        self.assertEqual(self.ft_into_gw20("freehit", 2), 2)
        self.assertEqual(self.ft_into_gw20("wildcard", 2), 2)

    def test_normal_week_still_adds_one(self):
        self.assertEqual(self.ft_into_gw20(None, 1), 2)


class StaticRules(unittest.TestCase):
    def test_no_fixed_league_or_chip_text(self):
        page = (ROOT / "index.html").read_text()
        self.assertNotIn("2nd · −2 vs 1st", page)
        self.assertNotIn("0 in room", (ROOT / "plan-intel.js").read_text())

    def test_wildcard_recompute_cannot_stop_the_push(self):
        flow = (ROOT / ".github/workflows/refresh.yml").read_text()
        loop = flow[flow.index("for attempt in"):]
        for line in loop.splitlines():
            if re.match(r"\s*python wildcard_recommend\.py", line):
                self.assertIn("||", line)


if __name__ == "__main__":
    unittest.main()
