import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gestures import GestureReader, classify_landmarks, ensure_model

PAIRS = [(4, 3), (8, 6), (12, 10), (16, 14), (20, 18)]


def fake_landmarks(extended):
    """Wrist at origin, PIPs at 0.5, tips at 0.9 (extended) or 0.3 (folded)."""
    points = [[0.0, 0.0, 0.0] for _ in range(21)]
    for i, (tip, pip) in enumerate(PAIRS):
        points[pip][1] = 0.5
        points[tip][1] = 0.9 if i in extended else 0.3
    return [tuple(p) for p in points]


class TestGestures(unittest.TestCase):
    def test_pointing_up(self):
        self.assertEqual(classify_landmarks(fake_landmarks({1})), "up")

    def test_pointing_up_with_thumb_extended(self):
        self.assertEqual(classify_landmarks(fake_landmarks({0, 1})), "up")

    def test_open_palm(self):
        self.assertEqual(classify_landmarks(fake_landmarks({0, 1, 2, 3, 4})), "palm")

    def test_fist(self):
        self.assertEqual(classify_landmarks(fake_landmarks(set())), "fist")

    def test_too_few_landmarks(self):
        self.assertEqual(classify_landmarks([(0.0, 0.0, 0.0)] * 5), "none")

    def test_hand_model_is_downloaded_only_once(self):
        calls = []

        def download(destination):
            calls.append(destination)
            destination.write_bytes(b"model" * 20)

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "hand_landmarker.task"
            ensure_model(path, download)
            ensure_model(path, download)
            self.assertEqual(len(calls), 1)
            self.assertTrue(path.exists())

    @patch("gestures.hand_model_ready", return_value=False)
    @patch("gestures.ensure_model")
    def test_missing_hand_model_does_not_download(self, ensure, ready):
        callback = Mock()
        reader = GestureReader(callback, camera_index=0)
        self.assertFalse(reader.start())
        ensure.assert_not_called()
        callback.assert_called_with("none", None)

    def test_loop_releases_camera_when_landmarker_creation_fails(self):
        class FakeCapture:
            def __init__(self):
                self.released = False

            def release(self):
                self.released = True

        class FakeOptions:
            def __init__(self, **kwargs):
                pass

        class FakeLandmarker:
            @staticmethod
            def create_from_options(options):
                raise RuntimeError("model failed")

        class FakeVision:
            HandLandmarker = FakeLandmarker
            HandLandmarkerOptions = FakeOptions
            RunningMode = type("RunningMode", (), {"VIDEO": 1})

        class FakeTasks:
            class BaseOptions:
                def __init__(self, **kwargs):
                    pass

            vision = FakeVision()

        class FakeMP:
            tasks = FakeTasks()

        capture = FakeCapture()
        reader = GestureReader(Mock(), camera_index=0)
        reader._capture = capture
        with self.assertRaises(RuntimeError):
            reader._loop(None, FakeMP(), Path("hand_landmarker.task"))
        self.assertTrue(capture.released)


if __name__ == "__main__":
    unittest.main()
