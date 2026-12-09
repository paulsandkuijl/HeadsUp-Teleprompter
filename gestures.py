"""Hand-gesture classification and a background webcam reader."""

import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODEL_PATH = HERE / "hand_landmarker.task"
MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/1/hand_landmarker.task"
)

PAIRS = [(4, 3), (8, 6), (12, 10), (16, 14), (20, 18)]
INDEX = 1


def _distance(a, b) -> float:
    return sum((a[i] - b[i]) ** 2 for i in range(3)) ** 0.5


def hand_model_ready():
    """Return True when the verified local hand model is installed."""
    try:
        from download_models import MODELS, is_installed
        spec = next(s for s in MODELS if s.target == "hand_landmarker.task")
        return is_installed(HERE, spec)
    except Exception:
        return False


def ensure_model(path, downloader=None):
    """Return a cached hand-landmarker model, downloading it once if absent."""
    path = Path(path)
    if path.exists() and path.stat().st_size > 0:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".download")
    if downloader is None:
        from urllib.request import urlretrieve

        def downloader(destination):
            urlretrieve(MODEL_URL, str(destination))

    try:
        downloader(temporary)
        if not temporary.is_file() or temporary.stat().st_size == 0:
            raise RuntimeError("hand model download did not produce a file")
        temporary.replace(path)
    finally:
        if temporary.exists():
            temporary.unlink()
    return path


def classify_landmarks(landmarks) -> str:
    """Return 'up', 'palm', 'fist' or 'none' from 21 hand landmarks.

    Landmarks are (x, y, z) triples with y increasing downward.
    """
    if len(landmarks) < 21:
        return "none"
    wrist = landmarks[0]
    extended = [_distance(landmarks[tip], wrist) > _distance(landmarks[pip], wrist) * 1.08
                for tip, pip in PAIRS]
    if extended[INDEX] and not any(extended[i] for i in (2, 3, 4)):
        return "up"
    if all(extended):
        return "palm"
    if not any(extended):
        return "fist"
    return "none"


class GestureReader:
    """Reads a separate webcam on a background thread and emits gestures."""

    def __init__(self, callback, camera_index: int = 1, fps: int = 12):
        self.callback = callback
        self.camera_index = camera_index
        self.fps = fps
        self.running = False
        self.thread = None
        self.last_frame = None
        self.error = ""

    def start(self) -> bool:
        if not hand_model_ready():
            self.error = "hand model missing - run download_models.py"
            self.callback("none", None)
            return False
        try:
            import cv2
            import mediapipe as mp
        except Exception:
            self.error = "camera dependencies unavailable"
            self.callback("none", None)
            return False
        capture = cv2.VideoCapture(self.camera_index)
        if not capture.isOpened():
            self.error = f"no camera at index {self.camera_index}"
            self.callback("none", None)
            return False
        self._capture = capture
        self.running = True
        self.thread = threading.Thread(target=self._loop,
                                       args=(cv2, mp, MODEL_PATH), daemon=True)
        self.thread.start()
        return True

    def _loop(self, cv2, mp, model_path) -> None:
        capture = self._capture
        landmarker = None
        try:
            options = mp.tasks.vision.HandLandmarkerOptions(
                base_options=mp.tasks.BaseOptions(model_asset_path=str(model_path)),
                running_mode=mp.tasks.vision.RunningMode.VIDEO,
                num_hands=1,
                min_hand_detection_confidence=0.6,
                min_hand_presence_confidence=0.6,
            )
            landmarker = mp.tasks.vision.HandLandmarker.create_from_options(options)
            last_timestamp = 0
            next_frame = 0.0
            while self.running:
                ok, frame = capture.read()
                if not ok:
                    continue
                now = time.monotonic()
                if now < next_frame:
                    continue
                next_frame = now + 1.0 / max(1, self.fps)
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                timestamp = int(time.monotonic() * 1000)
                if timestamp <= last_timestamp:
                    timestamp = last_timestamp + 1
                last_timestamp = timestamp
                result = landmarker.detect_for_video(
                    mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), timestamp
                )
                if result.hand_landmarks:
                    points = [(lm.x, lm.y, lm.z) for lm in result.hand_landmarks[0]]
                    self.callback(classify_landmarks(points), frame)
                else:
                    self.callback("none", frame)
        finally:
            if landmarker is not None:
                landmarker.close()
            capture.release()

    def stop(self) -> None:
        self.running = False
        if self.thread:
            self.thread.join(timeout=2)
