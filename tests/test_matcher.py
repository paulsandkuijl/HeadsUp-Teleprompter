import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from script_source import parse_script, normalise, alias_map
from matcher import Matcher

MASTER = Path(__file__).resolve().parent / "fixtures" / "matcher_master.md"
TOKENS = parse_script(MASTER)


class TestMatcher(unittest.TestCase):
    def setUp(self):
        self.matcher = Matcher(TOKENS, alias_map)

    def index_of(self, word):
        return next(i for i, t in enumerate(TOKENS)
                    if t.kind == "word" and normalise(t.text) == normalise(word))

    def test_alias_matches_spoken_ekranoplan(self):
        result = self.matcher.feed(["ecrano", "plan"])
        self.assertTrue(result.matched)
        self.assertEqual(result.index, self.index_of("ekranoplan"))

    def test_phrase_returns_index_of_last_word(self):
        result = self.matcher.feed(["Welcome", "to", "One", "Wingspan", "Above"])
        self.assertTrue(result.matched)
        self.assertEqual(result.index, self.index_of("Above"))

    def test_backwards_match_beyond_two_tokens_is_rejected(self):
        self.matcher.feed(["Welcome", "to", "One", "Wingspan", "Above"])
        before = self.matcher.current_index()
        result = self.matcher.feed(["Ben", "flew", "a", "homemade"])
        self.assertFalse(result.matched)
        self.assertEqual(self.matcher.current_index(), before)

    def test_fallback_advances_expected_index(self):
        before = self.matcher.current_index()
        self.matcher.advance_fallback(5.0)
        self.assertEqual(self.matcher.current_index(), before + 5)

    def test_recovers_phrase_behind_fallback_position(self):
        self.matcher.feed(["Ben", "flew", "a", "homemade", "ekranoplan"])
        self.matcher.advance_fallback(20)
        result = self.matcher.feed(
            ["It", "worked", "but", "came", "back", "with", "problems"])
        self.assertTrue(result.matched)
        self.assertEqual(result.index, self.index_of("problems"))

    def test_seek_fraction_moves_expected_position(self):
        first = self.matcher.current_index()
        self.matcher.seek_fraction(0.5)
        self.assertGreater(self.matcher.current_index(), first)

    def test_long_transcript_matching_stays_fast(self):
        words = ["the"] * 80 + ["Ben", "flew", "a", "homemade", "ekranoplan"]
        started = time.monotonic()
        self.matcher.feed(words)
        self.assertLess((time.monotonic() - started) * 1000, 50)

    def test_extra_words_around_phrase_are_tolerated(self):
        result = self.matcher.feed(
            ["um", "Ben", "flew", "a", "homemade", "ekranoplan", "yeah"])
        self.assertTrue(result.matched)
        self.assertEqual(result.index, self.index_of("ekranoplan"))

    def test_unrelated_words_are_not_a_match(self):
        self.assertFalse(self.matcher.feed(
            ["thank", "you", "for", "watching", "today"]).matched)

    def test_empty_transcript_is_not_a_match(self):
        self.assertFalse(self.matcher.feed([]).matched)


if __name__ == "__main__":
    unittest.main()
