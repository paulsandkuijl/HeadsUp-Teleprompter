"""Fuzzy-match recognised speech to the expected teleprompter token stream."""

from bisect import bisect_left
from dataclasses import dataclass
from difflib import SequenceMatcher

from script_source import normalise

MAX_PHRASE_WORDS = 8
WINDOW_BACK = 40
WINDOW_FORWARD = 80


@dataclass(frozen=True)
class MatchResult:
    matched: bool
    index: int
    words: list[str]


class Matcher:
    def __init__(self, tokens, aliases):
        self.tokens = tokens
        self.aliases = aliases
        self.word_indices = [i for i, t in enumerate(tokens) if t.kind == "word"]
        self.words = [normalise(tokens[i].text) for i in self.word_indices]
        self.current = self.word_indices[0] if self.word_indices else 0
        self.fallback_fraction = 0.0

    def current_index(self) -> int:
        return self.current

    def seek_fraction(self, fraction: float) -> None:
        """Move the expected position to a fraction through the script."""
        if not self.word_indices:
            return
        position = max(0, min(len(self.word_indices) - 1,
                              int(fraction * len(self.word_indices))))
        self.current = self.word_indices[position]
        self.fallback_fraction = 0.0

    def _spoken(self, words: list[str]) -> str:
        text = " ".join(n for w in words if (n := normalise(w)))
        for canonical, forms in self.aliases.items():
            for form in forms:
                text = text.replace(normalise(form), normalise(canonical))
        return text

    def _search(self, phrase: str, threshold: float):
        size = len(phrase.split())
        if not size:
            return None
        start = max(0, bisect_left(self.word_indices, self.current - WINDOW_BACK))
        stop_token = self.current + WINDOW_FORWARD
        best = None
        for position in range(start, len(self.words)):
            if self.word_indices[position] > stop_token:
                break
            if position + size > len(self.words):
                break
            candidate = " ".join(self.words[position:position + size])
            ratio = SequenceMatcher(None, phrase, candidate).ratio()
            end_index = self.word_indices[position + size - 1]
            minimum = max(threshold, 0.85) if end_index < self.current - 2 else threshold
            if ratio >= minimum and (best is None or ratio > best[0]):
                best = (ratio, end_index)
        return best

    def feed(self, words: list[str]) -> MatchResult:
        phrase = self._spoken(words)
        if not phrase:
            return MatchResult(False, self.current, words)
        parts = phrase.split()[-MAX_PHRASE_WORDS:]
        variants = [(" ".join(parts), 0.72)]
        if len(parts) >= 4:
            variants.extend([
                (" ".join(parts[1:-1]), 0.66),
                (" ".join(parts[:-1]), 0.66),
                (" ".join(parts[1:]), 0.66),
            ])
        best = None
        for candidate_text, threshold in variants:
            found = self._search(candidate_text, threshold)
            if found and (best is None or found[0] > best[0]):
                best = found
        if best:
            self.current = best[1]
            return MatchResult(True, self.current, words)
        return MatchResult(False, self.current, words)

    def advance_fallback(self, words: float) -> None:
        """Advance by a fractional word count, carrying the remainder forward.

        Called every UI tick (~0.04 words at 2.5 words/s), so rounding each call
        would never advance at all.
        """
        if not self.word_indices:
            return
        self.fallback_fraction += max(0.0, words)
        step = int(self.fallback_fraction)
        self.fallback_fraction -= step
        position = bisect_left(self.word_indices, self.current)
        position = min(position + step, len(self.word_indices) - 1)
        self.current = self.word_indices[position]
