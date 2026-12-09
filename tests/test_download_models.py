import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from download_models import MODELS, ModelSpec, download_model, is_installed


class TestDownloadModels(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def test_download_model_extracts_and_is_idempotent(self):
        spec = ModelSpec(
            "test",
            "https://example.invalid/test.zip",
            "test.zip",
            "vosk-model-test",
        )
        calls = []

        def retrieve(url, destination):
            calls.append(url)
            with ZipFile(destination, "w") as archive:
                archive.writestr("vosk-model-test/am/final.mdl", b"model")

        self.assertFalse(is_installed(self.root, spec))
        target = download_model(spec, self.root, retrieve)
        self.assertTrue((target / "am" / "final.mdl").is_file())
        self.assertFalse((self.root / "test.zip.download").exists())
        self.assertTrue(is_installed(self.root, spec))
        self.assertEqual(download_model(spec, self.root, retrieve), target)
        self.assertEqual(len(calls), 1)

    def test_file_model_is_installed_without_extraction(self):
        spec = ModelSpec(
            "hand",
            "https://example.invalid/hand.task",
            "hand.task",
            "hand.task",
            archive=False,
        )

        def retrieve(url, destination):
            Path(destination).write_bytes(b"hand model")

        target = download_model(spec, self.root, retrieve)
        self.assertEqual(target.read_bytes(), b"hand model")
        self.assertTrue(is_installed(self.root, spec))

    def test_model_specs_are_https_and_named(self):
        self.assertEqual(len(MODELS), 3)
        self.assertTrue(all(spec.url.startswith("https://") for spec in MODELS))
        self.assertTrue(any(spec.target == "hand_landmarker.task" for spec in MODELS))
        self.assertTrue(any("vosk-model-small" in spec.target for spec in MODELS))
        self.assertTrue(any("vosk-model-en-us" in spec.target for spec in MODELS))


if __name__ == "__main__":
    unittest.main()
