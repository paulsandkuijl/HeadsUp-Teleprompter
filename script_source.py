"""Read an OWA master script into a flat token stream for the teleprompter."""

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Token:
    text: str
    kind: str
    section: str


alias_map = {
    "ekranoplan": (
        "ecrano plan", "echo plan", "at no plan", "aggro no plan",
        "akron oh plan", "a crano plan",
    ),
    "jlcmc": ("jay el see em see", "jay el c m c", "j l c m c"),
    "bing 54": ("bing fifty four", "bing fifty for"),
    "hydroforming": ("hydro forming",),
}


def normalise(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def parse_script(path: Path) -> list[Token]:
    lines = [line.strip() for line in Path(path).read_text(encoding="utf-8").splitlines()]
    try:
        start = lines.index("## Script")
        stop = lines.index("## Graphics notes")
    except ValueError as exc:
        raise ValueError(
            f"script must contain '## Script' and '## Graphics notes': {path}"
        ) from exc
    tokens = []
    section = ""
    for raw in lines[start + 1:stop]:
        line = raw.strip()
        if not line or line == "---" or line.startswith("*Footage:"):
            continue
        if line.startswith("### "):
            section = line[4:].strip()
            tokens.append(Token(section, "section", section))
            continue
        for word in line.split():
            tokens.append(Token(word, "word", section))
    if not any(token.kind == "word" for token in tokens):
        raise ValueError(f"script contains no narration words: {path}")
    return tokens
