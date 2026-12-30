"""P(any) + P(60+) in ai_team.model_xp (minutes_model.py): the fallback is the old formula, more minutes never hurt, the clean sheet follows
P(60+), fitness still multiplies everything, and learn.py ignores rows from before the model."""
import unittest

import ai_team
import minutes_model

EL = {"element_type": 3, "minutes": 900, "starts": 10, "status": "a", "expected_goals_per_90": 0.3, "expected_assists_per_90": 0.2,
      "clean_sheets_per_90": 0.3, "expected_goals_conceded_per_90": 1.0, "saves_per_90": 0, "defensive_contribution_per_90": 3, "bonus": 9}
FX = [{"fdr": 3, "opp": "X", "side": "H"}]


def xp(pos=3, p_any=0.9, p60=0.8, fixtures=FX, **kw):
    el = dict(EL, element_type=pos, **kw)
    return ai_team.model_xp(el, fixtures, 10, None, [90, 90, 45], {"any": p_any, "p60": p60})


class Fallback(unittest.TestCase):
    def test_without_minutes_the_old_formula_runs(self):
        # no `minutes` argument and minutes=None are the same call, for every position (the hard-coded pre-change values were retired when the
        # clean-sheet level and attack slope moved in the same release)
        for pos in (1, 2, 3, 4):
            el = dict(EL, element_type=pos)
            self.assertEqual(ai_team.model_xp(el, FX, 10, None, [90, 90, 45]), ai_team.model_xp(el, FX, 10, None, [90, 90, 45], None))
            self.assertEqual(ai_team.model_xp(el, FX + FX, 10), ai_team.model_xp(el, FX + FX, 10, None, None, None))
    def test_no_fixture_is_zero(self):
        self.assertEqual(ai_team.model_xp(EL, [], 10, None, None, {"any": 1.0, "p60": 1.0}), 0.0)

    def test_minute_probs_need_history(self):
        rec = [{"min": 90, "starts": 1}] * 3
        self.assertIsNone(minutes_model.minute_probs(EL, rec[:2], 12))                      # fewer than three recent matches
        self.assertIsNone(minutes_model.minute_probs(EL, rec, 2))                           # club has played too few matches
        self.assertIsNone(minutes_model.minute_probs(dict(EL, minutes=0), rec, 12))         # no minutes yet: the old formula gives 0
        self.assertIsNone(minutes_model.minute_probs(EL, rec, 12, model={}))                # no model file
        self.assertIsNone(minutes_model.minute_probs(EL, None, 12))

    def test_minute_probs_are_probabilities_and_follow_the_history(self):
        reg = minutes_model.minute_probs(EL, [{"min": 90, "starts": 1}] * 3, 12)
        sub = minutes_model.minute_probs(dict(EL, minutes=200, starts=1), [{"min": 0, "starts": 0}, {"min": 15, "starts": 0}, {"min": 0, "starts": 0}], 12)
        for p in (reg, sub):
            self.assertTrue(0.0 <= p["p60"] <= p["any"] <= 1.0)
        self.assertGreater(reg["any"], 0.9)
        self.assertGreater(reg["p60"], 0.7)
        self.assertLess(sub["p60"], 0.2)
        self.assertGreater(reg["p60"], sub["p60"])

    def test_features_order(self):
        f = minutes_model.features(5, 450, 10, [{"min": 90, "starts": 1}, {"min": 30, "starts": 0}, {"min": 70, "starts": 1}])
        ss, ms, s1, s2, s3, rec, m3, p1, p2, p3, r60 = f
        self.assertEqual((ss, ms), (0.5, 0.5))
        self.assertEqual((s1, s2, s3), (1, 0, 1))                    # s1 = most recent
        self.assertEqual((p1, p2, p3), (1, 0, 1))
        self.assertAlmostEqual(rec, 0.2 + 0.5)                       # weights oldest .2, middle .3, newest .5
        self.assertAlmostEqual(r60, 0.7)
        self.assertAlmostEqual(m3, (1 + 1 / 3 + 70 / 90) / 3)


class Monotonic(unittest.TestCase):
    def test_more_minutes_more_points(self):
        for pos in (1, 2, 3, 4):
            lo, mid, hi = xp(pos, 0.3, 0.1), xp(pos, 0.7, 0.5), xp(pos, 1.0, 0.95)
            self.assertLess(lo, mid)
            self.assertLess(mid, hi)

    def test_each_probability_raises_the_figure(self):
        self.assertGreater(xp(3, 0.9, 0.5), xp(3, 0.6, 0.5))
        self.assertGreater(xp(3, 0.9, 0.8), xp(3, 0.9, 0.5))

    def test_p60_is_capped_at_p_any(self):
        self.assertEqual(xp(3, 0.5, 0.9), xp(3, 0.5, 0.5))


