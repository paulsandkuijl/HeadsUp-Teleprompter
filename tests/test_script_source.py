import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from script_source import parse_script, normalise, alias_map

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "sample_master.md"


class TestScriptSource(unittest.TestCase):
    def test_parse_script_has_two_sections_and_expected_words(self):
        tokens = parse_script(FIXTURE)
        sections = [t for t in tokens if t.kind == "section"]
        words = [t for t in tokens if t.kind == "word"]
        self.assertEqual([t.text for t in sections], ["alpha", "omega"])
        self.assertEqual(len(words), 240)
        self.assertEqual(words[0].text, "Alpha")
        self.assertEqual(words[-1].text, "zeta.")

    def test_parse_script_excludes_footage_notes_and_headings(self):
        tokens = parse_script(FIXTURE)
        for token in tokens:
            self.assertNotIn("Footage", token.text)
            self.assertNotIn("##", token.text)

    def test_no_narration_words_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "empty.md"
            path.write_text(
                "## Script\n\n### empty\n\n*Footage: nothing.*\n\n## Graphics notes\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "no narration words"):
                parse_script(path)

    def test_normalise_strips_punctuation(self):
        self.assertEqual(normalise("Bing 54, EGT!"), "bing 54 egt")

    def test_alias_map_accepts_spoken_ekranoplan(self):
        self.assertIn("ecrano plan", alias_map["ekranoplan"])


if __name__ == "__main__":
    unittest.main()
