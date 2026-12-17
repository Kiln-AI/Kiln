"""ClaudeCliDispatcher plumbing against canned subprocess transcripts —
recorded `claude -p --output-format json` outputs driving prompt render,
fenced-JSON extraction, the repair-retry path, and usage parsing; no live
calls."""

import asyncio
import json
import re
import signal
import sys
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from kiln_harness_tuner.comparison_evidence import JOB_PROFILES
from kiln_harness_tuner.dispatch.base import AgentDispatcher
from kiln_harness_tuner.dispatch.candidate_run import (
    OFFLINE_JOBS,
    CandidateSession,
    RoleConnection,
    procedure,
)
from kiln_harness_tuner.dispatch.claude_cli import (
    AGENT_MODEL_DEFAULTS,
    AGENT_TIMEOUTS_SECS,
    AsyncioSubprocessRunner,
    ClaudeCliDispatcher,
    DispatchTimeoutError,
    SubprocessResult,
    claude_md_excludes,
)
from kiln_harness_tuner.schemas import (
    AnalysisBundle,
    AnalysisInput,
    BaselineRef,
    BatchPlan,
    BatchPlanInput,
    DescribeEvalInput,
    EvalDescription,
    EvalTarget,
    ExperimentItem,
    ExperimentResult,
    FixWork,
    RcBuildInput,
    ReportInput,
    ReportMarkdown,
    RunStatus,
    TargetBlock,
    Usage,
)

# The agents folder a run installs into the state folder, and every Claude
# session's working folder. Its Claude projects slug maps `/` and `.` alike.
AGENTS_DIR = Path("/state/agents/claude/0.1.0")
AGENTS_SLUG = "-state-agents-claude-0-1-0"
PROJECT_PATH = "../../Kestrel Depot"

TARGET = TargetBlock(
    project_path=PROJECT_PATH,
    project_id="424242748186",
    task_id="424242613304",
    kiln_host="http://localhost:8757",
)

BASELINE = BaselineRef(rc_id="rc_207")

BATCH_PLAN_INPUT = BatchPlanInput(
    guidance="focus evals X, Y",
    baseline=BASELINE,
    should_wrap_up=False,
    eval_sizes={"eval_1": 17},
)

PLAN_DATA = {
    "items": [
        {
            "id": "w1-1",
            "type": "experiment",
            "evaluation_target": [{"eval_id": "eval_1"}],
            "promotion_candidate": True,
            "work": {
                "issue_memory_id": "mem_61",
                "hypothesis": "tone fix helps",
                "technique": "prompt",
                "predicted_effect": "+5%",
                "needs_eval": False,
                "eval_id": "eval_1",
            },
        }
    ],
    "rejected_summary": "passed on mem_84 again — 3rd time, eval-build cost",
    "open_questions": [],
}


def cli_payload(
    result_text: str,
    *,
    session_id: str = "sess-1",
    cost_usd: float = 0.10,
    input_tokens: int = 1000,
    output_tokens: int = 200,
    cache_read_input_tokens: int = 0,
    cache_creation_input_tokens: int = 0,
    duration_ms: int = 45_000,
    is_error: bool = False,
) -> str:
    """A canned `claude -p --output-format json` stdout payload."""
    return json.dumps(
        {
            "type": "result",
            "subtype": "success" if not is_error else "error_during_execution",
            "is_error": is_error,
            "duration_ms": duration_ms,
            "duration_api_ms": duration_ms - 5_000,
            "num_turns": 3,
            "result": result_text,
            "session_id": session_id,
            "total_cost_usd": cost_usd,
            "usage": {
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "cache_read_input_tokens": cache_read_input_tokens,
                "cache_creation_input_tokens": cache_creation_input_tokens,
            },
        },
        ensure_ascii=False,
    )


def envelope_text(data, status="ok", prose="Here is my plan:", detail=None) -> str:
    block = json.dumps(
        {"status": status, "data": data, "detail": detail},
        indent=2,
        ensure_ascii=False,
    )
    return f"{prose}\n```json\n{block}\n```"


@dataclass
class FakeCall:
    argv: list[str]
    stdin_text: str
    timeout_secs: float
    cwd: str


@dataclass
class FakeRunner:
    """Scripted SubprocessRunner: pops one canned result per invocation."""

    script: list[SubprocessResult | Exception]
    calls: list[FakeCall] = field(default_factory=list)

    async def run(self, argv, *, stdin_text, timeout_secs, cwd, session_env=None):
        self.calls.append(FakeCall(argv, stdin_text, timeout_secs, cwd))
        outcome = self.script.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def ok_proc(stdout: str) -> SubprocessResult:
    return SubprocessResult(returncode=0, stdout=stdout, stderr="")


class ScriptedSessions:
    def __init__(self, root):
        self.root = root
        self.assume_reads = True

    @asynccontextmanager
    async def session(self, run_dir, job):
        directory = self.root / job
        directory.mkdir(exist_ok=True, parents=True)
        profile = JOB_PROFILES.get(job)
        connection = RoleConnection(profile, directory) if profile else None
        session = CandidateSession(
            job, directory, AGENTS_DIR, directory, TARGET.kiln_host, connection
        )
        if self.assume_reads:
            session.evidence.skill_reads.append(procedure(job))
        yield session


def make_dispatcher(script, **kwargs):
    runner = FakeRunner(script=list(script))
    runner.resources = TemporaryDirectory()
    root = Path(runner.resources.name)
    kwargs.setdefault("run_dir", root / "run")
    dispatcher = ClaudeCliDispatcher(
        TARGET,
        AGENTS_DIR,
        runner=runner,
        candidate_run=ScriptedSessions(root),
        **kwargs,
    )
    dispatcher._offline_procedures = dict.fromkeys(
        OFFLINE_JOBS, "Review the supplied input."
    )
    return dispatcher, runner


def make_wired_dispatcher(tmp_path, script, run_id="260731-0900"):
    return make_dispatcher(
        script,
        run_id=run_id,
        run_dir=tmp_path / "run",
        traces_root=tmp_path / "traces",
        claude_projects_dir=tmp_path / "projects",
    )


def write_transcript(tmp_path: Path, session_id: str, text: str = "{}\n") -> Path:
    """Drop a fake session transcript where the trace copy will look for it:
    <projects>/<slug of the agents folder>/<session_id>.jsonl."""
    src_dir = tmp_path / "projects" / AGENTS_SLUG
    src_dir.mkdir(parents=True, exist_ok=True)
    src = src_dir / f"{session_id}.jsonl"
    src.write_text(text)
    return src


def traces_dir(tmp_path: Path, run_id: str = "260731-0900") -> Path:
    return tmp_path / "traces" / TARGET.project_id / TARGET.task_id / run_id


