"""Write the launcher's README, the PyPI page of `harness-tuner`, from the
tuner's README.

The text is the same. Each relative link becomes a link into the repository on
GitHub, because PyPI cannot resolve a link to a file of this repository. Run
this script after you change `app/harness-tuner/README.md`:

    uv run python app/harness-tuner/launcher/sync_readme.py
"""

import re
import sys
from pathlib import Path
from urllib.parse import urljoin

LAUNCHER = Path(__file__).resolve().parent
SOURCE = LAUNCHER.parent / "README.md"
TARGET = LAUNCHER / "README.md"
BASE = "https://github.com/Kiln-AI/Kiln/blob/main/app/harness-tuner/"

_LINK = re.compile(r'(\]\(|(?:src|srcset|href)=")([^)"\s]+)')
_NOT_RELATIVE = re.compile(r"^(?:[a-z][a-z0-9+.-]*:|#)", re.IGNORECASE)


def render(text: str) -> str:
    """`text` with each relative Markdown or HTML link made absolute."""

    def absolute(match: re.Match[str]) -> str:
        prefix, target = match.groups()
        if _NOT_RELATIVE.match(target):
            return match.group(0)
        return prefix + urljoin(BASE, target)

    return _LINK.sub(absolute, text)


def main() -> int:
    text = render(SOURCE.read_text(encoding="utf-8"))
    TARGET.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
