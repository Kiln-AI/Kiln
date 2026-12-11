import io
import sys
from unittest.mock import Mock

import pytest

from kiln_harness_tuner.cli_output import write_line


def test_default_stream_is_selected_at_call_time(monkeypatch: pytest.MonkeyPatch):
    output = io.StringIO()
    monkeypatch.setattr(sys, "stdout", output)
    write_line("ready")
    write_line()
    assert output.getvalue() == "ready\n\n"


def test_explicit_stream_flushes_only_when_requested():
    stream = io.StringIO()
    output = Mock(wraps=stream)
    write_line("one", file=output)
    output.flush.assert_not_called()
    write_line("two", file=output, flush=True)
    output.flush.assert_called_once_with()
    assert stream.getvalue() == "one\ntwo\n"
