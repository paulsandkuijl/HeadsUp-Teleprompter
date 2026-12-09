import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from download_models import (
    MODELS,
    ModelSpec,
    download_model,
    is_installed,
    write_install_marker,
)

REQUIRED_MODEL_FILES = (
    "am/final.mdl",
    "conf/model.conf",
    "graph/Gr.fst",
    "graph/HCLr.fst",
)


def write_model_files(root, target):
    for relative in REQUIRED_MODEL_FILES:
        path = root / target / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"model data")


def write_model_zip(destination, target, extra=None):
    with ZipFile(destination, "w") as archive:
        for relative in REQUIRED_MODEL_FILES:
            archive.writestr(f"{target}/{relative}", b"model data")
        for name, payload in (extra or {}).items():
            archive.writestr(name, payload)


class TestDownloadModels(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.spec = ModelSpec(
            "test",
            "https://example.invalid/test.zip",
            "test.zip",
            "vosk-model-test",
        )

    def tearDown(self):
        self.temporary.cleanup()

    def test_download_model_extracts_and_is_idempotent(self):
        calls = []

        def retrieve(url, destination):
            calls.append(url)
            write_model_zip(destination, self.spec.target)

        self.assertFalse(is_installed(self.root, self.spec))
        target = download_model(self.spec, self.root, retrieve)
        self.assertTrue((target / "am" / "final.mdl").is_file())
        self.assertFalse((self.root / "test.zip.download").exists())
        self.assertTrue(is_installed(self.root, self.spec))
        self.assertEqual(download_model(self.spec, self.root, retrieve), target)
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

    def test_partial_model_without_marker_is_not_installed(self):
        target = self.root / self.spec.target
        (target / "am").mkdir(parents=True)
        (target / "am" / "final.mdl").write_bytes(b"")
        self.assertFalse(is_installed(self.root, self.spec))
        (target / "am" / "final.mdl").write_bytes(b"partial")
        self.assertFalse(is_installed(self.root, self.spec))

    def test_stale_download_is_removed_when_already_installed(self):
        write_model_files(self.root, self.spec.target)
        write_install_marker(self.root, self.spec)
        stale = self.root / "test.zip.download"
        stale.write_bytes(b"stale")

        def retrieve(url, destination):
            raise AssertionError("retrieve should not be called")

        target = download_model(self.spec, self.root, retrieve)
        self.assertEqual(target, self.root / self.spec.target)
        self.assertFalse(stale.exists())

    def test_bad_sha256_is_rejected_and_temporary_removed(self):
        spec = ModelSpec(
            "bad",
            "https://example.invalid/bad.zip",
            "bad.zip",
            "vosk-model-test",
            sha256="00" * 32,
        )

        def retrieve(url, destination):
            write_model_zip(destination, spec.target)

        with self.assertRaises(ValueError):
            download_model(spec, self.root, retrieve)
        self.assertFalse((self.root / spec.target).exists())
        self.assertFalse((self.root / "bad.zip.download").exists())

    def test_archive_cannot_overwrite_application_files(self):
        app_file = self.root / "teleprompter.py"
        app_file.write_text("original", encoding="utf-8")

        def retrieve(url, destination):
            write_model_zip(destination, self.spec.target, {"teleprompter.py": "evil"})

        target = download_model(self.spec, self.root, retrieve)
        self.assertTrue((target / "am" / "final.mdl").is_file())
        self.assertEqual(app_file.read_text(encoding="utf-8"), "original")

    def test_archive_path_traversal_is_rejected(self):
        def retrieve(url, destination):
            write_model_zip(destination, self.spec.target, {"../evil.txt": "evil"})

        with self.assertRaises(ValueError):
            download_model(self.spec, self.root, retrieve)
        self.assertFalse((self.root.parent / "evil.txt").exists())

    def test_model_specs_are_https_and_named(self):
        self.assertEqual(len(MODELS), 3)
        self.assertTrue(all(spec.url.startswith("https://") for spec in MODELS))
        self.assertTrue(all(spec.sha256 for spec in MODELS))
        self.assertTrue(any(spec.target == "hand_landmarker.task" for spec in MODELS))
        self.assertTrue(any("vosk-model-small" in spec.target for spec in MODELS))
        self.assertTrue(any("vosk-model-en-us" in spec.target for spec in MODELS))


if __name__ == "__main__":
    unittest.main()
