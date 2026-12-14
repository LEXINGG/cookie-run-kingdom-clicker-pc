import os
import unittest
from unittest.mock import patch

import numpy as np

import clicker as c


class ClearFlowTests(unittest.TestCase):
    def setUp(self):
        self.ctx = c.make_ctx()
        self.gray = np.zeros((600, 800), dtype=np.uint8)
        self.scores = {}
        self.calls = []

        def find_best(_screen, template):
            name = next(
                (key for key, value in self.ctx["tpls"].items() if value is template),
                "other",
            )
            self.calls.append(name)
            return self.scores.get(name, (0.0, None))

        self.matcher = patch.object(c, "find_best", side_effect=find_best)
        self.matcher.start()
        self.addCleanup(self.matcher.stop)
        self.scores[c.CLEAR_TPL] = (0.95, (10, 10))

    def test_next_stage_clear_never_searches_for_ok(self):
        self.scores[c.NEXT_TPL] = (0.95, (30, 40))

        state, target = c.decide(self.gray, self.ctx, now=10.0)

        self.assertEqual(state, "victory")
        self.assertEqual(target[0], c.NEXT_TPL)
        self.assertNotIn(c.OK_TPL, self.calls)

    def test_ok_is_searched_only_after_clear_grace_and_clicked_once(self):
        state, target = c.decide(self.gray, self.ctx, now=10.0)
        self.assertEqual((state, target), ("clear", None))
        self.assertNotIn(c.OK_TPL, self.calls)

        self.scores[c.OK_TPL] = (0.96, (100, 120))
        state, target = c.decide(
            self.gray, self.ctx, now=10.0 + c.CLEAR_NEXT_STAGE_GRACE
        )
        self.assertEqual(state, "clear")
        self.assertEqual(target[0], c.OK_TPL)
        c.record_click(self.ctx, target[0])

        ok_search_count = self.calls.count(c.OK_TPL)
        state, target = c.decide(self.gray, self.ctx, now=20.0)
        self.assertEqual((state, target), ("other", None))
        self.assertEqual(self.calls.count(c.OK_TPL), ok_search_count)

    def test_absent_ok_times_out_resets_clear_and_continues_map(self):
        self.scores[c.VICTORY_TPL] = (0.95, (20, 20))
        self.scores[c.EPISODE_TPL] = (0.95, (60, 70))
        c.decide(self.gray, self.ctx, now=10.0)
        search_started = 10.0 + c.CLEAR_NEXT_STAGE_GRACE
        state, target = c.decide(self.gray, self.ctx, now=search_started)
        self.assertEqual((state, target), ("clear", None))

        state, target = c.decide(
            self.gray,
            self.ctx,
            now=search_started + c.OK_SEARCH_TIMEOUT,
        )
        self.assertEqual(state, "other")
        self.assertEqual(target[0], c.EPISODE_TPL)
        self.assertNotEqual(target[0], "tap")
        self.assertTrue(self.ctx["episode_ok_attempted"])
        self.assertIsNone(self.ctx["clear_started_at"])
        self.assertIsNone(self.ctx["ok_search_deadline"])

        ok_search_count = self.calls.count(c.OK_TPL)
        state, target = c.decide(
            self.gray,
            self.ctx,
            now=search_started + c.OK_SEARCH_TIMEOUT + 1,
        )
        self.assertEqual(state, "other")
        self.assertEqual(target[0], c.EPISODE_TPL)
        self.assertNotEqual(target[0], "tap")
        self.assertEqual(self.calls.count(c.OK_TPL), ok_search_count)

        self.scores[c.CLEAR_TPL] = (0.0, None)
        state, target = c.decide(
            self.gray,
            self.ctx,
            now=search_started + c.OK_SEARCH_TIMEOUT + 2,
        )
        self.assertEqual(state, "other")
        self.assertEqual(target[0], c.EPISODE_TPL)
        self.assertNotEqual(target[0], "tap")
        self.assertEqual(self.calls.count(c.OK_TPL), ok_search_count)

    def test_ordinary_victory_keeps_tap_fallback_until_next_stage_appears(self):
        self.scores[c.CLEAR_TPL] = (0.0, None)
        self.scores[c.VICTORY_TPL] = (0.95, (20, 20))

        state, target = c.decide(self.gray, self.ctx, now=10.0)

        self.assertEqual(state, "victory")
        self.assertEqual(target[0], "tap")
        self.assertEqual(target[2], (400, 210))

    def test_next_stage_appearing_during_grace_skips_ok_search(self):
        c.decide(self.gray, self.ctx, now=10.0)
        self.scores[c.NEXT_TPL] = (0.95, (30, 40))

        state, target = c.decide(
            self.gray,
            self.ctx,
            now=10.0 + c.CLEAR_NEXT_STAGE_GRACE + 1,
        )

        self.assertEqual(state, "victory")
        self.assertEqual(target[0], c.NEXT_TPL)
        self.assertNotIn(c.OK_TPL, self.calls)

    def test_clicked_next_stage_suppresses_ok_until_clear_disappears(self):
        self.scores[c.NEXT_TPL] = (0.95, (30, 40))
        _, target = c.decide(self.gray, self.ctx, now=10.0)
        c.record_click(self.ctx, target[0])

        self.scores[c.NEXT_TPL] = (0.0, None)
        self.calls.clear()
        state, target = c.decide(
            self.gray,
            self.ctx,
            now=10.0 + c.CLEAR_NEXT_STAGE_GRACE + c.OK_SEARCH_TIMEOUT,
        )

        self.assertEqual(target, None)
        self.assertNotIn(c.OK_TPL, self.calls)

    def test_episode_transition_rearms_optional_ok_for_next_episode(self):
        self.ctx["episode_ok_attempted"] = True
        c.record_click(self.ctx, c.EPISODE_TPL)

        state, target = c.decide(self.gray, self.ctx, now=10.0)

        self.assertEqual((state, target), ("clear", None))
        self.assertFalse(self.ctx["episode_ok_attempted"])
        self.assertNotIn(c.OK_TPL, self.calls)

    def test_all_required_templates_load_from_project_resources(self):
        self.assertIn(c.CLEAR_TPL, self.ctx["tpls"])
        self.assertIn(c.OK_TPL, self.ctx["tpls"])
        self.assertEqual(self.ctx["tpls"][c.OK_TPL].shape, (53, 197))

    def test_templates_fall_back_to_bundled_resource_directory(self):
        executable_dir = os.path.join(c.BASE_DIR, "_missing_exe_assets")
        with patch.object(c, "BASE_DIR", executable_dir), patch.object(
            c, "RESOURCE_DIR", os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        ):
            ctx = c.make_ctx()

        self.assertIn(c.OK_TPL, ctx["tpls"])
        self.assertEqual(len(ctx["stages"]), len(self.ctx["stages"]))


if __name__ == "__main__":
    unittest.main()
