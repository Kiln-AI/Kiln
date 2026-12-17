"""Build step: make litellm's bundled tiktoken files match the hashes tiktoken expects.

litellm points TIKTOKEN_CACHE_DIR at its own `litellm_core_utils/tokenizers` folder.
Its Windows wheels ship those files with CRLF line endings, so tiktoken rejects them,
downloads a fresh copy and tries to write it into the install folder. Under
`C:\\Program Files` that write fails, and every LiteLLM request fails with it.
Upstream: https://github.com/BerriAI/litellm/issues/41855 and
https://github.com/BerriAI/litellm/pull/50779. Remove this step once a fixed
Windows wheel ships.

Run with the build's Python before PyInstaller collects litellm:
    python desktop/fix_bundled_tokenizers.py
"""

import hashlib
import importlib.util
import re
import sys
from collections.abc import Mapping
from pathlib import Path

# File name (sha1 of the source URL) -> sha256, as in tiktoken_ext/openai_public.py.
TIKTOKEN_CACHE_HASHES: Mapping[str, str] = {
    # p50k_base
    "ec7223a39ce59f226a68acc30dc1af2788490e15": "94b5ca7dff4d00767bc256fdd1b27e5b17361d7b8a5f968547f9f23eb70d2069",
    # cl100k_base
    "9b5ad71b2ce5302211f9c61530b329a4922fc6a4": "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7",
    # o200k_base
    "fb374d419588a4632f3f557e76b4b70aebbca790": "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d",
}

_CACHE_FILE_NAME = re.compile(r"[0-9a-f]{40}")


class TokenizerCacheError(Exception):
    pass


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fix_tiktoken_cache_dir(
    cache_dir: Path, expected_hashes: Mapping[str, str]
) -> list[str]:
    """Rewrite CRLF tiktoken cache files in `cache_dir` with LF endings.

    Returns the names of the files rewritten. Raises TokenizerCacheError if a cache
    file has no entry in `expected_hashes`, or still fails its hash after the fix.
    """
    fixed: list[str] = []
    for path in sorted(cache_dir.iterdir()):
        if not _CACHE_FILE_NAME.fullmatch(path.name):
            continue
        expected = expected_hashes.get(path.name)
        if expected is None:
            raise TokenizerCacheError(
                f"Unknown tiktoken cache file {path}. Add its sha256 from tiktoken_ext/openai_public.py to TIKTOKEN_CACHE_HASHES."
            )
        data = path.read_bytes()
        if _sha256(data) == expected:
            continue
        # .tiktoken files are base64 tokens and ranks, so a CR is never part of the data.
        normalized = data.replace(b"\r\n", b"\n")
        if _sha256(normalized) != expected:
            raise TokenizerCacheError(
                f"tiktoken cache file {path} does not match its expected sha256 {expected}"
            )
        path.write_bytes(normalized)
        fixed.append(path.name)
    return fixed


def litellm_tokenizers_dir() -> Path:
    # find_spec doesn't import litellm, which is slow and has side effects.
    spec = importlib.util.find_spec("litellm")
    if spec is None or not spec.submodule_search_locations:
        raise TokenizerCacheError("litellm is not installed")
    return (
        Path(spec.submodule_search_locations[0]) / "litellm_core_utils" / "tokenizers"
    )


def main() -> int:
    cache_dir = litellm_tokenizers_dir()
    try:
        fixed = fix_tiktoken_cache_dir(cache_dir, TIKTOKEN_CACHE_HASHES)
    except TokenizerCacheError as e:
        sys.stderr.write(f"Error: {e}\n")
        return 1
    if fixed:
        sys.stdout.write(
            f"Fixed line endings in {len(fixed)} tiktoken files in {cache_dir}\n"
        )
    else:
        sys.stdout.write(f"tiktoken files in {cache_dir} are valid\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
