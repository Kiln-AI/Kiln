import json
import uuid

import pytest

from kiln_harness_tuner.comparison_evidence import (
    record_session,
    summarize,
)
from kiln_harness_tuner.dispatch.claude_cli import (
    _add_usage,
    _usage_from_payload,
    transcript_usage,
)
from kiln_harness_tuner.dispatch.codex_cli import read_codex_output
from kiln_harness_tuner.dispatch.opencode_cli import read_opencode_output
from kiln_harness_tuner.schemas import Usage


@pytest.mark.parametrize("connection", ["gateway", "kiln-mcp"])
def test_both_connections_preserve_zero_and_incomplete_usage(tmp_path, connection):
    job = "integrity_review"
    extra = {"failed_calls": 0} if connection == "kiln-mcp" else {}
    record_session(
        tmp_path,
        job,
        "first",
        "ok",
        Usage(tokens=0),
        trial_id=uuid.uuid4().hex,
        connection=connection,
        **extra,
    )
    assert summarize(tmp_path)[job] == {"sessions": 1, "failed_calls": 0, "tokens": 0}
    record_session(
        tmp_path,
        job,
        "second",
        "failed_infra",
        Usage(),
        trial_id=uuid.uuid4().hex,
        connection=connection,
        **extra,
    )
    assert summarize(tmp_path)[job] == {
        "sessions": 2,
        "failed_calls": 0,
        "tokens": None,
    }
    assert "report_writer" not in summarize(tmp_path)


def test_cli_token_observations_survive_missing_and_genuine_zero_rounds():
    for known, missing in [
        (_usage_from_payload({"usage": {"input_tokens": 0}}), _usage_from_payload({})),
        (
            read_codex_output(
                '{"type":"turn.completed","usage":{"input_tokens":0}}'
            ).usage,
            read_codex_output('{"type":"turn.completed"}').usage,
        ),
        (
            read_opencode_output(
                '{"type":"step_finish","part":{"tokens":{"total":0}}}'
            ).usage,
            read_opencode_output('{"type":"step_finish","part":{}}').usage,
        ),
    ]:
        assert _add_usage(Usage(), known).reported_tokens == 0
        assert _add_usage(Usage(), missing).reported_tokens is None
        total = _add_usage(_add_usage(Usage(), missing), Usage(tokens=20))
        assert total.tokens == 20
        assert total.reported_tokens is None


def test_older_gateway_run_does_not_invent_zero_counts(tmp_path):
    with pytest.raises(ValueError, match="No dispatch evidence"):
        summarize(tmp_path)


def test_earlier_candidate_evidence_is_not_compared_as_complete(tmp_path):
    folder = tmp_path / "job_evidence"
    folder.mkdir()
    (folder / "earlier.json").write_text(
        json.dumps(
            {
                "job": "preflight",
                "label": "preflight-loop",
                "status": "ok",
                "failed_calls": 0,
                "tokens": 3,
            }
        )
    )
    assert summarize(tmp_path)["preflight"] == {
        "sessions": 1,
        "failed_calls": None,
        "tokens": None,
    }


@pytest.mark.parametrize(
    ("parse", "known", "missing"),
    [
        (
            read_codex_output,
            {"type": "turn.completed", "usage": {"input_tokens": 3}},
            {"type": "turn.completed"},
        ),
        (
            read_opencode_output,
            {"type": "step_finish", "part": {"tokens": {"total": 3}}},
            {"type": "step_finish"},
        ),
    ],
)
def test_missing_usage_inside_one_cli_process_remains_unknown(parse, known, missing):
    for events in ((known, missing), (missing, known)):
        parsed = parse("\n".join(map(json.dumps, events)))
        assert parsed.usage.tokens == 3
        assert parsed.usage.reported_tokens is None


@pytest.mark.parametrize("connection", ["gateway", "kiln-mcp"])
def test_interruption_is_an_incomplete_session_and_resolved_once(tmp_path, connection):
    trial_id = uuid.uuid4().hex
    kwargs = {"trial_id": trial_id, "connection": connection}
    if connection == "kiln-mcp":
        kwargs.update(failed_calls=0, call_observer_version=1)
    record_session(tmp_path, "preflight", "attempt", "started", None, **kwargs)
    if connection == "gateway":
        archived = tmp_path / "job_evidence" / "gateway_calls" / trial_id
        archived.mkdir(parents=True)
        (archived / "gateway-1.jsonl").write_text("")
    assert summarize(tmp_path)["preflight"] == {
        "sessions": 1,
        "failed_calls": None,
        "tokens": None,
    }
    record_session(tmp_path, "preflight", "attempt", "ok", Usage(tokens=4), **kwargs)
    assert summarize(tmp_path)["preflight"] == {
        "sessions": 1,
        "failed_calls": 0,
        "tokens": 4,
    }


def test_claude_timeout_incomplete_assistant_usage(tmp_path):
    path = tmp_path / "partial.jsonl"
    measured = {"type": "assistant", "message": {"usage": {"output_tokens": 5}}}
    metadata = {"type": "user", "message": {"content": "tool result"}}
    path.write_text("\n".join(map(json.dumps, (measured, metadata))))
    assert transcript_usage(path).reported_tokens == 5
    with path.open("a") as f:
        f.write('\n{"type":"assistant","message":{}}\n')
    partial = transcript_usage(path)
    assert partial.tokens == 5
    assert partial.reported_tokens is None
