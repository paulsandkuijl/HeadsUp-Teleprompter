import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from script_loader import choose_script_file, resolve_startup_script, script_title


class TestScriptLoader(unittest.TestCase):
    def test_script_title_uses_filename_stem(self):
        self.assertEqual(
            script_title(Path("My_Script.md")),
            "My_Script — Teleprompter",
        )

    def test_explicit_startup_path_skips_picker(self):
        picker = Mock(return_value=None)
        self.assertEqual(
            resolve_startup_script([r"C:\script.md"], picker),
            Path(r"C:\script.md"),
        )
        picker.assert_not_called()

    def test_no_argument_uses_picker(self):
        picker = Mock(return_value=r"C:\chosen.md")
        self.assertEqual(resolve_startup_script([], picker), Path(r"C:\chosen.md"))

    def test_cancel_picker_returns_none(self):
        self.assertIsNone(resolve_startup_script([], lambda: None))

    @patch("tkinter.filedialog.askopenfilename", return_value="")
    def test_file_picker_defaults_to_home_or_videos(self, dialog):
        self.assertIsNone(choose_script_file())
        initial = Path(dialog.call_args.kwargs["initialdir"])
        self.assertIn(initial, {Path.home(), Path.home() / "Videos"})


if __name__ == "__main__":
    unittest.main()
