"""Plain text output for the tuner commands."""

from typing import TextIO


def write_line(
    text: str = "", *, file: TextIO | None = None, flush: bool = False
) -> None:
    print(text, file=file, flush=flush)
