import hashlib
import inspect
import re
from pathlib import Path

import pytest
import tiktoken_ext.openai_public

from app.desktop.fix_bundled_tokenizers import (
    TIKTOKEN_CACHE_HASHES,
    TokenizerCacheError,
    fix_tiktoken_cache_dir,
    litellm_tokenizers_dir,
    main,
)

LF_CONTENT = b"IQ== 0\nIg== 1\n"
CACHE_NAME = "a" * 40


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def cache_dir(tmp_path: Path) -> Path:
    (tmp_path / "__init__.py").write_bytes(b"")
    (tmp_path / "anthropic_tokenizer.json").write_bytes(b"{}\r\n")
    return tmp_path


def test_rewrites_crlf_file_to_lf(cache_dir: Path):
    path = cache_dir / CACHE_NAME
    path.write_bytes(LF_CONTENT.replace(b"\n", b"\r\n"))

    fixed = fix_tiktoken_cache_dir(cache_dir, {CACHE_NAME: _sha256(LF_CONTENT)})

    assert fixed == [CACHE_NAME]
    assert path.read_bytes() == LF_CONTENT


def test_leaves_valid_file_and_non_cache_files_alone(cache_dir: Path):
    path = cache_dir / CACHE_NAME
    path.write_bytes(LF_CONTENT)

    fixed = fix_tiktoken_cache_dir(cache_dir, {CACHE_NAME: _sha256(LF_CONTENT)})

    assert fixed == []
    assert path.read_bytes() == LF_CONTENT
    assert (cache_dir / "anthropic_tokenizer.json").read_bytes() == b"{}\r\n"


def test_raises_on_unknown_cache_file(cache_dir: Path):
    (cache_dir / CACHE_NAME).write_bytes(LF_CONTENT)

    with pytest.raises(TokenizerCacheError, match="Unknown tiktoken cache file"):
        fix_tiktoken_cache_dir(cache_dir, {})


def test_raises_and_keeps_file_when_fix_does_not_match(cache_dir: Path):
    path = cache_dir / CACHE_NAME
    corrupt = b"IQ== 0\r\nIg== 2\r\n"
    path.write_bytes(corrupt)

    with pytest.raises(TokenizerCacheError, match="does not match"):
        fix_tiktoken_cache_dir(cache_dir, {CACHE_NAME: _sha256(LF_CONTENT)})

    assert path.read_bytes() == corrupt


def test_known_hashes_match_tiktoken():
    source = inspect.getsource(tiktoken_ext.openai_public)
    pairs = re.findall(
        r'"(https://[^"]+\.tiktoken)",\s*expected_hash="([0-9a-f]{64})"', source
    )
    tiktoken_hashes = {
        hashlib.sha1(url.encode()).hexdigest(): sha256 for url, sha256 in pairs
    }
    for name, sha256 in TIKTOKEN_CACHE_HASHES.items():
        assert tiktoken_hashes[name] == sha256


def test_installed_litellm_cache_files_are_all_known():
    names = {
        path.name
        for path in litellm_tokenizers_dir().iterdir()
        if re.fullmatch(r"[0-9a-f]{40}", path.name)
    }
    assert names
    assert names <= set(TIKTOKEN_CACHE_HASHES)


def test_main_reports_error(monkeypatch, cache_dir: Path, capsys):
    (cache_dir / CACHE_NAME).write_bytes(LF_CONTENT)
    monkeypatch.setattr(
        "app.desktop.fix_bundled_tokenizers.litellm_tokenizers_dir", lambda: cache_dir
    )

    assert main() == 1
    assert "Unknown tiktoken cache file" in capsys.readouterr().err


def test_main_fixes_files_and_reports(monkeypatch, cache_dir: Path, capsys):
    path = cache_dir / CACHE_NAME
    path.write_bytes(LF_CONTENT.replace(b"\n", b"\r\n"))
    monkeypatch.setattr(
        "app.desktop.fix_bundled_tokenizers.litellm_tokenizers_dir", lambda: cache_dir
    )
    monkeypatch.setattr(
        "app.desktop.fix_bundled_tokenizers.TIKTOKEN_CACHE_HASHES",
        {CACHE_NAME: _sha256(LF_CONTENT)},
    )

    assert main() == 0
    assert "Fixed line endings in 1 tiktoken files" in capsys.readouterr().out
    assert path.read_bytes() == LF_CONTENT

    assert main() == 0
    assert "are valid" in capsys.readouterr().out