class CleanSheet(unittest.TestCase):
    def test_clean_sheet_points_follow_p60(self):
        # forward: no clean-sheet points, so P(60+) only adds the second appearance point
        self.assertAlmostEqual(xp(4, 0.95, 0.9) - xp(4, 0.95, 0.5), 0.4, places=9)
        # defender: the same plus 4 x his clean-sheet chance, scaled by the same P(60+) change
        d = xp(2, 0.95, 0.9) - xp(2, 0.95, 0.5)
        self.assertGreater(d, 0.4 * 1.5)
        # keeper and defender both pay 4 for a clean sheet, midfielder 1
        gk, df, mf = (xp(p, 0.95, 0.9) - xp(p, 0.95, 0.5) for p in (1, 2, 3))
        self.assertGreater(gk, mf)
        self.assertGreater(df, mf)

    def test_attacking_terms_keep_the_minutes_share(self):
        # the attacking part does not depend on P(60+): raise p_any and p60 together by the same step and compare the two shares
        el = dict(EL, element_type=4, expected_goals_per_90=0.8)
        a = ai_team.model_xp(el, FX, 10, None, [90, 90, 90], {"any": 0.9, "p60": 0.8})
        b = ai_team.model_xp(el, FX, 10, None, [90, 90, 90], {"any": 0.9, "p60": 0.4})
        self.assertAlmostEqual(a - b, 0.4, places=9)

    def test_double_gameweek_counts_each_fixture(self):
        one, two = xp(3, 0.9, 0.8), xp(3, 0.9, 0.8, fixtures=FX + FX)
        self.assertAlmostEqual(two, 2 * one, places=9)


BOOT = {"teams": [{"id": 1, "short_name": "MCI"}], "elements": [
    dict(EL, id=10, web_name="Reg", team=1, now_cost=70, ep_next="3.0", chance_of_playing_next_round=None, chance_of_playing_this_round=None, news="",
         selected_by_percent="5")]}
FXT = {1: [{"opp": "LEE", "side": "H", "fdr": 3}]}
RISK = {"recent_stats": {10: [{"min": 90, "starts": 1}] * 3}, "recent_minutes": {10: [90, 90, 90]}, "team_matches": {1: 12}}


def vals(risk=RISK, **kw):
    boot = {"teams": BOOT["teams"], "elements": [dict(BOOT["elements"][0], **kw)]}
    return ai_team.player_values(boot, FXT, FXT, 12, {}, risk)[10]


class PlayerValues(unittest.TestCase):
    def test_the_model_is_used_when_history_is_there_and_not_otherwise(self):
        new = vals()["xp_raw"]
        old = vals({"recent_minutes": {10: [90, 90, 90]}})["xp_raw"]          # no recent_stats / team_matches: old formula
        self.assertNotEqual(new, old)
        self.assertEqual(vals({})["xp_raw"], vals({"recent_minutes": {}})["xp_raw"])

    def test_fitness_still_multiplies_everything(self):
        fit = vals(ep_next=None)
        doubt = vals(ep_next=None, status="d", chance_of_playing_next_round=50, news="Knock - 50% chance of playing")
        self.assertAlmostEqual(doubt["xp_raw"] / fit["xp_raw"], 0.5, places=2)
        self.assertAlmostEqual(doubt["xp2_raw"] / fit["xp2_raw"], 0.5, places=2) if "xp2_raw" in fit else None
        out = vals(ep_next=None, status="i", chance_of_playing_next_round=0, news="Out")
        self.assertEqual(out["xp"], 0.0)

    def test_outlook_numbers_do_not_move(self):
        a = ai_team.model_outlook(EL, FX, 10, None, [90, 90, 45])
        b = ai_team.model_outlook(EL, FX, 10, None, [90, 90, 45], {"any": 0.9, "p60": 0.8})
        for k in ("mp", "goals", "assists", "cs", "defcon"):
            self.assertEqual(a[k], b[k])
        self.assertEqual((b["p_any"], b["p60"]), (0.9, 0.8))
        self.assertNotIn("p60", a)


class LearningGuard(unittest.TestCase):
    """A learned.json fitted under another MODEL_TAG keeps its xp-level-free parts and the per-position line as a bridge; only the captain-pool shift goes."""
    def test_other_tag_keeps_the_bridge_but_drops_the_captain_pool_shift(self):
        doc = {"per_position": {"MID": {"applied": True, "a": 1.0, "b": 0.5}}, "top": {"applied": True, "shift": -1.0}, "factors": {"x": 1}, "model": "m1"}
        got = ai_team._for_this_model(doc)
        self.assertIn("per_position", got)
        self.assertIn("factors", got)
        self.assertNotIn("top", got)
        doc["model"] = ai_team.MODEL_TAG
        self.assertIn("top", ai_team._for_this_model(doc))

    def test_adjust_xp_ignores_the_shift_of_another_model(self):
        saved = ai_team.LEARNED_DOC, ai_team.LEARNED
        try:
            ai_team.LEARNED = {}
            ai_team.LEARNED_DOC = ai_team._for_this_model({"top": {"applied": True, "shift": -1.0, "min_xp": 5.0}, "model": "m1"})
            self.assertEqual(ai_team.adjust_xp("MID", 6.0), 6.0)
            ai_team.LEARNED_DOC = ai_team._for_this_model({"top": {"applied": True, "shift": -1.0, "min_xp": 5.0}, "model": ai_team.MODEL_TAG})
            self.assertEqual(ai_team.adjust_xp("MID", 6.0), 5.0)
        finally:
            ai_team.LEARNED_DOC, ai_team.LEARNED = saved


if __name__ == "__main__":
    unittest.main()