class TestSuccessPath:
    async def test_batch_plan_ok_with_typed_data(self):
        dispatcher, runner = make_dispatcher(
            [ok_proc(cli_payload(envelope_text(PLAN_DATA)))]
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "ok"
        assert isinstance(result.data, BatchPlan)
        assert result.data.items[0].id == "w1-1"
        assert result.error is None
        assert len(runner.calls) == 1

    async def test_argv_and_cwd(self):
        dispatcher, runner = make_dispatcher(
            [ok_proc(cli_payload(envelope_text(PLAN_DATA)))]
        )
        await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        call = runner.calls[0]
        assert call.argv[0] == "claude"
        assert "-p" in call.argv
        fmt_idx = call.argv.index("--output-format")
        assert call.argv[fmt_idx + 1] == "json"
        assert "--strict-mcp-config" in call.argv
        assert "--mcp-config" in call.argv
        assert call.cwd == str(AGENTS_DIR)

    def test_transcripts_are_read_from_the_agents_folders_project(self, tmp_path):
        # Claude Code names a session's project folder after its cwd.
        dispatcher, _ = make_wired_dispatcher(tmp_path, [])
        assert dispatcher._transcript_dir() == tmp_path / "projects" / AGENTS_SLUG

    async def test_prompt_render_contains_all_blocks(self):
        dispatcher, runner = make_dispatcher(
            [ok_proc(cli_payload(envelope_text(PLAN_DATA)))]
        )
        await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        prompt = runner.calls[0].stdin_text
        # template text (thin placeholder names the skill to load)
        assert procedure("batch_plan") in prompt
        # the standard target block — no agent ever guesses ids
        assert "424242748186" in prompt
        assert "424242613304" in prompt
        # the project tree is read-denied, so its path stays out of the
        # prompt: it would only invite a refused read.
        assert PROJECT_PATH not in prompt
        # the input payload
        assert "focus evals X, Y" in prompt
        assert "rc_207" in prompt
        # output requirements: envelope + schema
        assert "failed_expected" in prompt
        assert "BatchPlan" in prompt
        assert "rejected_summary" in prompt  # from model_json_schema()

    async def test_prompt_schema_rendered_without_ascii_escapes(self):
        # ensure_ascii=False (project standard): the schemas' descriptions carry
        # em dashes; —-style escapes would be needless prompt noise.
        dispatcher, runner = make_dispatcher(
            [ok_proc(cli_payload(envelope_text(PLAN_DATA)))]
        )
        await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        prompt = runner.calls[0].stdin_text
        assert "\\u2014" not in prompt
        assert "—" in prompt  # e.g. EvalTarget's docstring-derived description

    async def test_usage_parsed_from_cli_payload(self):
        dispatcher, _ = make_dispatcher(
            [
                ok_proc(
                    cli_payload(
                        envelope_text(PLAN_DATA),
                        cost_usd=0.42,
                        input_tokens=1500,
                        output_tokens=500,
                        duration_ms=90_000,
                    )
                )
            ]
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.usage == Usage(cost_usd=0.42, tokens=2000, wall_secs=90.0)

    async def test_usage_includes_cache_tokens(self):
        # Cache reads typically dominate for skill-loading agents —
        # omitting them would materially undercount Usage.tokens.
        dispatcher, _ = make_dispatcher(
            [
                ok_proc(
                    cli_payload(
                        envelope_text(PLAN_DATA),
                        input_tokens=1000,
                        output_tokens=200,
                        cache_read_input_tokens=50_000,
                        cache_creation_input_tokens=8_000,
                    )
                )
            ]
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.usage.tokens == 59_200


async def test_failed_expected_passes_through():
    dispatcher, _ = make_dispatcher(
        [
            ok_proc(
                cli_payload(
                    envelope_text(
                        PLAN_DATA,
                        status="failed_expected",
                        detail="issue does not reproduce on the baseline",
                    )
                )
            )
        ]
    )
    result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
    assert result.status == "failed_expected"
    assert result.error is None
    assert result.detail == "issue does not reproduce on the baseline"


async def test_failed_expected_with_null_data_carries_detail():
    # data=null is allowed by the rendered contract on failed_expected — the
    # envelope's detail is then the only *why* the caller gets.
    dispatcher, _ = make_dispatcher(
        [
            ok_proc(
                cli_payload(
                    envelope_text(
                        None,
                        status="failed_expected",
                        detail="no plausible fix; issue is stale",
                    )
                )
            )
        ]
    )
    result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
    assert result.status == "failed_expected"
    assert result.data is None
    assert result.error is None
    assert result.detail == "no plausible fix; issue is stale"


class TestRepairRetry:
    async def test_malformed_then_repaired(self):
        dispatcher, runner = make_dispatcher(
            [
                ok_proc(
                    cli_payload("Sure! The plan is: {not json", session_id="sess-7")
                ),
                ok_proc(cli_payload(envelope_text(PLAN_DATA), cost_usd=0.05)),
            ]
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "ok"
        assert isinstance(result.data, BatchPlan)
        assert len(runner.calls) == 2
        # the repair call resumes the same session with the validation errors
        repair = runner.calls[1]
        resume_idx = repair.argv.index("--resume")
        assert repair.argv[resume_idx + 1] == "sess-7"
        assert "did not satisfy the output requirements" in repair.stdin_text

    async def test_schema_invalid_data_triggers_repair(self):
        bad_plan = {"items": [], "open_questions": []}  # missing rejected_summary
        dispatcher, runner = make_dispatcher(
            [
                ok_proc(cli_payload(envelope_text(bad_plan))),
                ok_proc(cli_payload(envelope_text(PLAN_DATA))),
            ]
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "ok"
        assert "rejected_summary" in runner.calls[1].stdin_text

    async def test_items_plus_loop_exit_triggers_repair(self):
        # A composed wave returned through the exit channel. The BatchPlan
        # validator rejects it, the repair retry carries the instructive
        # message, and the corrected items-only plan flows through unchanged.
        conflated = {**PLAN_DATA, "loop_exit": "end the run after these items"}
        dispatcher, runner = make_dispatcher(
            [
                ok_proc(cli_payload(envelope_text(conflated), session_id="sess-9")),
                ok_proc(cli_payload(envelope_text(PLAN_DATA))),
            ]
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "ok"
        assert isinstance(result.data, BatchPlan)
        assert result.data.loop_exit is None
        assert len(result.data.items) == 1
        assert len(runner.calls) == 2
        assert "nothing-to-do-NOW" in runner.calls[1].stdin_text

    async def test_usage_summed_across_repair(self):
        dispatcher, _ = make_dispatcher(
            [
                ok_proc(
                    cli_payload(
                        "no fence here",
                        cost_usd=0.10,
                        input_tokens=100,
                        output_tokens=50,
                        duration_ms=10_000,
                    )
                ),
                # A resumed `claude -p` reports the cost of the whole session
                # so far ($0.10 + $0.20), and its tokens for the round alone.
                ok_proc(
                    cli_payload(
                        envelope_text(PLAN_DATA),
                        cost_usd=0.30,
                        input_tokens=200,
                        output_tokens=100,
                        duration_ms=20_000,
                    )
                ),
            ]
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.usage.cost_usd == pytest.approx(0.30)  # not 0.40
        assert result.usage.tokens == 450
        assert result.usage.wall_secs == pytest.approx(30.0)

    async def test_repair_also_failing_is_parse_failure(self):
        dispatcher, runner = make_dispatcher(
            [
                ok_proc(cli_payload("still not json")),
                ok_proc(cli_payload("STILL not json")),
            ]
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "failed_infra"
        assert result.data is None
        assert result.error.error_class == "parse_failure"
        assert len(runner.calls) == 2  # exactly one repair retry


def verbose_events(result_payload: str, *, session_id: str = "sess-1") -> str:
    """What `claude -p --output-format json` prints with verbose on: a list
    of events, the result object last. The shape is recorded from Claude Code
    2.1.286 (`--verbose`, or `"verbose": true` in a settings file), with the
    fields the dispatcher does not read cut."""
    return json.dumps(
        [
            {
                "type": "system",
                "subtype": "status",
                "status": "requesting",
                "permissionMode": "default",
                "session_id": session_id,
            },
            {
                "type": "system",
                "subtype": "init",
                "cwd": "/tmp/agents",
                "model": "claude-haiku-5-5",
                "tools": ["Read", "Bash"],
                "mcp_servers": [],
                "session_id": session_id,
            },
            {
                "type": "assistant",
                "message": {
                    "role": "assistant",
                    "content": [{"type": "text", "text": "Working on it."}],
                },
                "parent_tool_use_id": None,
                "session_id": session_id,
            },
            {
                "type": "rate_limit_event",
                "rate_limit_info": {"status": "allowed"},
                "session_id": session_id,
            },
            json.loads(result_payload),
        ],
        ensure_ascii=False,
    )


class TestVerboseEventList:
    """A `"verbose": true` the run's `--settings` does not override (or a
    `--verbose` in the CLI options) makes stdout a list of events. The last
    result event is read as the one object."""

    async def test_batch_plan_ok_from_event_list(self):
        dispatcher, _ = make_dispatcher(
            [
                ok_proc(
                    verbose_events(
                        cli_payload(
                            envelope_text(PLAN_DATA),
                            cost_usd=0.42,
                            input_tokens=1500,
                            output_tokens=500,
                            duration_ms=90_000,
                        )
                    )
                )
            ]
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "ok"
        assert isinstance(result.data, BatchPlan)
        assert result.data.items[0].id == "w1-1"
        assert result.usage == Usage(cost_usd=0.42, tokens=2000, wall_secs=90.0)

    async def test_event_list_error_keeps_its_class(self):
        dispatcher, _ = make_dispatcher(
            [
                ok_proc(
                    verbose_events(
                        cli_payload(
                            "API rate limit reached, retry later", is_error=True
                        )
                    )
                )
            ]
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "failed_infra"
        assert result.error.error_class == "rate_limit"

    async def test_event_list_without_a_result_is_agent_crash(self):
        events = json.loads(verbose_events(cli_payload("unused")))[:-1]
        dispatcher, _ = make_dispatcher([ok_proc(json.dumps(events))])
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "failed_infra"
        assert result.error.error_class == "agent_crash"

    def test_the_last_result_event_wins(self):
        dispatcher, _ = make_dispatcher([])
        events = json.loads(verbose_events(cli_payload("first", session_id="a")))
        events.append(json.loads(cli_payload("second", session_id="b")))
        cli = dispatcher._parse_cli_output(json.dumps(events))
        assert cli is not None
        assert cli.result_text == "second"
        assert cli.session_id == "b"

    def test_a_list_of_non_objects_is_not_cli_output(self):
        dispatcher, _ = make_dispatcher([])
        assert dispatcher._parse_cli_output("[1, 2, 3]") is None
        assert dispatcher._parse_cli_output("[]") is None


class TestInfraFailures:
    async def test_timeout_maps_to_failed_infra_timeout(self):
        dispatcher, _ = make_dispatcher([DispatchTimeoutError("900s exceeded")])
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "failed_infra"
        assert result.error.error_class == "timeout"

    async def test_per_role_timeouts(self):
        # 15 min for batch_plan / promote_best / report_writer;
        # 30 min for eval_build / create_experiment_rc / analyze
        dispatcher, runner = make_dispatcher(
            [
                ok_proc(cli_payload(envelope_text(PLAN_DATA))),
                DispatchTimeoutError("expired"),
            ]
        )
        await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert runner.calls[0].timeout_secs == 15 * 60
        item = ExperimentItem(
            id="w1-1",
            type="experiment",
            evaluation_target=[EvalTarget(eval_id="eval_1")],
            promotion_candidate=False,
            work=FixWork(
                issue_memory_id="mem_61",
                hypothesis="h",
                technique="prompt",
                predicted_effect="e",
                needs_eval=False,
                eval_id="eval_1",
            ),
        )
        await dispatcher.analyze_experiment_results(
            AnalysisInput(
                item=item,
                rc_id="rc_300",
                bundle=AnalysisBundle(per_eval=[], spend_total_usd=0.0, errors=[]),
                experiment_memory_id="mem_400",
            )
        )
        assert runner.calls[1].timeout_secs == 30 * 60

    async def test_nonzero_exit_is_agent_crash(self):
        dispatcher, _ = make_dispatcher(
            [SubprocessResult(returncode=1, stdout="", stderr="MCP server not found")]
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "failed_infra"
        assert result.error.error_class == "agent_crash"
        assert "MCP server not found" in result.error.detail

    async def test_unparseable_cli_stdout_is_agent_crash(self):
        dispatcher, _ = make_dispatcher(
            [SubprocessResult(returncode=0, stdout="garbage not json", stderr="")]
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "failed_infra"
        assert result.error.error_class == "agent_crash"

    async def test_cli_is_error_is_provider_error(self):
        dispatcher, _ = make_dispatcher(
            [ok_proc(cli_payload("upstream provider unavailable", is_error=True))]
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "failed_infra"
        assert result.error.error_class == "provider_error"

    async def test_cli_rate_limit_text_classified(self):
        dispatcher, _ = make_dispatcher(
            [ok_proc(cli_payload("API rate limit reached, retry later", is_error=True))]
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "failed_infra"
        assert result.error.error_class == "rate_limit"

    async def test_http_429_text_classified_as_rate_limit(self):
        dispatcher, _ = make_dispatcher(
            [ok_proc(cli_payload("provider returned HTTP 429", is_error=True))]
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.error.error_class == "rate_limit"

    async def test_incidental_429_digits_stay_provider_error(self):
        # a bare "429" substring match would false-positive here
        dispatcher, _ = make_dispatcher(
            [ok_proc(cli_payload("failed to load memory mem_4290", is_error=True))]
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "failed_infra"
        assert result.error.error_class == "provider_error"

    async def test_error_word_does_not_bridge_onto_ids(self):
        # "error" is not an introducer — it would bridge onto ids
        dispatcher, _ = make_dispatcher(
            [ok_proc(cli_payload("error: mem_429 unavailable", is_error=True))]
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.error.error_class == "provider_error"


class TestProtocolSurface:
    def test_satisfies_agent_dispatcher_protocol(self):
        dispatcher, _ = make_dispatcher([])
        assert isinstance(dispatcher, AgentDispatcher)


class TestFencedBlockExtraction:
    async def test_final_fenced_block_wins_over_earlier_ones(self):
        # agents often emit intermediate fenced JSON; the FINAL block is the
        # contract
        text = (
            'First draft:\n```json\n{"scratch": true}\n```\n'
            f"{envelope_text(PLAN_DATA, prose='Final answer:')}"
        )
        dispatcher, _ = make_dispatcher([ok_proc(cli_payload(text))])
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "ok"
        assert isinstance(result.data, BatchPlan)

    async def test_other_language_fence_does_not_mispair(self):
        # A ```python block's fences must not pair with the
        # envelope's — the envelope after it still parses, with no repair round
        text = (
            "I checked with a script:\n```python\nprint(check())\n```\n"
            f"{envelope_text(PLAN_DATA, prose='All good. Final answer:')}"
        )
        dispatcher, runner = make_dispatcher([ok_proc(cli_payload(text))])
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "ok"
        assert isinstance(result.data, BatchPlan)
        assert len(runner.calls) == 1  # no repair round burned

    async def test_stale_valid_draft_never_wins_over_broken_final(self):
        # An earlier schema-valid draft envelope must not be
        # silently accepted when the FINAL block is broken — that failure goes
        # to the repair retry.
        stale_draft = dict(PLAN_DATA, rejected_summary="STALE DRAFT — superseded")
        text = (
            f"{envelope_text(stale_draft, prose='Draft:')}\n"
            "Wait, revising…\n```json\n{broken final\n```"
        )
        repaired = envelope_text(PLAN_DATA, prose="Corrected:")
        dispatcher, runner = make_dispatcher(
            [ok_proc(cli_payload(text)), ok_proc(cli_payload(repaired))]
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert len(runner.calls) == 2  # the repair retry ran
        assert result.status == "ok"
        assert result.data.rejected_summary != "STALE DRAFT — superseded"

    async def test_truncated_final_block_never_falls_back_to_stale_draft(self):
        # A final ```json block cut off mid-JSON with NO closing
        # fence (exactly what a max-token cutoff produces) must not let the
        # earlier complete draft win — it goes to the repair retry.
        stale_draft = dict(PLAN_DATA, rejected_summary="STALE DRAFT — superseded")
        text = (
            f"{envelope_text(stale_draft, prose='Draft:')}\n"
            'Final answer:\n```json\n{"status": "ok", "data": {"items": ['
        )
        repaired = envelope_text(PLAN_DATA, prose="Corrected:")
        dispatcher, runner = make_dispatcher(
            [ok_proc(cli_payload(text)), ok_proc(cli_payload(repaired))]
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert len(runner.calls) == 2  # the repair retry ran
        assert "incomplete" in runner.calls[1].stdin_text
        assert result.status == "ok"
        assert result.data.rejected_summary != "STALE DRAFT — superseded"

    async def test_indented_final_fences_never_fall_back_to_stale_draft(self):
        # Indented fences (common inside list items) don't match
        # the line-anchored fence regex — the opener probe (which permits
        # leading indentation) must still catch them so the stale draft never
        # wins.
        stale_draft = dict(PLAN_DATA, rejected_summary="STALE DRAFT — superseded")
        indented_block = json.dumps({"status": "ok", "data": PLAN_DATA})
        text = (
            f"{envelope_text(stale_draft, prose='Draft:')}\n"
            f"- Final answer:\n  ```json\n  {indented_block}\n  ```"
        )
        repaired = envelope_text(PLAN_DATA, prose="Corrected:")
        dispatcher, runner = make_dispatcher(
            [ok_proc(cli_payload(text)), ok_proc(cli_payload(repaired))]
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert len(runner.calls) == 2  # the repair retry ran
        assert result.status == "ok"
        assert result.data.rejected_summary != "STALE DRAFT — superseded"

    async def test_prose_mention_of_json_fence_is_not_a_false_positive(self):
        # A mid-sentence ```json mention after the valid final
        # block must not trip the opener probe — that would burn a repair
        # round on output that was complete and valid.
        text = (
            f"{envelope_text(PLAN_DATA, prose='Final answer:')}\n"
            "Note: I put the result in a ```json block above."
        )
        dispatcher, runner = make_dispatcher([ok_proc(cli_payload(text))])
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "ok"
        assert isinstance(result.data, BatchPlan)
        assert len(runner.calls) == 1  # no repair round burned

    async def test_jsonc_fence_is_not_a_false_positive(self):
        # Other fence tags (```jsonc/```json5) after the valid
        # final block are not ```json openers.
        text = (
            f"{envelope_text(PLAN_DATA, prose='Final answer:')}\n"
            "For reference, annotated:\n```jsonc\n{// comment\n}\n```"
        )
        dispatcher, runner = make_dispatcher([ok_proc(cli_payload(text))])
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "ok"
        assert isinstance(result.data, BatchPlan)
        assert len(runner.calls) == 1  # no repair round burned

    async def test_truncated_only_block_is_parse_error_then_repaired(self):
        # no complete block at all + an opener → clear parse error, repair runs
        text = 'Answer:\n```json\n{"status": "ok", "data"'
        repaired = envelope_text(PLAN_DATA, prose="Corrected:")
        dispatcher, runner = make_dispatcher(
            [ok_proc(cli_payload(text)), ok_proc(cli_payload(repaired))]
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert len(runner.calls) == 2
        assert "no complete fenced block" in runner.calls[1].stdin_text
        assert result.status == "ok"


async def test_report_writer_dispatch():
    run_status = RunStatus(
        project_id="424242748186",
        task_id="424242613304",
        guidance="one wave, cheapest issues",
        baseline_history=["rc_207"],
        waves=[],
        spend_total_usd=3.5,
        time_remaining_secs=0.0,
        exit_reason="wrap_up",
    )
    # The agent returns MARKDOWN; code (report.py) writes the file.
    dispatcher, runner = make_dispatcher(
        [
            ok_proc(
                cli_payload(
                    envelope_text({"markdown": "# Kiln Harness Tuner run report\n…"})
                )
            )
        ]
    )
    result = await dispatcher.report_writer(ReportInput(run_status=run_status))
    assert result.status == "ok"
    assert isinstance(result.data, ReportMarkdown)
    assert result.data.markdown == "# Kiln Harness Tuner run report\n…"
    assert runner.calls[0].timeout_secs == 15 * 60
    assert procedure("report_writer") in runner.calls[0].stdin_text


async def test_experiment_result_output_model():
    res_data = {
        "successful": True,
        "findings": "retry-skill removes 429 failures",
        "memory_overview": "EXP 0722-w1-1: retry-skill for 429s — +18%, n=34, p=.04",
        "memory_content": "full table…",
    }
    item = ExperimentItem(
        id="w1-1",
        type="experiment",
        evaluation_target=[EvalTarget(eval_id="eval_1")],
        promotion_candidate=True,
        work=FixWork(
            issue_memory_id="mem_61",
            hypothesis="h",
            technique="skill",
            predicted_effect="e",
            needs_eval=False,
            eval_id="eval_1",
        ),
    )
    dispatcher, _ = make_dispatcher([ok_proc(cli_payload(envelope_text(res_data)))])
    result = await dispatcher.analyze_experiment_results(
        AnalysisInput(
            item=item,
            rc_id="rc_300",
            bundle=AnalysisBundle(per_eval=[], spend_total_usd=1.8, errors=[]),
            experiment_memory_id="mem_400",
        )
    )
    assert result.status == "ok"
    assert isinstance(result.data, ExperimentResult)
    assert result.data.per_ingredient_outcomes is None


class TestRenderedTargetBlock:
    """The rendered block was the ONLY path by which a host
    reached an agent, and all 61 curl calls in the 07-30 run copied it from
    there. The field survives on the model for the code that needs it."""

    async def test_no_host_reaches_the_prompt(self):
        dispatcher, runner = make_dispatcher(
            [ok_proc(cli_payload(envelope_text(PLAN_DATA)))]
        )
        await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        prompt = runner.calls[0].stdin_text
        assert "kiln_host" not in prompt
        assert TARGET.kiln_host not in prompt
        assert "localhost" not in prompt
        assert "8757" not in prompt

    async def test_the_ids_render_and_the_project_path_does_not(self):
        # The project tree is read-denied to every agent, so its
        # path is withheld from the prompt; the ids still render.
        dispatcher, runner = make_dispatcher(
            [ok_proc(cli_payload(envelope_text(PLAN_DATA)))]
        )
        await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        prompt = runner.calls[0].stdin_text
        assert TARGET.project_id in prompt
        assert TARGET.task_id in prompt
        assert TARGET.project_path not in prompt

    def test_the_model_still_carries_the_host(self):
        # Four live consumers: the per-run MCP host injection, KilnClient, the
        # preflight wave-log event, and the preflight failure message (asserted
        # in TestPreflight, where the preflight helpers live). Dropping the
        # field breaks the run's ability to reach Kiln at all.
        assert TARGET.model_dump()["kiln_host"] == "http://localhost:8757"


class TestTraceCopy:
    async def test_success_copies_transcript(self, tmp_path):
        write_transcript(tmp_path, "sess-1", '{"turn": 1}\n')
        dispatcher, _ = make_wired_dispatcher(
            tmp_path, [ok_proc(cli_payload(envelope_text(PLAN_DATA)))]
        )
        await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        dest = traces_dir(tmp_path) / "batch_plan-loop-sess-1.jsonl"
        assert dest.read_text() == '{"turn": 1}\n'
        # Success leaves no stderr file (issue 9: failures only).
        assert not list(traces_dir(tmp_path).glob("*-stderr.txt"))

    async def test_repair_retry_recopies_same_session(self, tmp_path):
        src = write_transcript(tmp_path, "sess-7", "first\n")
        dispatcher, runner = make_wired_dispatcher(
            tmp_path,
            [
                ok_proc(cli_payload("not json at all", session_id="sess-7")),
                ok_proc(cli_payload(envelope_text(PLAN_DATA), session_id="sess-7")),
            ],
        )

        # The transcript grows between rounds; the second copy overwrites.
        class GrowingRunner:
            async def run(
                self, argv, *, stdin_text, timeout_secs, cwd, session_env=None
            ):
                result = await runner.run(
                    argv,
                    stdin_text=stdin_text,
                    timeout_secs=timeout_secs,
                    cwd=cwd,
                )
                src.write_text("first\nsecond\n")
                return result

        dispatcher._runner = GrowingRunner()
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "ok"
        dest = traces_dir(tmp_path) / "batch_plan-loop-sess-7.jsonl"
        assert dest.read_text() == "first\nsecond\n"

    async def test_missing_transcript_never_fails_dispatch(self, tmp_path):
        # No transcript written — the copy logs-and-continues (issue 12).
        dispatcher, _ = make_wired_dispatcher(
            tmp_path, [ok_proc(cli_payload(envelope_text(PLAN_DATA)))]
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "ok"
        assert not list(traces_dir(tmp_path).glob("*.jsonl"))

    async def test_nonzero_exit_persists_stderr(self, tmp_path):
        dispatcher, _ = make_wired_dispatcher(
            tmp_path,
            [SubprocessResult(returncode=1, stdout="", stderr="MCP spawn failed")],
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "failed_infra"
        stderr_file = traces_dir(tmp_path) / "batch_plan-loop-nosession-stderr.txt"
        assert stderr_file.read_text() == "MCP spawn failed"

    async def test_cli_is_error_persists_stderr_and_trace(self, tmp_path):
        write_transcript(tmp_path, "sess-1")
        dispatcher, _runner = make_wired_dispatcher(
            tmp_path,
            [
                SubprocessResult(
                    returncode=0,
                    stdout=cli_payload("rate limit reached", is_error=True),
                    stderr="upstream 429",
                )
            ],
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "failed_infra"
        assert (traces_dir(tmp_path) / "batch_plan-loop-sess-1.jsonl").is_file()
        stderr_file = traces_dir(tmp_path) / "batch_plan-loop-sess-1-stderr.txt"
        assert stderr_file.read_text() == "upstream 429"

    async def test_unwired_dispatcher_copies_nothing(self, tmp_path):
        dispatcher, _ = make_dispatcher(
            [ok_proc(cli_payload(envelope_text(PLAN_DATA)))]
        )
        await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert not (tmp_path / "traces").exists()


def preflight_payload(ping=None, status: str = "ok", detail=None) -> str:
    """`ping` is whatever the gateway's ping tool handed back: its JSON text
    `{"ok": true}` by default."""
    if ping is None:
        ping = '{"ok": true}'
    data = {"ping": ping} if status == "ok" else None
    return cli_payload(envelope_text(data, status=status, detail=detail))


async def test_analyze_label_uses_item_id_not_memory_id(tmp_path):
    # AnalysisInput carries both `item` and `experiment_memory_id` — the
    # label precedence must pick item.id (getattr-chain order matters).
    write_transcript(tmp_path, "sess-1")
    res_data = {
        "successful": True,
        "findings": "f",
        "memory_overview": "EXP 0731-w3-2: x — +1%, n=2, p=.5",
        "memory_content": "c",
    }
    dispatcher, _ = make_wired_dispatcher(
        tmp_path, [ok_proc(cli_payload(envelope_text(res_data)))]
    )
    item = ExperimentItem(
        id="w3-2",
        type="experiment",
        evaluation_target=[EvalTarget(eval_id="eval_1")],
        promotion_candidate=False,
        work=FixWork(
            issue_memory_id="mem_61",
            hypothesis="h",
            technique="prompt",
            predicted_effect="e",
            needs_eval=False,
            eval_id="eval_1",
        ),
    )
    await dispatcher.analyze_experiment_results(
        AnalysisInput(
            item=item,
            rc_id="rc_300",
            bundle=AnalysisBundle(per_eval=[], spend_total_usd=0.0, errors=[]),
            experiment_memory_id="mem_400",
        )
    )
    dest = traces_dir(tmp_path) / "analyze_experiment_results-w3-2-sess-1.jsonl"
    assert dest.is_file()


async def test_describe_eval_round_trip_and_per_eval_label(tmp_path):
    # The label matters more here than anywhere else: the
    # fan-out runs SETUP_DESCRIBE_CONCURRENCY sessions at once, and the
    # per-session scratch sandbox is keyed by it — a shared `describe_eval-
    # loop` tree would put concurrent sessions in each other's files.
    write_transcript(tmp_path, "sess-1")
    description = {
        "overview": "replies drop the <handoff> block",
        "description": "Every reply must end with a <handoff> block.",
    }
    dispatcher, runner = make_wired_dispatcher(
        tmp_path, [ok_proc(cli_payload(envelope_text(description)))]
    )

    result = await dispatcher.describe_eval(
        DescribeEvalInput(
            eval_id="424242966189", eval_name="Handoff Block", spec_id="424242331708"
        )
    )

    assert result.status == "ok"
    assert isinstance(result.data, EvalDescription)
    assert result.data.overview == "replies drop the <handoff> block"
    assert (traces_dir(tmp_path) / "describe_eval-424242966189-sess-1.jsonl").is_file()

    # The template was rendered, with the read-only tool set and its own
    # timeout — a describe session never needs longer than the loop's own.
    assert procedure("describe_eval") in runner.calls[0].stdin_text
    assert runner.calls[0].timeout_secs == AGENT_TIMEOUTS_SECS["describe_eval"]


class TestAsyncioSubprocessRunner:
    """The one place the real runner is exercised against a real child — the
    unit tier is otherwise scripted."""

    async def spawn(self, monkeypatch, script: str, timeout_secs: float = 30.0):
        """Start a real `runner.run` on a child that outlives the test, and
        hand back (task, process). Only the process HANDLE is intercepted —
        the spawn, the kill and the reap are the real thing."""
        spawned: list = []
        started = asyncio.Event()
        real_exec = asyncio.create_subprocess_exec

        async def capture(*argv, **kwargs):
            proc = await real_exec(*argv, **kwargs)
            spawned.append(proc)
            started.set()
            return proc

        monkeypatch.setattr(asyncio, "create_subprocess_exec", capture)
        task = asyncio.create_task(
            AsyncioSubprocessRunner().run(
                [sys.executable, "-c", script],
                stdin_text="",
                timeout_secs=timeout_secs,
                cwd=".",
            )
        )
        # Bounded: if the spawn itself fails (sandboxed CI, fd exhaustion),
        # the runner task dies and `started` is never set — wait_for turns
        # that into a fast, legible failure instead of a spin that no
        # pytest-timeout is installed to break.
        try:
            await asyncio.wait_for(started.wait(), 5)
        except TimeoutError:
            task.cancel()
            raise AssertionError(
                f"the child never spawned: {task.exception() if task.done() else task}"
            ) from None
        return task, spawned[0]

    async def test_the_child_s_pwd_is_its_working_folder(self, tmp_path, monkeypatch):
        # OpenCode takes its project folder from PWD: with the tuner's own
        # PWD it does not find the session folder's skills.
        monkeypatch.setenv("PWD", "/somewhere/else")
        result = await AsyncioSubprocessRunner().run(
            [sys.executable, "-c", "import os; print(os.environ['PWD'])"],
            stdin_text="",
            timeout_secs=30,
            cwd=str(tmp_path),
        )
        assert result.stdout.strip() == str(tmp_path)

    async def test_cancelling_kills_and_reaps_the_child(self, monkeypatch):
        # Without the kill, a cancelled dispatch leaves a live `claude -p`
        # session spending for the rest of its timeout — setup's describe
        # fan-out cancels siblings on a fatal, so this is a live path.
        task, proc = await self.spawn(monkeypatch, "import time; time.sleep(30)")

        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

        # The SIGNAL, not just "it ended": `is not None` would also pass on a
        # child that exited by itself, so it would not notice a future
        # kill→terminate change silently failing on a child ignoring SIGTERM.
        assert proc.returncode == -signal.SIGKILL  # killed AND reaped

    async def test_a_timeout_kills_and_reaps_the_child(self, monkeypatch):
        # The branch with real production traffic, and the OTHER caller of
        # `_kill_and_reap`. The scripted SubprocessRunner seam raises
        # DispatchTimeoutError itself, so it cannot see the kill at all —
        # this is the blind spot the class exists to close.
        task, proc = await self.spawn(
            monkeypatch, "import time; time.sleep(30)", timeout_secs=0.2
        )

        with pytest.raises(DispatchTimeoutError, match="wall-clock timeout"):
            await task

        assert proc.returncode == -signal.SIGKILL  # not left running for 30s

    async def test_the_child_leads_its_own_process_group(self, monkeypatch):
        # start_new_session: the kill reaches MCP servers and
        # Bash children because they share the child's group.
        task, _ = await self.spawn(
            monkeypatch,
            "import os, sys; sys.stdout.write(str(os.getpgid(0) == os.getpid()))",
        )
        result = await task
        assert result.stdout == "True"

    async def test_secret_looking_env_names_are_withheld(self, monkeypatch):
        monkeypatch.setenv("KILN_HARNESS_TUNER_TEST_SECRET_TOKEN", "hunter2")
        monkeypatch.setenv("KILN_HARNESS_TUNER_TEST_PLAIN", "visible")
        task, _ = await self.spawn(
            monkeypatch,
            "import os, sys; sys.stdout.write("
            "','.join(k for k in "
            "('KILN_HARNESS_TUNER_TEST_SECRET_TOKEN','KILN_HARNESS_TUNER_TEST_PLAIN') "
            "if k in os.environ))",
        )
        result = await task
        assert result.stdout == "KILN_HARNESS_TUNER_TEST_PLAIN"

    async def test_a_normal_run_returns_the_childs_output(self, monkeypatch):
        task, proc = await self.spawn(
            monkeypatch, "import sys; sys.stdout.write('hi'); sys.exit(0)"
        )

        result = await task

        assert (result.returncode, result.stdout) == (0, "hi")
        assert proc.returncode == 0


class TestRunLogging:
    """The dispatcher's lifecycle moments reach `logging`, which
    `kiln_harness_tuner.logbook` points at `runs/<run_id>/kiln-harness-tuner.log`. A
    dispatch is the loop's longest silence — up to 30 minutes of one subprocess — so
    spawn, exit, timeout, crash and cost each have to leave a line."""

    async def test_spawn_and_completion_are_logged_with_cost_and_session(self, caplog):
        dispatcher, _ = make_dispatcher(
            [ok_proc(cli_payload(envelope_text(PLAN_DATA), cost_usd=1.25))]
        )
        with caplog.at_level("INFO", logger="kiln_harness_tuner.dispatch.claude_cli"):
            await dispatcher.batch_plan(BATCH_PLAN_INPUT)

        text = "\n".join(r.getMessage() for r in caplog.records)
        assert "dispatch batch_plan-loop: spawning claude -p (timeout 900s)" in text
        assert "dispatch batch_plan-loop: claude -p exited 0 after" in text
        assert "dispatch batch_plan-loop: session sess-1 · 1200 tokens" in text

    async def test_a_timeout_is_logged_at_error(self, caplog):
        dispatcher, _ = make_dispatcher(
            [DispatchTimeoutError("claude -p exceeded 60s")]
        )
        with caplog.at_level("INFO", logger="kiln_harness_tuner.dispatch.claude_cli"):
            result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)

        assert result.status == "failed_infra"
        errors = [r for r in caplog.records if r.levelname == "ERROR"]
        assert any("TIMEOUT after" in r.getMessage() for r in errors)

    async def test_a_nonzero_exit_logs_the_stderr_tail(self, caplog):
        crash = SubprocessResult(
            returncode=1,
            stdout="",
            stderr='MCP server "kiln_api_mcp" failed to start\nTraceback…',
        )
        dispatcher, _ = make_dispatcher([crash])
        with caplog.at_level("INFO", logger="kiln_harness_tuner.dispatch.claude_cli"):
            result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)

        assert result.status == "failed_infra"
        text = "\n".join(r.getMessage() for r in caplog.records)
        assert "NONZERO EXIT 1 — stderr tail:" in text
        # The process-layer detail nothing else keeps.
        assert 'MCP server "kiln_api_mcp" failed to start' in text

    async def test_a_cli_error_and_a_rejected_envelope_are_logged(self, caplog):
        dispatcher, _ = make_dispatcher(
            [ok_proc(cli_payload("rate limit reached", is_error=True))]
        )
        with caplog.at_level("INFO", logger="kiln_harness_tuner.dispatch.claude_cli"):
            await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert any(
            "CLI reported an error (rate_limit)" in r.getMessage()
            for r in caplog.records
        )

        caplog.clear()
        # No fence at all, twice — the repair retry then the parse_failure.
        dispatcher, _ = make_dispatcher(
            [ok_proc(cli_payload("no json here")), ok_proc(cli_payload("still none"))]
        )
        with caplog.at_level("INFO", logger="kiln_harness_tuner.dispatch.claude_cli"):
            await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        warnings = [r for r in caplog.records if r.levelname == "WARNING"]
        assert len(warnings) == 2  # the first attempt and the repair retry
        assert all("envelope rejected" in r.getMessage() for r in warnings)

    async def test_a_stderr_tail_on_a_clean_exit_is_debug_only(self, caplog):
        noisy = SubprocessResult(
            returncode=0,
            stdout=cli_payload(envelope_text(PLAN_DATA)),
            stderr="deprecation: --foo is going away",
        )
        dispatcher, _ = make_dispatcher([noisy])
        with caplog.at_level("INFO", logger="kiln_harness_tuner.dispatch.claude_cli"):
            await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert "deprecation" not in "\n".join(r.getMessage() for r in caplog.records)

        caplog.clear()
        dispatcher, _ = make_dispatcher([noisy])
        with caplog.at_level("DEBUG", logger="kiln_harness_tuner.dispatch.claude_cli"):
            await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert "deprecation" in "\n".join(r.getMessage() for r in caplog.records)


# ---- per-role model/effort + turn cap ----


class TestRoleOverridesAndCaps:
    async def test_default_argv_pins_model_and_effort_with_no_turn_cap(self):
        dispatcher, runner = make_dispatcher(
            [ok_proc(cli_payload(envelope_text(PLAN_DATA)))]
        )
        await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        argv = runner.calls[0].argv
        assert argv[argv.index("--model") + 1] == "opus"
        assert argv[argv.index("--effort") + 1] == "high"
        # Uncapped by default: long sessions are productive, not loops —
        # --max-turns is an opt-in operator knob.
        assert "--max-turns" not in argv

    async def test_per_role_overrides_reach_argv(self):
        dispatcher, runner = make_dispatcher(
            [ok_proc(cli_payload(envelope_text(PLAN_DATA)))],
            models={"batch_plan": "sonnet"},
            efforts={"batch_plan": "medium"},
            max_turns=100,
        )
        await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        argv = runner.calls[0].argv
        assert argv[argv.index("--model") + 1] == "sonnet"
        assert argv[argv.index("--effort") + 1] == "medium"
        assert argv[argv.index("--max-turns") + 1] == "100"

    async def test_unlisted_role_keeps_the_pinned_defaults(self):
        dispatcher, runner = make_dispatcher(
            [ok_proc(cli_payload(envelope_text(PLAN_DATA)))],
            models={"describe_eval": "haiku"},
        )
        await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        argv = runner.calls[0].argv
        assert argv[argv.index("--model") + 1] == "opus"

    def test_every_per_role_model_default_names_a_real_role(self):
        assert set(AGENT_MODEL_DEFAULTS) <= set(AGENT_TIMEOUTS_SECS)


class TestSecretHygiene:
    """Transcripts are committed and agents hold Bash: known
    credential shapes are blanked on copy, secret-looking env names never
    reach the child."""

    def test_redact_secrets_blanks_known_shapes_and_nothing_else(self):
        from kiln_harness_tuner.dispatch.claude_cli import redact_secrets

        text = (
            "key sk-ant-api03-abcdefghijklmnop rest; "
            "or sk-or-v1-0123456789abcdef0123; "
            "gh ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ012345; "
            "parse r:abcdefghijklmnopqrstuvwxyz0123; "
            "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig; "
            '{\\"Authorization\\": \\"r:zyxwvutsrqponmlkjihgfedcba9876\\"} '
            '{"api_key": "plain-secret-value"} '
            "tokens 1200 error: mem_429 sk-short"
        )
        out = redact_secrets(text)
        for leaked in (
            "abcdefghijklmnop",
            "0123456789abcdef0123",
            "ABCDEFGHIJKLMNOPQRSTUVWXYZ012345",
            "abcdefghijklmnopqrstuvwxyz0123",
            "eyJhbGciOiJIUzI1NiJ9",
            "zyxwvutsrqponmlkjihgfedcba9876",
            "plain-secret-value",
        ):
            assert leaked not in out, leaked
        assert out.count("[REDACTED]") == 7
        # Ordinary text, token COUNTS and short ids survive byte-for-byte.
        for kept in ("tokens 1200", "error: mem_429", "sk-short", "Bearer "):
            assert kept in out, kept
        assert redact_secrets("nothing secret here") == "nothing secret here"

    def test_child_env_withholds_secret_names_unless_kept(self):
        from kiln_harness_tuner.dispatch.claude_cli import child_env

        env, withheld = child_env(
            {
                "PATH": "/bin",
                "ANTHROPIC_API_KEY": "sk-ant-x",
                "GITHUB_TOKEN": "ghp_x",
                "DB_PASSWORD": "x",
                "CLAUDE_CODE_OAUTH_TOKEN": "keep-me",
                "HTTPS_PROXY": "http://proxy",
                "KILN_HARNESS_TUNER_CHILD_ENV_KEEP": "GITHUB_TOKEN",
            }
        )
        assert withheld == ["ANTHROPIC_API_KEY", "DB_PASSWORD"]
        assert set(env) == {
            "PATH",
            "CLAUDE_CODE_OAUTH_TOKEN",
            "HTTPS_PROXY",
            "KILN_HARNESS_TUNER_CHILD_ENV_KEEP",
            "GITHUB_TOKEN",
        }

    async def test_trace_copy_is_redacted(self, tmp_path):
        write_transcript(
            tmp_path, "sess-1", '{"tool_result": "Bearer abcdefghijklmnopqrstu"}\n'
        )
        dispatcher, _ = make_wired_dispatcher(
            tmp_path, [ok_proc(cli_payload(envelope_text(PLAN_DATA)))]
        )
        await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        dest = traces_dir(tmp_path) / "batch_plan-loop-sess-1.jsonl"
        assert dest.read_text() == '{"tool_result": "Bearer [REDACTED]"}\n'


class TestTimeoutRecovery:
    """A session killed at its cap never prints `total_cost_usd` or a
    session id: the most expensive dispatch shape would book $0 and copy
    nothing."""

    TRANSCRIPT = (
        '{"type":"user","message":{"role":"user","content":"hi"}}\n'
        '{"type":"assistant","message":{"usage":{"input_tokens":100,'
        '"output_tokens":20,"cache_read_input_tokens":300,'
        '"cache_creation_input_tokens":5}}}\n'
        '{"type":"assistant","message":{"usage":{"input_tokens":50,'
        '"output_tokens":25,"token":"sk-ant-api03-abcdefghijklmnop"}}}\n'
        "not json\n"
    )

    def test_transcript_usage_tokens_sums_every_turn(self, tmp_path):
        from kiln_harness_tuner.dispatch.claude_cli import transcript_usage

        path = tmp_path / "s.jsonl"
        path.write_text(self.TRANSCRIPT)
        assert transcript_usage(path).reported_tokens == 100 + 20 + 300 + 5 + 50 + 25

    async def test_timeout_recovers_the_transcript_at_the_chosen_session_id(
        self, tmp_path
    ):
        src_dir = tmp_path / "projects" / AGENTS_SLUG
        src_dir.mkdir(parents=True)
        # A sibling still RUNNING (its transcript is newer than ours) — the
        # find-by-elimination would pick it, and the resume path would then
        # resume the sibling.
        transcript = self.TRANSCRIPT
        chosen: list[str] = []

        class WritesThenTimesOut:
            async def run(
                self, argv, *, stdin_text, timeout_secs, cwd, session_env=None
            ):
                session_id = argv[argv.index("--session-id") + 1]
                chosen.append(session_id)
                (src_dir / f"{session_id}.jsonl").write_text(transcript)
                (src_dir / "sibling-still-running.jsonl").write_text(transcript * 3)
                raise DispatchTimeoutError("claude -p exceeded 1s wall-clock timeout")

        dispatcher, _ = make_wired_dispatcher(tmp_path, [])
        dispatcher._runner = WritesThenTimesOut()

        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)

        assert result.status == "failed_infra"
        assert result.error is not None and result.error.error_class == "timeout"
        assert result.usage.cost_usd == 0.0
        assert result.usage.tokens == 500  # ours, not the sibling's
        (session_id,) = chosen
        uuid.UUID(session_id)  # a valid uuid, as the CLI requires
        dest = traces_dir(tmp_path) / f"batch_plan-loop-{session_id}-timeout.jsonl"
        assert dest.is_file()
        assert "sk-ant-api03-abcdefghijklmnop" not in dest.read_text()
        assert "[REDACTED]" in dest.read_text()

    async def test_timeout_with_no_new_transcript_books_no_tokens(self, tmp_path):
        dispatcher, _ = make_wired_dispatcher(
            tmp_path, [DispatchTimeoutError("claude -p exceeded 1s")]
        )
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "failed_infra"
        assert result.usage.tokens == 0
        assert not list(traces_dir(tmp_path).glob("*-timeout.jsonl"))


class TestAgentLaneBreaker:
    """Quota/auth from `claude -p` stop the run like the eval lane's
    breaker; they are not `provider_error`, which walks the ladder."""

    def test_classifier_knows_quota_auth_and_the_cli_usage_limit(self):
        from kiln_harness_tuner.dispatch.claude_cli import _classify_cli_error

        assert _classify_cli_error("Claude AI usage limit reached|1757400000") == (
            "quota_exhausted"
        )
        assert _classify_cli_error(
            '{"code":402,"message":"requires more credits"}'
        ) == ("quota_exhausted")
        assert _classify_cli_error("Invalid API key · Please run /login") == "auth"
        assert (
            _classify_cli_error("API rate limit reached, retry later") == "rate_limit"
        )
        assert _classify_cli_error("something else broke") == "provider_error"

    async def test_quota_error_raises_the_circuit_breaker(self):
        from kiln_harness_tuner.provider_errors import ProviderQuotaError

        dispatcher, _ = make_dispatcher(
            [
                ok_proc(
                    json.dumps(
                        {
                            "is_error": True,
                            "result": "Claude AI usage limit reached|1757400000",
                            "session_id": "sess-q",
                        }
                    )
                )
            ]
        )
        with pytest.raises(ProviderQuotaError, match="usage limit"):
            await dispatcher.batch_plan(BATCH_PLAN_INPUT)


class TestResumeOnTimeout:
    """A build session killed at its cap is resumed once with a short cap
    and told to finish with what it already created — a fresh retry would
    duplicate every artifact it had POSTed."""

    async def test_timed_out_build_is_resumed_once(self, tmp_path):
        src_dir = tmp_path / "projects" / AGENTS_SLUG
        src_dir.mkdir(parents=True)
        calls: list[list[str]] = []
        payload = cli_payload(
            envelope_text({"rc_id": "rc_new", "build_notes": "finished on resume"}),
            session_id="orphan-7",
        )

        class TimesOutThenFinishes:
            async def run(
                self, argv, *, stdin_text, timeout_secs, cwd, session_env=None
            ):
                calls.append(list(argv))
                if len(calls) == 1:
                    session_id = argv[argv.index("--session-id") + 1]
                    (src_dir / f"{session_id}.jsonl").write_text(
                        "\n".join(
                            json.dumps({"message": message})
                            for message in (
                                {
                                    "usage": {"input_tokens": 10, "output_tokens": 5},
                                    "content": [
                                        {
                                            "type": "tool_use",
                                            "id": "read",
                                            "name": "mcp__kiln__kiln_skill",
                                            "input": {
                                                "resource": f"skill://kiln/./{procedure('create_experiment_rc')}#instructions"
                                            },
                                        }
                                    ],
                                },
                                {
                                    "content": [
                                        {
                                            "type": "tool_result",
                                            "tool_use_id": "read",
                                            "content": "procedure",
                                        }
                                    ]
                                },
                            )
                        )
                    )
                    raise DispatchTimeoutError("claude -p exceeded 1800s")
                assert timeout_secs == 600.0  # the short resume cap
                assert "finish" in stdin_text.lower()
                return ok_proc(payload)

        from conftest import fix_item

        dispatcher, _ = make_wired_dispatcher(tmp_path, [])
        dispatcher._candidate_run.assume_reads = False
        dispatcher._runner = TimesOutThenFinishes()

        result = await dispatcher.create_experiment_rc(
            RcBuildInput(item=fix_item(), baseline=BASELINE)
        )

        assert result.status == "ok"
        assert result.data is not None and result.data.rc_id == "rc_new"
        assert len(calls) == 2
        chosen = calls[0][calls[0].index("--session-id") + 1]
        assert calls[1][calls[1].index("--resume") + 1] == chosen
        assert "--session-id" not in calls[1]  # resume names the session
        assert result.usage.tokens == 15 + 1200  # the transcript, then the resume

    async def test_roles_that_create_nothing_are_not_resumed(self, tmp_path):
        src_dir = tmp_path / "projects" / AGENTS_SLUG
        src_dir.mkdir(parents=True)
        calls = 0

        class TimesOut:
            async def run(
                self, argv, *, stdin_text, timeout_secs, cwd, session_env=None
            ):
                nonlocal calls
                calls += 1
                (src_dir / "orphan-1.jsonl").write_text("{}\n")
                raise DispatchTimeoutError("claude -p exceeded 900s")

        dispatcher, _ = make_wired_dispatcher(tmp_path, [])
        dispatcher._runner = TimesOut()
        result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert result.status == "failed_infra"
        assert calls == 1


# ---- env/redaction gaps, bare status numbers, stale timed-out entries,
# ---- the breaker's usage


class TestReviewFollowUps:
    def test_child_env_withholds_pat_key_auth_names_and_credential_urls(self):
        from kiln_harness_tuner.dispatch.claude_cli import child_env

        env, withheld = child_env(
            {
                "PATH": "/bin",
                "GH_PAT": "github_pat_x",
                "OPENROUTER_KEY": "sk-or-x",
                "NPM_AUTH": "x",
                "DATABASE_URL": "postgres://u:pw@h/db",
                "PUBLIC_URL": "https://example.com/path",
                "PATTERN": "not a pat",
                "KEYBOARD": "not a key",
            }
        )
        assert withheld == ["DATABASE_URL", "GH_PAT", "NPM_AUTH", "OPENROUTER_KEY"]
        assert set(env) == {"PATH", "PUBLIC_URL", "PATTERN", "KEYBOARD"}

    def test_redact_secrets_covers_fine_grained_pats_unquoted_keys_and_urls(self):
        from kiln_harness_tuner.dispatch.claude_cli import redact_secrets

        text = (
            "github_pat_11ABCDEFG0123456789abcdefghij; "
            "token: yaml-style-secret-value\n"
            "api_key=ini-style-secret-value\n"
            "postgres://alice:s3cretpw@db.example/app; "
            "token: short; tokens: 1200"
        )
        out = redact_secrets(text)
        for leaked in (
            "11ABCDEFG0123456789abcdefghij",
            "yaml-style-secret-value",
            "ini-style-secret-value",
            "s3cretpw",
        ):
            assert leaked not in out, leaked
        assert "postgres://alice:[REDACTED]@db.example/app" in out
        assert "token: short" in out and "tokens: 1200" in out

    def test_a_bare_status_number_in_agent_text_is_not_the_breaker(self):
        from kiln_harness_tuner.dispatch.claude_cli import _classify_cli_error
        from kiln_harness_tuner.provider_errors import classify_provider_message

        text = "the probe returned 401 from the staging host; see line 402"
        assert _classify_cli_error(text) == "provider_error"
        # The job-error lane keeps reading the number: those bodies are
        # provider responses and nothing else.
        assert classify_provider_message("HTTP 402") == "quota_exhausted"
        assert classify_provider_message("HTTP 401") == "auth"

    async def test_quota_error_carries_the_sessions_usage(self):
        from kiln_harness_tuner.provider_errors import ProviderQuotaError

        payload = json.dumps(
            [
                {
                    "type": "result",
                    "is_error": True,
                    "result": "Claude AI usage limit reached|1757400000",
                    "session_id": "sess-q",
                    "total_cost_usd": 0.75,
                    "usage": {"input_tokens": 15, "output_tokens": 8},
                }
            ]
        )
        dispatcher, _ = make_dispatcher([ok_proc(payload)])
        with pytest.raises(ProviderQuotaError) as info:
            await dispatcher.batch_plan(BATCH_PLAN_INPUT)
        assert info.value.usage is not None and info.value.usage.cost_usd == 0.75
        [receipt] = (dispatcher._run_dir / "job_evidence").glob("*.json")
        evidence = json.loads(receipt.read_text())
        assert (evidence["status"], evidence["tokens"], evidence["failed_calls"]) == (
            "failed_infra",
            23,
            0,
        )

    async def test_a_stale_timed_out_entry_is_not_resumed_by_the_next_attempt(
        self, tmp_path
    ):
        from conftest import fix_item

        dispatcher, _ = make_wired_dispatcher(
            tmp_path, [DispatchTimeoutError("claude -p exceeded 1800s")]
        )
        # Debris from an earlier attempt of the same label.
        dispatcher._timed_out_sessions["create_experiment_rc-w1-1"] = "old-session"
        result = await dispatcher.create_experiment_rc(
            RcBuildInput(item=fix_item(), baseline=BASELINE)
        )
        assert result.status == "failed_infra"
        assert len(dispatcher._runner.calls) == 1  # no resume of "old-session"
        assert "--resume" not in dispatcher._runner.calls[0].argv


async def test_every_dispatch_leaves_a_step_record(tmp_path):
    # runs/<id>/steps/NNN-<label>.json carries the request the
    # agent was given and the result it returned — the viewer's step-through.
    dispatcher, _runner = make_wired_dispatcher(
        tmp_path,
        [
            ok_proc(
                cli_payload(
                    envelope_text(
                        {
                            "items": [],
                            "rejected_summary": "nothing",
                            "open_questions": [],
                        }
                    ),
                    session_id="s1",
                )
            )
        ],
    )
    write_transcript(tmp_path, "s1")
    result = await dispatcher.batch_plan(BATCH_PLAN_INPUT)
    assert result.status == "ok"
    (path,) = sorted((tmp_path / "run" / "steps").glob("*.json"))
    assert path.name == "001-batch_plan-loop.json"
    record = json.loads(path.read_text())
    assert record["agent"] == "batch_plan" and record["label"] == "batch_plan-loop"
    assert record["request"]["baseline"] == BATCH_PLAN_INPUT.baseline.model_dump()
    assert record["result"]["status"] == "ok"
    assert record["result"]["data"]["rejected_summary"] == "nothing"
    assert record["elapsed_secs"] >= 0


def glob_matches(pattern: str, path: Path) -> bool:
    """Whether a `claudeMdExcludes` pattern matches an absolute path, with
    the picomatch rules the patterns use: `**` matches across folders, `*`
    and `?` inside one folder name, and `[...]` is a class whose first
    character is always a member (so `[]]`, `[!]` and `[[]` are one
    literal character). Dot files match (`dot: true`)."""
    out = []
    i = 0
    while i < len(pattern):
        char = pattern[i]
        if pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif char == "*":
            out.append("[^/]*")
            i += 1
        elif char == "?":
            out.append("[^/]")
            i += 1
        elif char == "[":
            end = pattern.index("]", i + 2)
            members = pattern[i + 1 : end]
            out.append("[" + "".join(re.escape(m) for m in members) + "]")
            i = end + 1
        else:
            out.append(re.escape(char))
            i += 1
    return re.fullmatch("".join(out), str(path)) is not None


def excluded(excludes: list[str], path: Path) -> bool:
    return any(glob_matches(pattern, path) for pattern in excludes)


class TestTheUsersMemoryFiles:
    """`--setting-sources project` stops the user memory type only. Claude
    Code also loads the `CLAUDE.md` files and `.claude/rules` of every folder
    above the working folder as project memory, and the agents folder is
    under the home folder. The run's settings files name them in
    `claudeMdExcludes`. Each test matches the patterns against paths, as
    Claude Code does."""

    def _agents_dir(self, base: Path) -> Path:
        agents = base / ".kiln_ai" / "harness_tuner" / "agents" / "claude" / "1.0"
        agents.mkdir(parents=True)
        return agents

    def _assert_the_runs_own_files_load(self, excludes: list[str], agents: Path):
        for own in (
            agents / "CLAUDE.md",
            agents / "AGENTS.md",
            agents / ".claude" / "CLAUDE.md",
            agents / ".claude" / "rules" / "r.md",
            agents / ".claude" / "skills" / "kiln-harness-tuner-memory" / "SKILL.md",
            agents / ".agents" / "skills" / "kiln-harness-tuner-memory" / "SKILL.md",
        ):
            assert not excluded(excludes, own), own

    def test_the_users_claude_folder_is_excluded(self, agent_cli_homes):
        agents = self._agents_dir(agent_cli_homes)
        excludes = claude_md_excludes(agents)
        claude = agent_cli_homes / ".claude"
        for path in (
            claude / "CLAUDE.md",
            claude / "rules" / "r.md",
            claude / "rules" / "a" / "b.md",
            agent_cli_homes / "CLAUDE.md",
            agent_cli_homes / "CLAUDE.local.md",
            agent_cli_homes / ".kiln_ai" / "CLAUDE.md",
            agents.parent / ".claude" / "CLAUDE.md",
            agents.parent / ".claude" / "rules" / "r.md",
            Path("/CLAUDE.md"),
        ):
            assert excluded(excludes, path), path
        self._assert_the_runs_own_files_load(excludes, agents)

    def test_claude_config_dir_is_excluded_too(
        self, tmp_path, agent_cli_homes, monkeypatch
    ):
        moved = tmp_path / "claude-config"
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(moved))
        excludes = claude_md_excludes(self._agents_dir(agent_cli_homes))
        for config in (moved, agent_cli_homes / ".claude"):
            assert excluded(excludes, config / "CLAUDE.md")
            assert excluded(excludes, config / "rules" / "a" / "r.md")

    @pytest.mark.parametrize(
        ("name", "other"),
        [
            ("Drive (work)", "Drive work"),
            ("x{y,z}", "xy"),
            ("a@(b)", "ab"),
            ("a[c]", "ac"),
            ("a*b", "aXb"),
            ("q?r", "qXr"),
            ("e!(f)", "ef"),
            ("p+(q)|r", "pq"),
            ("br]ack", "br"),
        ],
    )
    def test_glob_characters_in_a_folder_name_match_as_they_are(
        self, tmp_path, agent_cli_homes, name, other
    ):
        """Claude Code reads `(`, `{`, `@(`, `[`, `*` and the others as glob
        syntax. Each is written in a bracket class, so the folder matches
        itself and nothing else."""
        folder = tmp_path / name
        agents = self._agents_dir(folder)
        excludes = claude_md_excludes(agents)
        for memory in (Path("CLAUDE.md"), Path(".claude") / "rules" / "r.md"):
            assert excluded(excludes, folder / memory), memory
            assert not excluded(excludes, tmp_path / other / memory), other
        self._assert_the_runs_own_files_load(excludes, agents)

    def test_a_linked_agents_folder_is_excluded_by_both_paths(
        self, tmp_path, agent_cli_homes
    ):
        agents = self._agents_dir(agent_cli_homes)
        link = tmp_path / "linked"
        link.symlink_to(agents.parent, target_is_directory=True)
        excludes = claude_md_excludes(link / agents.name)
        assert excluded(excludes, tmp_path / "CLAUDE.md")
        assert excluded(excludes, agent_cli_homes / ".kiln_ai" / "CLAUDE.md")
        assert len(excludes) == len(set(excludes))
        self._assert_the_runs_own_files_load(excludes, link / agents.name)
        self._assert_the_runs_own_files_load(excludes, agents.resolve())
