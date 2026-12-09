import sys
import time
import unittest
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from teleprompter import Teleprompter

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "sample_master.md"
SECOND_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "second_master.md"


class TestAppWiring(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.app = Teleprompter(self.root, script_path=FIXTURE)

    def tearDown(self):
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def test_no_scroll_without_voice(self):
        self.app.mic_enabled = False
        self.app.paused = False
        self.app.last_match = 0.0
        self.app.controller.view_y = 200.0
        self.app.target_y = 500.0
        self.app.step(1.8)
        self.assertAlmostEqual(self.app.controller.view_y, 200.0)
        self.assertAlmostEqual(self.app.current_target, 200.0)

    def test_no_fallback_advance_without_voice(self):
        self.app.mic_enabled = False
        self.app.paused = False
        self.app.last_match = 0.0
        before = self.app.matcher.current_index()
        self.app.step(2.0)
        self.assertEqual(self.app.matcher.current_index(), before)

    def test_fallback_when_voice_heard_but_unmatched(self):
        self.app.mic_enabled = True
        self.app.paused = False
        self.app.last_match = 0.0
        self.app.last_voice = time.monotonic()
        self.app.fallback_speed.set(100)
        self.app.controller.view_y = 0.0
        self.app.step(1.8)
        self.assertAlmostEqual(self.app.controller.view_y, 100.0)
        self.assertIsNone(self.app.current_target)

    def test_matcher_advances_during_voice_fallback(self):
        self.app.mic_enabled = True
        self.app.paused = False
        self.app.last_match = 0.0
        self.app.last_voice = time.monotonic()
        before = self.app.matcher.current_index()
        self.app.step(2.0)
        self.assertEqual(self.app.matcher.current_index(), before + 5)

    def test_status_during_voice_fallback(self):
        self.app.paused = False
        self.app.voice_fresh = False
        self.app.voice_recent = True
        self.app.update_status()
        self.assertEqual(self.app.status.get(), "fallback - searching script")

    def test_pause_discards_recognition(self):
        self.app.paused = True
        before = self.app.matcher.current_index()
        accepted = self.app.accept_transcript(["Alpha", "beta", "gamma"])
        self.assertFalse(accepted)
        self.assertEqual(self.app.matcher.current_index(), before)

    def test_rewind_suppresses_transcripts_for_two_seconds(self):
        self.app.mic_enabled = True
        self.app.paused = False
        self.app.rewind()
        before = self.app.matcher.current_index()
        self.assertFalse(self.app.accept_transcript(["Alpha", "beta", "gamma"]))
        self.assertEqual(self.app.matcher.current_index(), before)
        self.app.suppress_feed_until = 0.0
        self.assertTrue(self.app.accept_transcript(["Alpha", "beta", "gamma"]))

    def test_gesture_callback_marshals_to_ui_thread(self):
        self.app.paused = False
        scheduled = []
        original = self.root.after
        self.root.after = lambda delay, func=None, *args: scheduled.append((delay, func, args))
        self.app.on_gesture("palm", None)
        self.root.after = original
        self.assertTrue(scheduled)
        self.assertFalse(self.app.paused)
        for _ in range(3):
            self.app._apply_gesture("palm")
        self.assertTrue(self.app.paused)

    def test_up_gesture_waits_for_three_stable_frames(self):
        self.app.controller.view_y = 1000.0
        for _ in range(2):
            self.app._apply_gesture("up")
            self.app.step(0.1)
        self.assertEqual(self.app.controller.view_y, 1000.0)
        self.app._apply_gesture("up")
        self.app.step(0.5)
        self.assertLess(self.app.controller.view_y, 1000.0)

    def test_up_gesture_rewinds_one_screen_per_second(self):
        self.app.controller.view_y = 2000.0
        self.app.total_pixels = 5000.0
        for _ in range(3):
            self.app._apply_gesture("up")
        self.app.step(0.5)
        pixels = max(120.0, self.app.text.winfo_height())
        self.assertAlmostEqual(2000.0 - self.app.controller.view_y, pixels * 0.5)
        self.app.step(0.5)
        self.assertAlmostEqual(2000.0 - self.app.controller.view_y, pixels)
        self.assertEqual(self.app.status.get(), "rewinding - gesture")

    def test_up_gesture_stops_when_released(self):
        self.app.controller.view_y = 1000.0
        for _ in range(3):
            self.app._apply_gesture("up")
        self.app.step(0.5)
        stopped = self.app.controller.view_y
        self.app._apply_gesture("none")
        self.app.step(0.5)
        self.assertEqual(self.app.controller.view_y, stopped)

    def test_up_gesture_reseeks_matcher_and_invalidates_matches(self):
        self.app.matcher.seek_fraction(0.8)
        self.app.controller.view_y = 1000.0
        self.app.total_pixels = 2000.0
        before = self.app.matcher.current_index()
        generation = self.app.generation
        for _ in range(3):
            self.app._apply_gesture("up")
        self.app.step(0.25)
        self.assertLess(self.app.matcher.current_index(), before)
        self.assertGreater(self.app.generation, generation)
        self.assertEqual(self.app.last_match, 0.0)
        self.assertEqual(self.app.last_voice, 0.0)

    def test_up_gesture_clamps_at_top(self):
        self.app.controller.view_y = 10.0
        for _ in range(3):
            self.app._apply_gesture("up")
        self.app.step(1.0)
        self.assertEqual(self.app.controller.view_y, 0.0)

    def test_up_gesture_stops_when_camera_frames_stop(self):
        self.app.controller.view_y = 1000.0
        for _ in range(3):
            self.app._apply_gesture("up")
        self.app.last_gesture_frame = time.monotonic() - 1.0
        self.app.step(0.5)
        self.assertEqual(self.app.controller.view_y, 1000.0)

    def test_camera_choice_default_matches_camera_index(self):
        self.assertEqual(self.app.camera_choice.get(), "0")
        self.assertEqual(self.app.camera_index.get(), 0)

    def test_camera_off_clears_gesture_pause(self):
        self.app.started = True
        self.app.paused = True
        self.app.pause_source = "gesture"
        self.app.gesture = "palm"
        self.app.last_gesture = "palm"
        self.app.camera_index.set(-1)
        self.app._start_gesture_reader()
        self.assertFalse(self.app.paused)
        self.assertEqual(self.app.gesture, "none")

    def test_stale_palm_auto_resumes(self):
        self.app.started = True
        self.app.paused = True
        self.app.pause_source = "gesture"
        self.app.gesture = "palm"
        self.app.last_gesture_frame = time.monotonic() - 5.0
        self.app.step(0.1)
        self.assertFalse(self.app.paused)

    def test_manual_pause_survives_camera_off(self):
        self.app.started = True
        self.app.paused = True
        self.app.pause_source = "manual"
        self.app.camera_index.set(-1)
        self.app._start_gesture_reader()
        self.assertTrue(self.app.paused)

    def test_camera_choice_change_applies_automatically(self):
        calls = []
        self.app.restart_gestures = lambda: calls.append(True)
        self.app.camera_choice.set("2")
        self.assertEqual(self.app.camera_index.get(), 2)
        self.assertTrue(calls)

    def test_camera_source_none_disables_gestures(self):
        self.app.restart_gestures = lambda: None
        self.app.camera_choice.set("none")
        self.app.on_camera_source_change()
        self.assertEqual(self.app.camera_index.get(), -1)

    @patch("teleprompter.GestureReader")
    def test_gesture_reader_error_is_shown(self, reader_class):
        reader = reader_class.return_value
        reader.start.return_value = False
        reader.error = "hand model missing - run download_models.py"
        original = self.root.after
        self.root.after = lambda delay, func=None, *args: func(*args) if func else None
        try:
            self.app._start_gesture_reader()
        finally:
            self.root.after = original
        self.assertEqual(
            self.app.preview.cget("text"),
            "hand model missing - run download_models.py",
        )

    def test_camera_source_selects_index(self):
        self.app.restart_gestures = lambda: None
        self.app.camera_choice.set("2")
        self.app.on_camera_source_change()
        self.assertEqual(self.app.camera_index.get(), 2)

    def test_camera_change_restarts_reader(self):
        calls = []
        self.app.restart_gestures = lambda: calls.append(True)
        self.app.camera_index.set(2)
        self.app.on_camera_change()
        self.assertEqual(calls, [True])

    def test_status_reports_paused_first(self):
        self.app.paused = True
        self.app.started = True
        self.app.mic_enabled = True
        self.app.update_status()
        self.assertEqual(self.app.status.get(), "paused")

    def test_holds_after_countdown_until_first_word(self):
        self.app.paused = False
        self.app.awaiting_first_word = True
        self.app.last_match = 0.0
        self.app.step(3.0)
        self.assertEqual(self.app.controller.view_y, 0.0)
        self.assertEqual(self.app.current_index, self.app.word_indices[0])

    def test_first_recognised_word_releases_the_hold(self):
        self.app.mic_enabled = True
        self.app.paused = False
        self.app.awaiting_first_word = True
        result = self.app.feed_transcript(["Alpha", "beta", "gamma"])
        index, generation = result
        self.app.on_match(index, generation)
        self.assertFalse(self.app.awaiting_first_word)
        self.app.last_match = time.monotonic()
        self.app.target_y = 500.0
        self.app.step(2.0)
        self.assertGreater(self.app.controller.view_y, 0.0)

    def test_text_is_horizontally_centred(self):
        self.assertEqual(self.app.text.tag_cget("centre", "justify"), "center")
        ranges = self.app.text.tag_ranges("centre")
        self.assertTrue(ranges)

    def test_window_is_centred_on_screen(self):
        self.root.update()
        geometry = self.app.root.geometry()
        self.assertIn("+", geometry)
        width = self.app.root.winfo_screenwidth()
        height = self.app.root.winfo_screenheight()
        size, x, y = geometry.split("+")[:3]
        self.assertEqual(size, "1000x680")
        self.assertLessEqual(abs(int(x) - (width - 1000) // 2), 1)
        self.assertLessEqual(abs(int(y) - (height - 680) // 2), 1)

    def test_mouse_wheel_scrolls_and_holds(self):
        class Event:
            delta = -120
            num = None

        self.app.last_match = time.monotonic()
        self.app.controller.view_y = 500.0
        self.assertEqual(self.app.on_mouse_wheel(Event()), "break")
        self.assertAlmostEqual(self.app.controller.view_y, 620.0)
        self.assertEqual(self.app.last_match, 0.0)

    def test_mouse_wheel_up_scrolls_back(self):
        class Event:
            delta = 120
            num = None

        self.app.controller.view_y = 500.0
        self.app.on_mouse_wheel(Event())
        self.assertAlmostEqual(self.app.controller.view_y, 380.0)

    def test_mouse_wheel_seeks_matcher_to_new_position(self):
        class Event:
            delta = -120
            num = None

        self.app.total_pixels = 1000
        self.app.controller.view_y = 850.0
        before = self.app.matcher.current_index()
        self.app.on_mouse_wheel(Event())
        self.assertGreater(self.app.matcher.current_index(), before)

    def test_default_text_size_is_30(self):
        self.assertEqual(self.app.font_size.get(), 30)

    def test_active_word_is_second_line_from_top(self):
        self.app.root.geometry("1000x680")
        self.app.root.update()
        self.app.refresh_metrics()
        index = self.app.word_indices[0]
        self.app.highlight(index)
        font = tkfont.Font(font=self.app.text.cget("font"))
        expected = max(0.0, self.app.word_offset(index)
                       - font.metrics("linespace") - 8)
        self.assertAlmostEqual(self.app.target_y, expected)

    def test_perf_line_format(self):
        line = self.app.format_perf_line(12.5, 300.0, 3, 0.8, 16.7, 5.2)
        self.assertIn("cpu=12.5%", line)
        self.assertIn("rss=300MB", line)
        self.assertIn("queue=3", line)

    def test_vosk_words_extracted(self):
        result = {"result": [{"word": "ben"}, {"word": "flew"}]}
        self.assertEqual(self.app.vosk_words(result), ["ben", "flew"])

    def test_heard_updates_while_paused(self):
        self.app.paused = True
        original = self.root.after
        self.root.after = lambda delay, func=None, *args: (func(*args) if func else None)
        self.app.update_heard(["hello", "world"], 0.05)
        self.root.after = original
        self.assertEqual(self.app.heard.get(), "heard: hello world")

    def test_heard_shows_sound_with_no_words(self):
        original = self.root.after
        self.root.after = lambda delay, func=None, *args: (func(*args) if func else None)
        self.app.update_heard([], 0.02)
        self.root.after = original
        self.assertEqual(self.app.heard.get(), "heard: sound detected, no words")

    def test_mic_is_on_by_default(self):
        self.assertTrue(self.app.mic_enabled)

    def test_status_while_waiting_for_first_word(self):
        self.app.mic_enabled = False
        self.app.paused = False
        self.app.awaiting_first_word = True
        self.app.update_status()
        self.assertEqual(self.app.status.get(), "waiting for first word")

    def test_default_fallback_speed_and_camera(self):
        self.assertEqual(self.app.fallback_speed.get(), 60)
        self.assertEqual(self.app.camera_index.get(), 0)
        self.assertEqual(self.app.mic_index.get(), "default")
        self.assertEqual(self.app.voice_model.get(), "small")
        self.assertEqual(self.app.RMS_GATE, 0.004)

    def test_status_when_mic_is_listening_for_first_word(self):
        self.app.paused = False
        self.app.awaiting_first_word = True
        self.app.mic_enabled = True
        self.app.update_status()
        self.assertTrue(self.app.status.get().startswith("listening - speak now"))

    def test_status_before_first_start_invites_start(self):
        self.app.update_status()
        self.assertEqual(self.app.status.get(), "press Start / Pause")

    def test_live_speech_advances_highlight(self):
        self.app.mic_enabled = True
        self.app.paused = False
        before = self.app.current_index
        result = self.app.feed_transcript(["Alpha", "beta", "gamma"])
        self.assertIsNotNone(result)
        index, generation = result
        self.app.on_match(index, generation)
        self.assertNotEqual(self.app.current_index, before)
        self.assertGreaterEqual(self.app.target_y, 0.0)

    def test_stale_match_after_rewind_is_discarded(self):
        self.app.mic_enabled = True
        self.app.paused = False
        result = self.app.feed_transcript(["Alpha", "beta", "gamma"])
        index, generation = result
        self.app.rewind()
        self.app.on_match(index, generation)
        self.assertEqual(self.app.current_index, self.app.word_indices[0])

    def test_fallback_does_not_move_highlight_without_speech(self):
        self.app.mic_enabled = False
        self.app.paused = False
        self.app.last_match = 0.0
        before = self.app.current_index
        self.app.step(5.0)
        self.assertEqual(self.app.current_index, before)
        self.assertEqual(self.app.matcher.current_index(), before)

    def test_single_word_transcript_is_ignored(self):
        self.app.mic_enabled = True
        self.app.paused = False
        self.assertIsNone(self.app.feed_transcript(["the"]))

    def test_metrics_refresh_after_window_is_mapped(self):
        self.root.geometry("900x700")
        self.root.update()
        self.app.refresh_metrics()
        self.assertGreater(self.app.total_pixels, 1000)

    def test_view_never_reports_negative_scroll_position(self):
        self.root.geometry("1000x680")
        self.root.update()
        self.app.refresh_metrics()
        self.app.paused = False
        self.app.last_match = 0.0
        for _ in range(200):
            self.app.step(0.05)
            self.assertGreaterEqual(self.app.text.yview()[0], 0.0)

    def test_suppression_uses_wall_clock(self):
        self.app.mic_enabled = True
        self.app.paused = False
        self.app.suppress_feed_until = time.monotonic() + 2.0
        self.assertFalse(self.app.accept_transcript(["Alpha", "beta", "gamma"]))
        self.app.suppress_feed_until = time.monotonic() - 1.0
        self.assertTrue(self.app.accept_transcript(["Alpha", "beta", "gamma"]))


    def test_load_script_replaces_tokens_and_title(self):
        self.app.controller.view_y = 500.0
        self.app.target_y = 400.0
        self.app.paused = False
        self.app.started = True
        self.app.load_script(SECOND_FIXTURE)
        self.assertEqual(self.root.title(), "second_master — Teleprompter")
        words = [t.text for t in self.app.tokens if t.kind == "word"]
        self.assertEqual(words[0], "Second")
        self.assertEqual(self.app.current_index, self.app.word_indices[0])
        self.assertEqual(self.app.matcher.current_index(), self.app.word_indices[0])
        self.assertTrue(self.app.paused)
        self.assertFalse(self.app.started)
        self.assertGreaterEqual(self.app.target_y, 0.0)
        self.assertEqual(self.app.controller.view_y, 0.0)
        self.assertEqual(self.app.status.get(), "press Start / Pause")

    def test_failed_load_preserves_current_script(self):
        old_tokens = self.app.tokens
        old_matcher = self.app.matcher
        old_title = self.root.title()
        old_index = self.app.current_index
        with self.assertRaises(FileNotFoundError):
            self.app.load_script(SECOND_FIXTURE.parent / "missing.md")
        self.assertIs(self.app.tokens, old_tokens)
        self.assertIs(self.app.matcher, old_matcher)
        self.assertEqual(self.root.title(), old_title)
        self.assertEqual(self.app.current_index, old_index)


    def test_stale_worker_generation_cannot_feed_after_reload(self):
        self.app.paused = False
        self.app.mic_enabled = True
        old_worker_generation = self.app.mic_generation
        self.app.load_script(SECOND_FIXTURE)
        self.app.paused = False
        before = self.app.matcher.current_index()
        result = self.app.feed_transcript(
            ["Second", "script", "words"],
            worker_generation=old_worker_generation,
        )
        self.assertIsNone(result)
        self.assertEqual(self.app.matcher.current_index(), before)

    def test_close_after_camera_off(self):
        self.app.camera_index.set(-1)
        self.app._start_gesture_reader()
        self.assertIsNone(self.app.gesture_reader)
        self.app.close()
        self.assertFalse(self.app.running)


    def test_up_gesture_rewind_rejects_voice_match_and_release_does_not_move(self):
        self.app.paused = False
        self.app.started = True
        self.app.awaiting_first_word = False
        self.app.mic_enabled = True
        self.app.controller.view_y = 3000.0
        self.app.total_pixels = 5000.0
        self.app.target_y = 2500.0
        for _ in range(3):
            self.app._apply_gesture("up")
        self.app.step(0.1)
        rewound_y = self.app.controller.view_y
        self.assertLess(rewound_y, 3000.0)
        result = self.app.feed_transcript(["Alpha", "beta", "gamma"])
        self.assertIsNone(result)
        self.app._apply_gesture("none")
        self.app.step(0.1)
        self.assertEqual(self.app.controller.view_y, rewound_y)
        self.assertEqual(self.app.last_match, 0.0)


if __name__ == "__main__":
    unittest.main()
