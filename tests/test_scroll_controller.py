import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scroll_controller import ScrollController


class TestScrollController(unittest.TestCase):
    def make(self):
        return ScrollController(follow_speed=600.0, fallback_speed=100.0, grace=0.8)

    def test_initial_update_without_target_holds(self):
        controller = self.make()
        self.assertEqual(controller.update(0.1, None, False), 0.0)

    def test_no_target_after_grace_advances_at_fallback_speed(self):
        controller = self.make()
        controller.update(1.8, None, False)
        self.assertAlmostEqual(controller.view_y, 100.0)

    def test_target_moves_view_and_sets_locked(self):
        controller = self.make()
        controller.update(0.2, 500.0, False)
        self.assertTrue(controller.locked)
        self.assertGreater(controller.view_y, 0.0)
        self.assertLess(controller.view_y, 500.0)

    def test_paused_holds_view(self):
        controller = self.make()
        controller.update(0.2, 500.0, False)
        before = controller.view_y
        controller.update(1.0, None, True)
        self.assertEqual(controller.view_y, before)

    def test_mic_off_still_allows_fallback_scroll(self):
        controller = self.make()
        controller.mic_off(True)
        controller.update(1.8, None, False)
        self.assertAlmostEqual(controller.view_y, 100.0)

    def test_fallback_is_constant_speed_across_many_ticks(self):
        controller = self.make()
        for _ in range(50):
            controller.update(0.1, None, False)
        self.assertAlmostEqual(controller.view_y, 420.0, places=3)

    def test_rewind_resets_and_ignores_targets_for_two_seconds(self):
        controller = self.make()
        controller.update(0.2, 500.0, False)
        controller.rewind()
        self.assertEqual(controller.view_y, 0.0)
        controller.update(0.5, 500.0, False)
        self.assertEqual(controller.view_y, 0.0)


if __name__ == "__main__":
    unittest.main()
