import unittest
from pathlib import Path

LAUNCHER = Path(__file__).resolve().parents[1] / "Start HeadsUp.cmd"


class TestLauncher(unittest.TestCase):
    def test_launcher_checks_python_version_before_starting(self):
        text = LAUNCHER.read_text(encoding="utf-8")
        self.assertIn("sys.version_info >= (3, 11)", text)
        self.assertIn("py -3 -c", text)
        self.assertNotIn('start "" pyw -3.11', text)

    def test_launcher_has_no_personal_paths(self):
        text = LAUNCHER.read_text(encoding="utf-8")
        self.assertNotIn("C:\\YTOWA", text)
        self.assertNotIn("C:\\Users\\psk", text)


if __name__ == "__main__":
    unittest.main()
