"""Standalone script-file selection helpers for the teleprompter."""

from pathlib import Path
from typing import Callable


def script_title(path: Path) -> str:
    """Return the window title for a selected script file."""
    return f"{Path(path).stem} — Teleprompter"


def resolve_startup_script(
    argv: list[str],
    picker: Callable[[], str | Path | None],
) -> Path | None:
    """Use the first CLI argument, or ask the picker when no argument was given."""
    if argv:
        return Path(argv[0])
    selected = picker()
    return Path(selected) if selected else None


def choose_script_file(initialdir: Path | None = None) -> Path | None:
    """Ask for a script file and return its path, or None when cancelled."""
    from tkinter import filedialog

    if initialdir is None:
        videos = Path.home() / "Videos"
        initialdir = videos if videos.is_dir() else Path.home()
    selected = filedialog.askopenfilename(
        title="Open teleprompter script",
        initialdir=str(initialdir),
        filetypes=[
            ("Script files", "*.md *.markdown *.txt"),
            ("All files", "*.*"),
        ],
    )
    return Path(selected) if selected else None
