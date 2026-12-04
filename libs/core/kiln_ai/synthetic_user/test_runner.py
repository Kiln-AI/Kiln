"""Unit tests for run_cases_batch.

`adapter_for_task` is monkeypatched to return a fake adapter whose
`.invoke` is an AsyncMock; `SyntheticUserDriver` is replaced with a
patched class returning a mocked instance whose `respond()` yields
canned strings. Tests collect the event stream into a list and inspect
ordering / per-case bookkeeping.
"""

import asyncio
import contextlib
import json
import logging
import re
from typing import Any
from unittest.mock import AsyncMock, Mock

import litellm
import pytest

from kiln_ai.adapters.errors import KilnRunError, format_error_message
from kiln_ai.datamodel.datamodel_enums import (
    ModelProviderName,
    StructuredOutputMode,
)
from kiln_ai.datamodel.openenv import OpenEnvEpisode, OpenEnvReset, OpenEnvServer
from kiln_ai.datamodel.project import Project
from kiln_ai.datamodel.run_config import KilnAgentRunConfigProperties, ToolsRunConfig
from kiln_ai.datamodel.task import Task
from kiln_ai.datamodel.task_run import TaskRun
from kiln_ai.datamodel.tool_id import build_openenv_tool_id
from kiln_ai.datamodel.usage import Usage
from kiln_ai.openenv.session_manager import (
    OpenEnvRejectedError,
    OpenEnvSessionManager,
    OpenEnvTransientError,
)
from kiln_ai.openenv.testing import serve_in_thread
from kiln_ai.run_context import get_episode
from kiln_ai.synthetic_user import runner as runner_mod
from kiln_ai.synthetic_user.case import SyntheticUserCase
from kiln_ai.synthetic_user.driver import SyntheticUserDriver
from kiln_ai.synthetic_user.models import (
    EARLY_STOP_SENTINEL,
    TAG_SU_ENDED_CONVERSATION,
    SyntheticUserDriverConfig,
)
from kiln_ai.synthetic_user.runner import (
    NUM_CASES_MAX,
    BatchCompletedEvent,
    BatchEvent,
    BatchStartedEvent,
    CaseCompletedEvent,
    CaseFailedEvent,
    TurnCompletedEvent,
    run_cases_batch,
)
from kiln_ai.utils.git_sync_protocols import default_save_context

# ───────────────────────── helpers / fixtures ─────────────────────────


def _case(idx: int = 0) -> SyntheticUserCase:
    return SyntheticUserCase(
        seed_prompt=f"seed-{idx}",
        synthetic_user_info=(
            f"<persona>persona-{idx}</persona>"
            f"<goal>goal-{idx}</goal>"
            f"<behavior_guidance>guidance-{idx}</behavior_guidance>"
        ),
    )


def _su_driver_config() -> SyntheticUserDriverConfig:
    return SyntheticUserDriverConfig(
        model_name="claude_4_5_haiku",
        model_provider_name=ModelProviderName.openrouter,
    )


def _target_run_config() -> KilnAgentRunConfigProperties:
    return KilnAgentRunConfigProperties(
        model_name="gpt_5_5",
        model_provider_name=ModelProviderName.openrouter,
        prompt_id="simple_prompt_builder",
        structured_output_mode=StructuredOutputMode.default,
        tools_config=ToolsRunConfig(tools=[]),
    )


def _fake_run(run_id: str | None, cost: float = 0.0) -> Mock:
    """Stand-in for a driven TaskRun. drive_case reads `.trace`; runner
    reads `.id` + `.cumulative_usage.cost`; `_tag_leaf` writes `.tags` and
    the chain write calls `.save_to_file()`.
    """
    run = Mock(spec=TaskRun)
    run.id = run_id
    run.trace = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "u"},
        {"role": "assistant", "content": f"a-{run_id}"},
    ]
    run.cumulative_usage = Mock(cost=cost)
    run.tags = []
    run.save_to_file = Mock()
    # Cleanup deletes only runs still on disk.
    run.path = Mock()
    run.path.exists.return_value = True
    return run


def _patch_adapter_for_task(
    monkeypatch: pytest.MonkeyPatch, invoke_side_effect: Any
) -> AsyncMock:
    """Make `adapter_for_task` return an adapter whose .invoke yields the
    given side_effect (list of TaskRuns or a callable).
    """
    adapter = Mock()
    adapter.invoke = AsyncMock(side_effect=invoke_side_effect)
    monkeypatch.setattr(
        runner_mod,
        "adapter_for_task",
        lambda task, run_config, base_adapter_config=None: adapter,
    )
    return adapter.invoke


def _patch_su_driver(
    monkeypatch: pytest.MonkeyPatch, replies_per_case: dict[int, list[str]] | list[str]
) -> None:
    """Replace SyntheticUserDriver with a stub that returns canned strings.

    Pass a list to give every case the same reply schedule; pass a dict
    keyed by case_index for per-case schedules.
    """
    call_counter = {"i": 0}

    def _ctor(info, config, grounded=False):
        idx = call_counter["i"]
        call_counter["i"] += 1
        replies = (
            replies_per_case[idx]
            if isinstance(replies_per_case, dict)
            else list(replies_per_case)
        )
        instance = Mock(spec=SyntheticUserDriver)
        # respond() returns (message, Usage | None). Tests that don't care about
        # the driver's spend hand back None — the shape a provider that reported
        # nothing produces, which the runner totals as zero.
        instance.respond = AsyncMock(side_effect=[(r, None) for r in replies])
        return instance

    monkeypatch.setattr(runner_mod, "SyntheticUserDriver", _ctor)


def _patch_su_driver_factory(monkeypatch: pytest.MonkeyPatch, factory: Any) -> None:
    """For when tests need full control (e.g., raise on construction)."""
    monkeypatch.setattr(runner_mod, "SyntheticUserDriver", factory)


@pytest.fixture
def fake_task() -> Mock:
    return Mock(spec=Task)


async def _collect(gen) -> list[BatchEvent]:
    out: list[BatchEvent] = []
    async for ev in gen:
        out.append(ev)
    return out


# ───────────────────────── input validation ─────────────────────────


def test_num_cases_max_is_pinned() -> None:
    """Callers mirror this cap in their own bounds, so a change here is a
    contract change for all of them — not a local tweak."""
    assert NUM_CASES_MAX == 200


@pytest.mark.asyncio
async def test_empty_cases_raises(fake_task: Mock) -> None:
    with pytest.raises(ValueError, match="cases cannot be empty"):
        async for _ in run_cases_batch(
            cases=[],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
        ):
            pass


@pytest.mark.asyncio
async def test_invalid_turns_raises(fake_task: Mock) -> None:
    with pytest.raises(ValueError, match="turns must be >= 1"):
        async for _ in run_cases_batch(
            cases=[_case()],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=0,
        ):
            pass


@pytest.mark.asyncio
async def test_invalid_concurrency_raises(fake_task: Mock) -> None:
    with pytest.raises(ValueError, match="concurrency must be >= 1"):
        async for _ in run_cases_batch(
            cases=[_case()],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            concurrency=0,
        ):
            pass


# ───────────────────────── happy path ─────────────────────────


@pytest.mark.asyncio
async def test_three_cases_produce_full_event_stream(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    cases = [_case(0), _case(1), _case(2)]
    _patch_adapter_for_task(
        monkeypatch,
        [
            _fake_run("r0", cost=0.01),
            _fake_run("r1", cost=0.02),
            _fake_run("r2", cost=0.04),
        ],
    )
    _patch_su_driver(monkeypatch, replies_per_case=["u-next"])

    events = await _collect(
        run_cases_batch(
            cases=cases,
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=1,
            concurrency=4,
            batch_tag="testbatch",
        )
    )

    assert isinstance(events[0], BatchStartedEvent)
    assert events[0].batch_tag == "testbatch"
    assert events[0].num_cases == 3

    assert isinstance(events[-1], BatchCompletedEvent)
    assert events[-1].successful == 3
    assert events[-1].failed == 0
    assert events[-1].batch_tag == "testbatch"
    assert events[-1].total_cost == pytest.approx(0.07)

    turn_events = [e for e in events if isinstance(e, TurnCompletedEvent)]
    case_done = [e for e in events if isinstance(e, CaseCompletedEvent)]
    assert len(turn_events) == 3
    assert len(case_done) == 3
    assert {e.case_index for e in case_done} == {0, 1, 2}
    for ev in case_done:
        assert ev.total_turns == 1


@pytest.mark.asyncio
async def test_total_cost_sums_target_and_su_driver_spend(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CaseCompletedEvent.total_cost = leaf.cumulative_usage.cost + sum of
    SU driver's per-turn cost across the case. BatchCompletedEvent.total_cost
    sums those across successful cases. Locks in the honest-totals contract.
    """
    leaf_a = _fake_run("a-leaf", cost=0.10)
    leaf_b = _fake_run("b-leaf", cost=0.05)
    _patch_adapter_for_task(
        monkeypatch,
        [_fake_run("a-1"), leaf_a, _fake_run("b-1"), leaf_b],
    )

    # At turns=2 each case makes ONE SU call (none after the final turn),
    # at $0.01 → $0.01 SU per case.
    def _ctor(info, config, grounded=False):
        instance = Mock(spec=SyntheticUserDriver)
        instance.respond = AsyncMock(side_effect=[("u2", Usage(cost=0.01))])
        return instance

    monkeypatch.setattr(runner_mod, "SyntheticUserDriver", _ctor)

    events = await _collect(
        run_cases_batch(
            cases=[_case(0), _case(1)],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=2,
            concurrency=1,
        )
    )

    case_a, case_b = (e for e in events if isinstance(e, CaseCompletedEvent))
    assert case_a.total_cost == pytest.approx(0.10 + 0.01)
    assert case_b.total_cost == pytest.approx(0.05 + 0.01)

    batch = next(e for e in events if isinstance(e, BatchCompletedEvent))
    assert batch.total_cost == pytest.approx(0.15 + 0.02)


@pytest.mark.asyncio
async def test_turn_completed_event_carries_su_message_and_trace(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_adapter_for_task(
        monkeypatch, [_fake_run("r0", cost=0.01), _fake_run("r1", cost=0.02)]
    )
    _patch_su_driver(monkeypatch, replies_per_case=["the SU's reply"])

    events = await _collect(
        run_cases_batch(
            cases=[_case()],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=2,
        )
    )

    turns = [e for e in events if isinstance(e, TurnCompletedEvent)]
    assert turns[0].su_next_message == "the SU's reply"
    assert turns[0].cumulative_cost == pytest.approx(0.01)
    # Trace is whatever the fake run carried.
    assert any(m.get("role") == "assistant" for m in turns[0].trace)
    # The final turn has no SU reply — nothing would consume it.
    assert turns[1].su_next_message is None


@pytest.mark.asyncio
async def test_leaf_is_tagged_with_synthetic_user_case_and_batch_tag(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    leaf = _fake_run("leaf")
    _patch_adapter_for_task(monkeypatch, [leaf])
    _patch_su_driver(monkeypatch, replies_per_case=["x"])

    await _collect(
        run_cases_batch(
            cases=[_case()],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=1,
            batch_tag="abc123",
        )
    )

    assert "synthetic_user_case" in leaf.tags
    assert "synthetic_user_batch:abc123" in leaf.tags
    leaf.save_to_file.assert_called_once()


@pytest.mark.asyncio
async def test_leaf_is_tagged_when_the_su_ends_the_conversation_early(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch, caplog
) -> None:
    """The tag is the only durable record that this conversation is short because
    the synthetic user finished, not because the drive broke.
    """
    leaf = _fake_run("leaf")
    _patch_adapter_for_task(monkeypatch, [leaf])
    _patch_su_driver(monkeypatch, replies_per_case=[EARLY_STOP_SENTINEL])

    with caplog.at_level(logging.WARNING, logger="kiln_ai.synthetic_user.runner"):
        events = await _collect(
            run_cases_batch(
                cases=[_case()],
                target_task=fake_task,
                target_run_config=_target_run_config(),
                su_driver_config=_su_driver_config(),
                turns=3,
                batch_tag="abc123",
            )
        )

    completed = next(e for e in events if isinstance(e, CaseCompletedEvent))
    assert completed.total_turns == 1
    assert TAG_SU_ENDED_CONVERSATION in leaf.tags
    # Ending on the very first turn leaves a single-turn conversation under a
    # multi-turn batch. It is kept, but it is worth a line in the log.
    assert any(
        "ended on its first turn" in record.getMessage() for record in caplog.records
    )


@pytest.mark.asyncio
async def test_a_full_length_drive_is_not_tagged_as_ended_by_the_su(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch, caplog
) -> None:
    """A conversation that used its whole turn ceiling must not carry the tag, or
    the tag would say nothing about any conversation."""
    runs = [_fake_run("r1"), _fake_run("leaf")]
    _patch_adapter_for_task(monkeypatch, runs)
    _patch_su_driver(monkeypatch, replies_per_case=["keep going"])

    with caplog.at_level(logging.WARNING, logger="kiln_ai.synthetic_user.runner"):
        await _collect(
            run_cases_batch(
                cases=[_case()],
                target_task=fake_task,
                target_run_config=_target_run_config(),
                su_driver_config=_su_driver_config(),
                turns=2,
                batch_tag="abc123",
            )
        )

    assert TAG_SU_ENDED_CONVERSATION not in runs[-1].tags
    assert caplog.records == []


@pytest.mark.asyncio
async def test_leaf_tagging_is_idempotent_on_pre_tagged_leaf(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Re-tagging a leaf that already has the runner's tags + an unrelated
    user tag preserves the user tag and dedupes the runner's tags. The
    spec calls this out as the property that makes re-runs safe.
    """
    leaf = _fake_run("leaf")
    leaf.tags = [
        "synthetic_user_case",
        "synthetic_user_batch:abc123",
        "user_kept_this",
    ]
    _patch_adapter_for_task(monkeypatch, [leaf])
    _patch_su_driver(monkeypatch, replies_per_case=["x"])

    await _collect(
        run_cases_batch(
            cases=[_case()],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=1,
            batch_tag="abc123",
        )
    )

    assert leaf.tags.count("synthetic_user_case") == 1
    assert leaf.tags.count("synthetic_user_batch:abc123") == 1
    assert "user_kept_this" in leaf.tags
    assert leaf.tags == sorted(leaf.tags)


@pytest.mark.asyncio
async def test_auto_generates_batch_tag_when_not_provided(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_adapter_for_task(monkeypatch, [_fake_run("r")])
    _patch_su_driver(monkeypatch, replies_per_case=["x"])

    events = await _collect(
        run_cases_batch(
            cases=[_case()],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=1,
        )
    )

    # Couple the assertion to the public contract — the auto-generated
    # tag must satisfy the batch_tag input regex `[A-Za-z0-9_-]{1,64}` so
    # it can be passed back as `batch_tag` on a subsequent run. Avoids
    # restating the implementation (uuid4().hex[:12]), which would lock
    # us in to a specific length/charset just because that's what we picked.
    started = next(e for e in events if isinstance(e, BatchStartedEvent))
    assert re.fullmatch(r"[A-Za-z0-9_-]{1,64}", started.batch_tag) is not None


@pytest.mark.asyncio
async def test_skills_preloaded_once_and_injected_into_every_adapter(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Skills load once per batch and reach each case's adapter via
    AdapterConfig — the adapter raises on skill tools without them.
    """
    sentinel_skills = {"skill_1": Mock()}
    load_calls: list[Any] = []

    def _fake_load(task, run_config):
        load_calls.append((task, run_config))
        return sentinel_skills

    monkeypatch.setattr(runner_mod, "load_skills_for_task", _fake_load)

    adapter = Mock()
    adapter.invoke = AsyncMock(side_effect=[_fake_run("r0"), _fake_run("r1")])
    adapter_configs: list[Any] = []

    def _fake_adapter_for_task(task, run_config, base_adapter_config=None):
        adapter_configs.append(base_adapter_config)
        return adapter

    monkeypatch.setattr(runner_mod, "adapter_for_task", _fake_adapter_for_task)
    _patch_su_driver(monkeypatch, replies_per_case=["x"])

    run_config = _target_run_config()
    await _collect(
        run_cases_batch(
            cases=[_case(0), _case(1)],
            target_task=fake_task,
            target_run_config=run_config,
            su_driver_config=_su_driver_config(),
            turns=1,
            task_run_config_id="rc-42",
        )
    )

    assert load_calls == [(fake_task, run_config)]
    assert len(adapter_configs) == 2
    assert all(cfg.skills is sentinel_skills for cfg in adapter_configs)
    # The saved config's id rides through to each adapter so persisted runs
    # attribute back to it, matching a manual run of that config.
    assert all(cfg.task_run_config_id == "rc-42" for cfg in adapter_configs)


@pytest.mark.asyncio
async def test_chain_is_written_root_first_in_one_save_context(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The adapter never saves. The finished chain is saved root first in one
    save block."""
    # The adapter clears the id of a run it did not save.
    runs = [_fake_run(None), _fake_run(None)]
    adapter = Mock()
    adapter.invoke = AsyncMock(side_effect=runs)
    adapter_configs: list[Any] = []

    def _fake_adapter_for_task(task, run_config, base_adapter_config=None):
        adapter_configs.append(base_adapter_config)
        return adapter

    monkeypatch.setattr(runner_mod, "adapter_for_task", _fake_adapter_for_task)
    _patch_su_driver(monkeypatch, replies_per_case=["x"])
    log: list[str] = []
    for run in runs:
        run.save_to_file = Mock(
            side_effect=lambda r=run: log.append(f"save {r.id} {sorted(r.tags)}")
        )

    @contextlib.asynccontextmanager
    async def recording_ctx():
        log.append("enter")
        yield
        log.append("exit")

    events = await _collect(
        run_cases_batch(
            cases=[_case()],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=2,
            save_context=recording_ctx,
        )
    )

    assert [cfg.allow_saving for cfg in adapter_configs] == [False]
    root_id, leaf_id = runs[0].id, runs[1].id
    assert root_id and leaf_id and root_id != leaf_id
    assert adapter.invoke.call_args_list[1].kwargs["parent_task_run"] is runs[0]
    batch_tag = next(e for e in events if isinstance(e, BatchStartedEvent)).batch_tag
    leaf_tags = sorted(["synthetic_user_case", f"synthetic_user_batch:{batch_tag}"])
    assert log == ["enter", f"save {root_id} []", f"save {leaf_id} {leaf_tags}", "exit"]
    completed = next(e for e in events if isinstance(e, CaseCompletedEvent))
    assert completed.chain_run_ids == [root_id, leaf_id]
    assert completed.leaf_run_id == leaf_id


# ───────────────────────── per-case failure isolation ─────────────────────────


@pytest.mark.asyncio
async def test_malformed_blob_surfaces_as_case_failed(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The runner parses each case's blob at its wire boundary — a bad
    blob fails that case alone; the others run normally.
    """

    def _ctor(info, config, grounded=False):
        instance = Mock(spec=SyntheticUserDriver)
        instance.respond = AsyncMock(return_value=("ok", None))
        return instance

    _patch_su_driver_factory(monkeypatch, _ctor)
    _patch_adapter_for_task(monkeypatch, [_fake_run("r0"), _fake_run("r2")])

    bad_case = SyntheticUserCase(
        seed_prompt="seed-1", synthetic_user_info="no tags here at all"
    )
    events = await _collect(
        run_cases_batch(
            cases=[_case(0), bad_case, _case(2)],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=1,
            concurrency=1,  # serialize so cases run in order
        )
    )

    case_done = [e for e in events if isinstance(e, CaseCompletedEvent)]
    case_failed = [e for e in events if isinstance(e, CaseFailedEvent)]
    assert {e.case_index for e in case_done} == {0, 2}
    assert {e.case_index for e in case_failed} == {1}
    assert case_failed[0].error_code == "bad_synthetic_user_info"
    # No model call failed: the persona never parsed.
    assert case_failed[0].role is None
    assert case_failed[0].http_status is None


@pytest.mark.asyncio
async def test_target_invoke_failure_surfaces_as_case_failed(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If adapter.invoke raises, the case is marked failed — but other
    in-flight cases keep running.
    """
    _patch_adapter_for_task(monkeypatch, RuntimeError("kaboom"))
    _patch_su_driver(monkeypatch, replies_per_case=["x"])

    events = await _collect(
        run_cases_batch(
            cases=[_case()],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=1,
        )
    )

    failed = next(e for e in events if isinstance(e, CaseFailedEvent))
    assert failed.error_code == "unexpected_error"
    assert "RuntimeError" in failed.message
    assert "kaboom" in failed.message


@pytest.mark.asyncio
async def test_terminal_provider_error_names_its_class_on_the_event(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A provider error the shared classifier calls permanent carries its
    exception class on the event, so failures can be counted by kind without
    parsing the message."""
    _patch_adapter_for_task(
        monkeypatch,
        litellm.BadRequestError(
            message="max_tokens too large for this model",
            model="gpt_5_5",
            llm_provider="openrouter",
        ),
    )
    _patch_su_driver(monkeypatch, replies_per_case=["x"])

    events = await _collect(
        run_cases_batch(
            cases=[_case()],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=1,
        )
    )

    failed = next(e for e in events if isinstance(e, CaseFailedEvent))
    assert failed.error_code == "unexpected_error"
    assert failed.error_type == "BadRequestError"
    assert failed.role == "agent"
    assert failed.http_status == 400
    assert failed.finish_reason is None


@pytest.mark.asyncio
async def test_su_failure_names_the_synthetic_user_and_times_every_call(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failing SU call is attributed to the synthetic user, and the batch's
    call hook sees every agent and SU call, the failed one included."""

    def _ctor(info, config, grounded=False):
        instance = Mock(spec=SyntheticUserDriver)
        instance.respond = AsyncMock(side_effect=ValueError("su exploded"))
        return instance

    _patch_su_driver_factory(monkeypatch, _ctor)
    _patch_adapter_for_task(monkeypatch, [_fake_run("r0")])
    calls: list[tuple[str, bool]] = []

    def on_call(*, role: str, duration_ms: int, failed: bool) -> None:
        calls.append((role, failed))

    events = await _collect(
        run_cases_batch(
            cases=[_case()],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=2,
            on_call=on_call,
        )
    )

    failed = next(e for e in events if isinstance(e, CaseFailedEvent))
    assert failed.role == "synthetic_user"
    assert failed.error_type == "ValueError"
    # The SU was given the agent's returned conversation.
    assert failed.input_chars == len(json.dumps(_fake_run("r0").trace))
    assert calls == [("agent", False), ("synthetic_user", True)]


@pytest.mark.asyncio
async def test_failed_role_and_size_describe_the_last_attempt(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first attempt dies on a retryable SU error; the second on the
    agent's first call. The event describes the second attempt only."""
    monkeypatch.setattr(runner_mod, "DRIVE_RETRY_DELAY_SECONDS", 0)

    def _ctor(info, config, grounded=False):
        instance = Mock(spec=SyntheticUserDriver)
        instance.respond = AsyncMock(
            side_effect=litellm.RateLimitError(
                message="slow down", model="m", llm_provider="openrouter"
            )
        )
        return instance

    _patch_su_driver_factory(monkeypatch, _ctor)
    _patch_adapter_for_task(
        monkeypatch,
        [
            _fake_run("r0"),
            litellm.BadRequestError(message="bad", model="m", llm_provider="x"),
        ],
    )

    events = await _collect(
        run_cases_batch(
            cases=[_case()],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=2,
        )
    )

    failed = next(e for e in events if isinstance(e, CaseFailedEvent))
    assert failed.role == "agent"
    assert failed.http_status == 400
    # The opening message alone: no conversation before the first call.
    assert failed.input_chars == len("seed-0")


@pytest.mark.asyncio
async def test_an_openenv_error_inside_a_turn_has_no_role(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_adapter_for_task(monkeypatch, OpenEnvRejectedError("server said no"))
    _patch_su_driver(monkeypatch, replies_per_case=["x"])

    events = await _collect(
        run_cases_batch(
            cases=[_case()],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=1,
        )
    )

    failed = next(e for e in events if isinstance(e, CaseFailedEvent))
    assert failed.error_type == "OpenEnvRejectedError"
    assert failed.role is None
    assert failed.input_chars is None


@pytest.mark.asyncio
@pytest.mark.parametrize("rolled_back", [False, True])
async def test_chain_write_failure_fails_the_case_and_removes_what_it_wrote(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch, rolled_back: bool
) -> None:
    """A failed chain write fails the case and deletes the turns it saved,
    unless the save context already rolled them back."""
    root = _fake_run("root")
    root.path.exists.return_value = not rolled_back
    bad_leaf = _fake_run("bad-leaf")
    bad_leaf.save_to_file = Mock(side_effect=OSError("disk full"))
    _patch_adapter_for_task(monkeypatch, [root, bad_leaf])
    _patch_su_driver(monkeypatch, replies_per_case=["x"])

    events = await _collect(
        run_cases_batch(
            cases=[_case()],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=2,
        )
    )

    failed = next(e for e in events if isinstance(e, CaseFailedEvent))
    assert failed.error_code == "unexpected_error"
    assert "disk full" in failed.message
    assert root.delete.call_count == (0 if rolled_back else 1)
    bad_leaf.delete.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("fails_in", ["target", "synthetic_user"])
async def test_mid_drive_failure_writes_nothing(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch, fails_in: str
) -> None:
    """A case that dies mid-drive saves and deletes nothing."""
    run_one = _fake_run("turn-1")
    run_two = _fake_run("turn-2")
    if fails_in == "target":
        _patch_adapter_for_task(monkeypatch, [run_one, RuntimeError("kaboom")])
        _patch_su_driver(monkeypatch, replies_per_case=["x", "y"])
    else:
        _patch_adapter_for_task(monkeypatch, [run_one, run_two])

        def _ctor(info, config, grounded=False):
            instance = Mock(spec=SyntheticUserDriver)
            instance.respond = AsyncMock(
                side_effect=[("u2", None), ValueError("su blew up")]
            )
            return instance

        monkeypatch.setattr(runner_mod, "SyntheticUserDriver", _ctor)

    events = await _collect(
        run_cases_batch(
            cases=[_case()],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=3,
        )
    )

    failed = next(e for e in events if isinstance(e, CaseFailedEvent))
    assert failed.error_code == "unexpected_error"
    for run in (run_one, run_two):
        run.save_to_file.assert_not_called()
        run.delete.assert_not_called()


# ───────────────────────── retry behavior ─────────────────────────


@pytest.mark.asyncio
async def test_transient_error_retries_and_succeeds(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A drive failing with a transient (classifier-approved) error is
    re-attempted by the job runner and can still complete — no case_failed."""
    monkeypatch.setattr(runner_mod, "DRIVE_RETRY_DELAY_SECONDS", 0)
    monkeypatch.setattr(
        runner_mod, "is_retryable_error", lambda e: isinstance(e, RuntimeError)
    )
    run = _fake_run("r-retry")
    invoke = _patch_adapter_for_task(monkeypatch, [RuntimeError("flaky 502"), run])
    _patch_su_driver(monkeypatch, replies_per_case=["x"])

    events = await _collect(
        run_cases_batch(
            cases=[_case()],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=1,
        )
    )

    assert not [e for e in events if isinstance(e, CaseFailedEvent)]
    completed = next(e for e in events if isinstance(e, CaseCompletedEvent))
    assert completed.case_index == 0
    assert invoke.call_count == 2
    batch = next(e for e in events if isinstance(e, BatchCompletedEvent))
    assert batch.successful == 1
    assert batch.failed == 0


@pytest.mark.asyncio
async def test_transient_error_exhausts_retries_then_fails_once(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Retries exhausted → exactly ONE case_failed (never one per attempt),
    with the underlying error in the message and named on the event.

    Runs a real transient provider error through the shared classifier, wrapped
    the way the model adapter delivers it: both the KilnRunError wrapper and
    the retryable wrapper hide the original, so message and error_type must
    name the innermost provider error."""
    monkeypatch.setattr(runner_mod, "DRIVE_RETRY_DELAY_SECONDS", 0)

    def _raise_as_the_adapter_does(*args: Any, **kwargs: Any) -> None:
        original = litellm.RateLimitError(
            message="upstream rate limit",
            model="gpt_5_5",
            llm_provider="openrouter",
        )
        raise KilnRunError(
            message=format_error_message(original),
            partial_trace=None,
            original=original,
        ) from original

    invoke = _patch_adapter_for_task(monkeypatch, _raise_as_the_adapter_does)
    _patch_su_driver(monkeypatch, replies_per_case=["x"])

    events = await _collect(
        run_cases_batch(
            cases=[_case()],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=1,
        )
    )

    failed = [e for e in events if isinstance(e, CaseFailedEvent)]
    assert len(failed) == 1
    assert failed[0].error_code == "unexpected_error"
    assert "upstream rate limit" in failed[0].message
    assert failed[0].error_type == "RateLimitError"
    assert failed[0].role == "agent"
    assert failed[0].http_status == 429
    # One invoke per attempt at turns=1: the first try plus the retries.
    assert invoke.call_count == 1 + runner_mod.DRIVE_MAX_RETRIES


@pytest.mark.asyncio
async def test_each_failed_attempt_writes_nothing_and_restarts_turns(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Failed attempts write nothing, and turn numbers restart at 1 per
    attempt."""
    monkeypatch.setattr(runner_mod, "DRIVE_RETRY_DELAY_SECONDS", 0)
    monkeypatch.setattr(
        runner_mod, "is_retryable_error", lambda e: isinstance(e, RuntimeError)
    )
    runs = [_fake_run(f"turn1-attempt{i}") for i in range(3)]
    _patch_adapter_for_task(
        monkeypatch,
        [
            runs[0],
            RuntimeError("flaky"),
            runs[1],
            RuntimeError("flaky"),
            runs[2],
            RuntimeError("flaky"),
        ],
    )
    _patch_su_driver(monkeypatch, replies_per_case=["x", "y"])

    events = await _collect(
        run_cases_batch(
            cases=[_case()],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=2,
        )
    )

    assert len([e for e in events if isinstance(e, CaseFailedEvent)]) == 1
    for run in runs:
        run.save_to_file.assert_not_called()
        run.delete.assert_not_called()
    turn_indexes = [e.turn_index for e in events if isinstance(e, TurnCompletedEvent)]
    assert turn_indexes == [1, 1, 1]


@pytest.mark.asyncio
async def test_retried_case_batch_total_includes_both_attempts_costs(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A retried case's discarded first attempt still billed the provider.
    total_cost stays per-conversation; discarded_attempts_cost carries the
    discarded attempt's spend; the batch total covers both."""
    monkeypatch.setattr(runner_mod, "DRIVE_RETRY_DELAY_SECONDS", 0)
    monkeypatch.setattr(
        runner_mod, "is_retryable_error", lambda e: isinstance(e, RuntimeError)
    )
    # Attempt 1: turn 1 is driven ($0.03 target), turn 2 dies transiently.
    # Attempt 2: full chain; leaf's cumulative target cost $0.08.
    _patch_adapter_for_task(
        monkeypatch,
        [
            _fake_run("a1-t1", cost=0.03),
            RuntimeError("flaky 502"),
            _fake_run("a2-t1", cost=0.03),
            _fake_run("a2-leaf", cost=0.08),
        ],
    )

    # One SU call per attempt (turns=2), at $0.01.
    def _ctor(info, config, grounded=False):
        instance = Mock(spec=SyntheticUserDriver)
        instance.respond = AsyncMock(side_effect=[("u2", Usage(cost=0.01))])
        return instance

    monkeypatch.setattr(runner_mod, "SyntheticUserDriver", _ctor)

    events = await _collect(
        run_cases_batch(
            cases=[_case()],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=2,
        )
    )

    completed = next(e for e in events if isinstance(e, CaseCompletedEvent))
    # Surviving conversation: leaf target $0.08 + SU $0.01.
    assert completed.total_cost == pytest.approx(0.09)
    # Attempt 1's real spend: driven turn $0.03 + SU $0.01.
    assert completed.discarded_attempts_cost == pytest.approx(0.04)
    batch = next(e for e in events if isinstance(e, BatchCompletedEvent))
    assert batch.total_cost == pytest.approx(0.13)


@pytest.mark.asyncio
async def test_dead_case_failed_event_reports_all_attempts_spend(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A case that exhausts retries billed on every attempt — case_failed
    carries the summed spend and the batch total includes it, even though
    nothing survives on disk."""
    monkeypatch.setattr(runner_mod, "DRIVE_RETRY_DELAY_SECONDS", 0)
    monkeypatch.setattr(
        runner_mod, "is_retryable_error", lambda e: isinstance(e, RuntimeError)
    )
    runs = [_fake_run(f"t1-a{i}", cost=0.02) for i in range(3)]
    _patch_adapter_for_task(
        monkeypatch,
        [
            runs[0],
            RuntimeError("flaky"),
            runs[1],
            RuntimeError("flaky"),
            runs[2],
            RuntimeError("flaky"),
        ],
    )

    def _ctor(info, config, grounded=False):
        instance = Mock(spec=SyntheticUserDriver)
        instance.respond = AsyncMock(side_effect=[("u2", Usage(cost=0.01))])
        return instance

    monkeypatch.setattr(runner_mod, "SyntheticUserDriver", _ctor)

    events = await _collect(
        run_cases_batch(
            cases=[_case()],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=2,
        )
    )

    failed = next(e for e in events if isinstance(e, CaseFailedEvent))
    # Three attempts, each $0.02 target + $0.01 SU before dying.
    assert failed.total_cost == pytest.approx(3 * 0.03)
    batch = next(e for e in events if isinstance(e, BatchCompletedEvent))
    assert batch.successful == 0
    assert batch.total_cost == pytest.approx(3 * 0.03)


# ───────────────────────── concurrency ─────────────────────────


@pytest.mark.asyncio
async def test_concurrency_semaphore_caps_in_flight_cases(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With concurrency=2 and 5 cases, max-in-flight should be exactly 2."""
    in_flight = 0
    max_seen = 0
    fan_out_event = asyncio.Event()
    lock = asyncio.Lock()

    async def slow_invoke(**_kwargs: Any) -> Mock:
        nonlocal in_flight, max_seen
        async with lock:
            in_flight += 1
            max_seen = max(max_seen, in_flight)
            if in_flight >= 2:
                fan_out_event.set()
        # Block until fan-out has been observed to actually happen.
        try:
            await asyncio.wait_for(fan_out_event.wait(), timeout=1.0)
        except asyncio.TimeoutError:
            pass
        async with lock:
            in_flight -= 1
        return _fake_run("r")

    _patch_adapter_for_task(monkeypatch, slow_invoke)
    _patch_su_driver(monkeypatch, replies_per_case=["x"])

    await _collect(
        run_cases_batch(
            cases=[_case(i) for i in range(5)],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=1,
            concurrency=2,
        )
    )

    # Exactly 2 — not <=2 — so a regression that serialized everything
    # wouldn't pass vacuously.
    assert max_seen == 2


# ───────────────────────── input_source attribution ─────────────────────


@pytest.mark.asyncio
async def test_root_input_source_carries_decomposed_case_context(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """First adapter.invoke call gets an input_source with the decomposed
    SU case context (persona/goal/behavior_guidance/seed_prompt) rather
    than the opaque blob. Lets dataset readers inspect attribution
    without re-parsing.
    """
    captured: list[dict[str, Any]] = []

    async def _capture(**kwargs: Any) -> Mock:
        captured.append(kwargs)
        return _fake_run(f"r-{len(captured)}")

    _patch_adapter_for_task(monkeypatch, _capture)
    _patch_su_driver(monkeypatch, replies_per_case=["x"])

    case = _case(0)
    await _collect(
        run_cases_batch(
            cases=[case],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=1,
            batch_tag="rb1",
        )
    )

    root_invoke = captured[0]
    props = root_invoke["input_source"].properties
    assert props["adapter_name"] == "kiln_synthetic_user_runner"
    assert props["model_name"] == "claude_4_5_haiku"
    assert props["model_provider"] == "openrouter"
    assert props["batch_tag"] == "rb1"
    assert props["turn_index"] == 1
    # Decomposed — no opaque blob persisted.
    assert "synthetic_user_info" not in props
    assert props["persona"] == "persona-0"
    assert props["goal"] == "goal-0"
    assert props["behavior_guidance"] == "guidance-0"
    assert props["seed_prompt"] == case.seed_prompt


@pytest.mark.asyncio
async def test_root_input_source_omits_behavior_guidance_when_absent(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`behavior_guidance` is the only optional SU info field — when the
    blob omits the tag (or has empty content), the property must be
    absent rather than empty-stringed. The DataSource validator rejects
    empty strings, so the filter in `_build_input_source` would otherwise
    save us here, but we want the wire shape predictable either way.
    """
    captured: list[dict[str, Any]] = []

    async def _capture(**kwargs: Any) -> Mock:
        captured.append(kwargs)
        return _fake_run(f"r-{len(captured)}")

    _patch_adapter_for_task(monkeypatch, _capture)
    _patch_su_driver(monkeypatch, replies_per_case=["x"])

    case_no_guidance = SyntheticUserCase(
        seed_prompt="hello",
        synthetic_user_info="<persona>p</persona><goal>g</goal>",
    )
    await _collect(
        run_cases_batch(
            cases=[case_no_guidance],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=1,
        )
    )

    props = captured[0]["input_source"].properties
    assert props["persona"] == "p"
    assert props["goal"] == "g"
    assert "behavior_guidance" not in props


@pytest.mark.asyncio
async def test_non_root_input_source_is_slim(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Second turn's input_source carries only batch_tag + turn_index;
    the case context lives on the root.
    """
    captured: list[dict[str, Any]] = []

    async def _capture(**kwargs: Any) -> Mock:
        captured.append(kwargs)
        return _fake_run(f"r-{len(captured)}")

    _patch_adapter_for_task(monkeypatch, _capture)
    _patch_su_driver(monkeypatch, replies_per_case=["u2", "u3"])

    await _collect(
        run_cases_batch(
            cases=[_case()],
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=2,
            batch_tag="rb2",
        )
    )

    assert len(captured) == 2
    second_props = captured[1]["input_source"].properties
    assert "synthetic_user_info" not in second_props
    assert "seed_prompt" not in second_props
    assert second_props["batch_tag"] == "rb2"
    assert second_props["turn_index"] == 2


# ───────────────────────── consumer cancellation ─────────────────────────


@pytest.mark.asyncio
async def test_consumer_cancellation_cancels_in_flight_case_tasks(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If the consumer breaks off mid-stream, the closer cancels in-flight
    case tasks rather than letting them run to completion writing to a
    dead queue.
    """
    case_started = asyncio.Event()
    case_can_proceed = asyncio.Event()
    saw_cancel = {"cancelled": False}

    async def _slow_invoke(**_kwargs: Any) -> Mock:
        case_started.set()
        try:
            await case_can_proceed.wait()
        except asyncio.CancelledError:
            saw_cancel["cancelled"] = True
            raise
        return _fake_run("r")

    _patch_adapter_for_task(monkeypatch, _slow_invoke)
    _patch_su_driver(monkeypatch, replies_per_case=["x"])

    gen = run_cases_batch(
        cases=[_case()],
        target_task=fake_task,
        target_run_config=_target_run_config(),
        su_driver_config=_su_driver_config(),
        turns=1,
    )

    # Drain BatchStartedEvent, then break.
    started = await gen.__anext__()
    assert isinstance(started, BatchStartedEvent)

    # Wait until the case task is actually running.
    await asyncio.wait_for(case_started.wait(), timeout=1.0)

    # Close the generator — simulates consumer disconnect. This should
    # cancel the in-flight case task via the finally block.
    await gen.aclose()

    # Give the cancellation a beat to propagate.
    await asyncio.sleep(0)

    assert saw_cancel["cancelled"] is True


@pytest.mark.asyncio
async def test_cancelled_case_writes_nothing_and_reraises(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Stopping a batch cancels in-flight cases mid-drive; a cancelled case
    writes nothing AND re-raises the CancelledError — swallowing it would
    break cooperative teardown."""
    run_one = _fake_run("turn-1")
    reached_turn_two = asyncio.Event()
    calls = {"n": 0}

    async def invoke(**_kwargs: Any) -> Mock:
        calls["n"] += 1
        if calls["n"] == 1:
            return run_one
        reached_turn_two.set()
        await asyncio.Event().wait()
        raise AssertionError("unreachable")

    _patch_adapter_for_task(monkeypatch, invoke)
    _patch_su_driver(monkeypatch, replies_per_case=["x"])

    queue: asyncio.Queue = asyncio.Queue()
    task = asyncio.create_task(
        runner_mod._drive_one_case_and_emit(
            case_index=0,
            case=_case(),
            target_task=fake_task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=2,
            batch_tag="tb",
            queue=queue,
            save_ctx=default_save_context,
            skills={},
            task_run_config_id=None,
            failed_attempt_spend={},
            failed_calls={},
            openenv_targets=runner_mod._OpenEnvTargets(
                fake_task, _target_run_config(), Mock()
            ),
            on_call=None,
        )
    )
    await asyncio.wait_for(reached_turn_two.wait(), timeout=1.0)
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task
    run_one.save_to_file.assert_not_called()
    run_one.delete.assert_not_called()


@pytest.mark.asyncio
async def test_consumer_disconnect_mid_case_writes_nothing(
    fake_task: Mock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End-to-end teardown: closing the batch generator mid-case cancels the
    case before its chain write, so nothing lands on disk."""
    run_one = _fake_run("turn-1")
    reached_turn_two = asyncio.Event()
    calls = {"n": 0}

    async def invoke(**_kwargs: Any) -> Mock:
        calls["n"] += 1
        if calls["n"] == 1:
            return run_one
        reached_turn_two.set()
        await asyncio.Event().wait()
        raise AssertionError("unreachable")

    _patch_adapter_for_task(monkeypatch, invoke)
    _patch_su_driver(monkeypatch, replies_per_case=["x"])

    gen = run_cases_batch(
        cases=[_case()],
        target_task=fake_task,
        target_run_config=_target_run_config(),
        su_driver_config=_su_driver_config(),
        turns=2,
    )
    started = await gen.__anext__()
    assert isinstance(started, BatchStartedEvent)
    await asyncio.wait_for(reached_turn_two.wait(), timeout=1.0)

    # Simulates the consumer disconnect / stop button.
    await gen.aclose()

    run_one.save_to_file.assert_not_called()
    run_one.delete.assert_not_called()


# ───────────────────────── grounded cases in an OpenEnv episode ─────────────────────────


@pytest.fixture
def openenv_project(tmp_path):
    project = Project(name="proj", path=tmp_path / "proj" / "project.kiln")
    project.path.parent.mkdir(parents=True)
    project.save_to_file()
    task = Task(name="task", instruction="keep notes", parent=project)
    task.save_to_file()
    with serve_in_thread() as url:
        server = OpenEnvServer(name="Notes", parent=project, url=url)
        server.save_to_file()
        yield task, server


@pytest.fixture
async def session_manager():
    session_manager = OpenEnvSessionManager()
    try:
        yield session_manager
    finally:
        await session_manager.shutdown()


def _grounded_case(openenv_server_id: str) -> SyntheticUserCase:
    return _case(0).model_copy(
        update={
            "openenv_reset": OpenEnvReset(
                openenv_server_id=openenv_server_id,
                reset_kwargs={"fixture_id": "f1"},
            ),
            "judge_guidance": "## Starting point\nAn empty notebook.",
        }
    )


def _openenv_run_config(openenv_server_id: str) -> KilnAgentRunConfigProperties:
    """A run config whose tools reach `openenv_server_id`."""
    return _target_run_config().model_copy(
        update={
            "tools_config": ToolsRunConfig(
                tools=[build_openenv_tool_id(openenv_server_id, "append_note")]
            )
        }
    )


def _patch_episode_adapter(
    monkeypatch: pytest.MonkeyPatch,
    session_manager: OpenEnvSessionManager,
    fail_on_turn: int | None = None,
) -> tuple[list[Any], list[str | None]]:
    """An adapter that writes each turn's input as a note in the bound episode, as an
    OpenEnv tool call would. Returns the adapter configs built and, per turn, the bound
    episode's id (None when no episode is bound)."""
    adapter_configs: list[Any] = []
    episode_ids: list[str | None] = []

    async def invoke(*, input: str, **_kwargs: Any) -> Mock:
        bound = get_episode()
        episode_ids.append(bound.episode.episode_id if bound else None)
        if fail_on_turn == len(episode_ids):
            raise ValueError("model failed")
        if bound is not None:
            await session_manager.call_tool(
                bound.episode, "append_note", {"note": input}
            )
        run = _fake_run(None)
        run.openenv_episode = None
        return run

    def _fake_adapter_for_task(task, run_config, base_adapter_config=None):
        adapter_configs.append(base_adapter_config)
        adapter = Mock()
        adapter.invoke = AsyncMock(side_effect=invoke)
        return adapter

    monkeypatch.setattr(runner_mod, "adapter_for_task", _fake_adapter_for_task)
    return adapter_configs, episode_ids


@pytest.mark.asyncio
async def test_grounded_case_drives_every_turn_in_one_episode(
    openenv_project, session_manager, monkeypatch: pytest.MonkeyPatch
) -> None:
    task, server = openenv_project
    adapter_configs, episode_ids = _patch_episode_adapter(monkeypatch, session_manager)
    grounded_flags: list[bool] = []

    def _ctor(info, config, grounded=False):
        grounded_flags.append(grounded)
        instance = Mock(spec=SyntheticUserDriver)
        instance.respond = AsyncMock(return_value=("second message", None))
        return instance

    _patch_su_driver_factory(monkeypatch, _ctor)

    events = await _collect(
        run_cases_batch(
            cases=[_grounded_case(str(server.id))],
            target_task=task,
            target_run_config=_openenv_run_config(str(server.id)),
            su_driver_config=_su_driver_config(),
            turns=2,
            openenv_session_manager=session_manager,
        )
    )

    completed = [e for e in events if isinstance(e, CaseCompletedEvent)]
    assert len(completed) == 1
    assert len(episode_ids) == 2
    assert episode_ids[0] is not None and episode_ids[0] == episode_ids[1]
    assert [cfg.open_openenv_session for cfg in adapter_configs] == [False]
    assert grounded_flags == [True]
    assert get_episode() is None
    assert session_manager._sessions == {}


@pytest.mark.asyncio
async def test_grounded_leaf_records_the_ended_episode(
    openenv_project, session_manager, monkeypatch: pytest.MonkeyPatch
) -> None:
    task, server = openenv_project
    _patch_episode_adapter(monkeypatch, session_manager)
    leaves: list[Any] = []
    real_tag_leaf = runner_mod._tag_leaf

    def _record_leaf(leaf, batch_tag, *, ended_by_su):
        leaves.append(leaf)
        real_tag_leaf(leaf, batch_tag, ended_by_su=ended_by_su)

    monkeypatch.setattr(runner_mod, "_tag_leaf", _record_leaf)
    _patch_su_driver(monkeypatch, replies_per_case=["second message"])

    events = await _collect(
        run_cases_batch(
            cases=[_grounded_case(str(server.id))],
            target_task=task,
            target_run_config=_openenv_run_config(str(server.id)),
            su_driver_config=_su_driver_config(),
            turns=2,
            openenv_session_manager=session_manager,
        )
    )

    (leaf,) = leaves
    episode = leaf.openenv_episode
    assert isinstance(episode, OpenEnvEpisode)
    assert episode.reset.reset_kwargs == {"fixture_id": "f1"}
    assert episode.final_state is not None
    assert episode.final_state["notes"] == ["seed-0", "second message"]
    leaf.save_to_file.assert_called_once()
    (completed,) = [e for e in events if isinstance(e, CaseCompletedEvent)]
    assert completed.openenv_episode is episode


@pytest.mark.asyncio
async def test_case_without_openenv_tools_opens_no_episode(
    openenv_project, session_manager, monkeypatch: pytest.MonkeyPatch
) -> None:
    task, _server = openenv_project
    adapter_configs, episode_ids = _patch_episode_adapter(monkeypatch, session_manager)
    grounded_flags: list[bool] = []

    def _ctor(info, config, grounded=False):
        grounded_flags.append(grounded)
        instance = Mock(spec=SyntheticUserDriver)
        instance.respond = AsyncMock(return_value=("x", None))
        return instance

    _patch_su_driver_factory(monkeypatch, _ctor)
    start_episode = AsyncMock(wraps=session_manager.start_episode)
    monkeypatch.setattr(session_manager, "start_episode", start_episode)

    events = await _collect(
        run_cases_batch(
            cases=[_case(0)],
            target_task=task,
            target_run_config=_target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=2,
            openenv_session_manager=session_manager,
        )
    )

    (completed,) = [e for e in events if isinstance(e, CaseCompletedEvent)]
    assert completed.openenv_episode is None
    assert episode_ids == [None, None]
    assert [cfg.open_openenv_session for cfg in adapter_configs] == [False]
    assert grounded_flags == [False]
    start_episode.assert_not_called()


@pytest.mark.asyncio
async def test_ungrounded_case_on_openenv_tools_drives_every_turn_in_one_episode(
    openenv_project, session_manager, monkeypatch: pytest.MonkeyPatch
) -> None:
    # An unsaved run has no id for the adapter to hold its session under, so
    # without the runner's episode the session would close after turn 1.
    task, server = openenv_project
    adapter_configs, episode_ids = _patch_episode_adapter(monkeypatch, session_manager)
    leaves: list[Any] = []
    real_tag_leaf = runner_mod._tag_leaf

    def _record_leaf(leaf, batch_tag, *, ended_by_su):
        leaves.append(leaf)
        real_tag_leaf(leaf, batch_tag, ended_by_su=ended_by_su)

    monkeypatch.setattr(runner_mod, "_tag_leaf", _record_leaf)
    _patch_su_driver(monkeypatch, replies_per_case=["second message"])

    events = await _collect(
        run_cases_batch(
            cases=[_case(0)],
            target_task=task,
            target_run_config=_openenv_run_config(str(server.id)),
            su_driver_config=_su_driver_config(),
            turns=2,
            openenv_session_manager=session_manager,
        )
    )

    (completed,) = [e for e in events if isinstance(e, CaseCompletedEvent)]
    assert len(episode_ids) == 2
    assert episode_ids[0] is not None and episode_ids[0] == episode_ids[1]
    assert [cfg.open_openenv_session for cfg in adapter_configs] == [False]
    (leaf,) = leaves
    episode = leaf.openenv_episode
    assert isinstance(episode, OpenEnvEpisode)
    assert episode.reset.reset_kwargs == {}
    assert episode.final_state is not None
    assert episode.final_state["notes"] == ["seed-0", "second message"]
    assert completed.openenv_episode is episode
    assert session_manager._sessions == {}


@pytest.mark.asyncio
async def test_unknown_openenv_server_fails_the_case(
    openenv_project, session_manager, monkeypatch: pytest.MonkeyPatch
) -> None:
    task, _server = openenv_project
    _, episode_ids = _patch_episode_adapter(monkeypatch, session_manager)
    _patch_su_driver(monkeypatch, replies_per_case=["x"])

    events = await _collect(
        run_cases_batch(
            cases=[_grounded_case("missing_server")],
            target_task=task,
            target_run_config=_openenv_run_config("missing_server"),
            su_driver_config=_su_driver_config(),
            turns=2,
            openenv_session_manager=session_manager,
        )
    )

    (failed,) = [e for e in events if isinstance(e, CaseFailedEvent)]
    assert failed.error_code == "openenv_server_not_found"
    assert "missing_server" in failed.message
    assert episode_ids == []


@pytest.mark.parametrize(
    "run_config_server_id, message",
    [
        ("other_server", "reach OpenEnv server other_server"),
        (None, "don't reach an OpenEnv server"),
    ],
)
@pytest.mark.asyncio
async def test_grounded_case_on_another_server_than_the_run_config_fails(
    openenv_project,
    session_manager,
    monkeypatch: pytest.MonkeyPatch,
    run_config_server_id: str | None,
    message: str,
) -> None:
    task, server = openenv_project
    _, episode_ids = _patch_episode_adapter(monkeypatch, session_manager)
    _patch_su_driver(monkeypatch, replies_per_case=["x"])
    start_episode = AsyncMock(wraps=session_manager.start_episode)
    monkeypatch.setattr(session_manager, "start_episode", start_episode)

    events = await _collect(
        run_cases_batch(
            cases=[_grounded_case(str(server.id))],
            target_task=task,
            target_run_config=_openenv_run_config(run_config_server_id)
            if run_config_server_id
            else _target_run_config(),
            su_driver_config=_su_driver_config(),
            turns=2,
            openenv_session_manager=session_manager,
        )
    )

    (failed,) = [e for e in events if isinstance(e, CaseFailedEvent)]
    assert failed.error_code == "openenv_server_mismatch"
    assert str(server.id) in failed.message
    assert message in failed.message
    assert episode_ids == []
    start_episode.assert_not_called()


@pytest.mark.asyncio
async def test_a_run_config_reaching_two_servers_fails_its_grounded_cases(
    openenv_project, session_manager, monkeypatch: pytest.MonkeyPatch
) -> None:
    task, server = openenv_project
    other = OpenEnvServer(name="other", parent=task.parent_project(), url=server.url)
    other.save_to_file()
    _, episode_ids = _patch_episode_adapter(monkeypatch, session_manager)
    _patch_su_driver(monkeypatch, replies_per_case=["x"])
    run_config = _target_run_config().model_copy(
        update={
            "tools_config": ToolsRunConfig(
                tools=[
                    build_openenv_tool_id(str(server.id), "append_note"),
                    build_openenv_tool_id(str(other.id), "append_note"),
                ]
            )
        }
    )

    events = await _collect(
        run_cases_batch(
            cases=[_grounded_case(str(server.id))],
            target_task=task,
            target_run_config=run_config,
            su_driver_config=_su_driver_config(),
            turns=2,
            openenv_session_manager=session_manager,
        )
    )

    (failed,) = [e for e in events if isinstance(e, CaseFailedEvent)]
    assert failed.error_code == "openenv_reach"
    assert "more than one" in failed.message
    assert episode_ids == []


@pytest.mark.asyncio
async def test_run_config_server_is_worked_out_once_per_batch(
    openenv_project, session_manager, monkeypatch: pytest.MonkeyPatch
) -> None:
    task, server = openenv_project
    _patch_episode_adapter(monkeypatch, session_manager)
    _patch_su_driver(monkeypatch, replies_per_case=[])
    reach = Mock(wraps=runner_mod.single_openenv_server_id)
    monkeypatch.setattr(runner_mod, "single_openenv_server_id", reach)

    events = await _collect(
        run_cases_batch(
            cases=[_grounded_case(str(server.id)), _case(1), _case(2)],
            target_task=task,
            target_run_config=_openenv_run_config(str(server.id)),
            su_driver_config=_su_driver_config(),
            turns=1,
            openenv_session_manager=session_manager,
        )
    )

    assert len([e for e in events if isinstance(e, CaseCompletedEvent)]) == 3
    reach.assert_called_once()


@pytest.mark.asyncio
async def test_failed_drive_releases_the_episode(
    openenv_project, session_manager, monkeypatch: pytest.MonkeyPatch
) -> None:
    task, server = openenv_project
    _, episode_ids = _patch_episode_adapter(
        monkeypatch, session_manager, fail_on_turn=2
    )
    _patch_su_driver(monkeypatch, replies_per_case=["x"])

    events = await _collect(
        run_cases_batch(
            cases=[_grounded_case(str(server.id))],
            target_task=task,
            target_run_config=_openenv_run_config(str(server.id)),
            su_driver_config=_su_driver_config(),
            turns=2,
            openenv_session_manager=session_manager,
        )
    )

    (failed,) = [e for e in events if isinstance(e, CaseFailedEvent)]
    assert failed.error_code == "unexpected_error"
    assert len(episode_ids) == 2
    assert session_manager._sessions == {}


@pytest.mark.asyncio
async def test_transient_openenv_error_retries_the_case_in_a_fresh_episode(
    openenv_project, session_manager, monkeypatch: pytest.MonkeyPatch
) -> None:
    task, server = openenv_project
    episode_ids: list[str] = []

    async def invoke(**_kwargs: Any) -> Mock:
        bound = get_episode()
        assert bound is not None
        episode_ids.append(bound.episode.episode_id)
        if len(episode_ids) == 1:
            raise OpenEnvTransientError("connection dropped")
        run = _fake_run(None)
        run.openenv_episode = None
        return run

    _patch_adapter_for_task(monkeypatch, invoke)
    monkeypatch.setattr(runner_mod, "DRIVE_RETRY_DELAY_SECONDS", 0.0)
    _patch_su_driver(monkeypatch, replies_per_case=[])

    events = await _collect(
        run_cases_batch(
            cases=[_grounded_case(str(server.id))],
            target_task=task,
            target_run_config=_openenv_run_config(str(server.id)),
            su_driver_config=_su_driver_config(),
            turns=1,
            openenv_session_manager=session_manager,
        )
    )

    assert any(isinstance(e, CaseCompletedEvent) for e in events)
    assert len(episode_ids) == 2 and episode_ids[0] != episode_ids[1]
    assert session_manager._sessions == {}


@pytest.mark.asyncio
async def test_grounded_case_without_a_final_state_is_never_saved(
    openenv_project, session_manager, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A session gone before its state was read leaves no end state for the judge:
    the case is retried in a fresh episode, and fails once retries run out."""
    task, server = openenv_project
    _, episode_ids = _patch_episode_adapter(monkeypatch, session_manager)
    _patch_su_driver_factory(
        monkeypatch,
        lambda info, config, grounded=False: Mock(spec=SyntheticUserDriver),
    )
    monkeypatch.setattr(runner_mod, "DRIVE_RETRY_DELAY_SECONDS", 0.0)
    leaves: list[Any] = []
    monkeypatch.setattr(
        runner_mod,
        "_tag_leaf",
        lambda leaf, batch_tag, *, ended_by_su: leaves.append(leaf),
    )

    async def end_without_state(episode: OpenEnvEpisode) -> OpenEnvEpisode:
        await session_manager.release(episode)
        return episode

    monkeypatch.setattr(session_manager, "end_episode", end_without_state)

    events = await _collect(
        run_cases_batch(
            cases=[_grounded_case(str(server.id))],
            target_task=task,
            target_run_config=_openenv_run_config(str(server.id)),
            su_driver_config=_su_driver_config(),
            turns=1,
            openenv_session_manager=session_manager,
        )
    )

    (failed,) = [e for e in events if isinstance(e, CaseFailedEvent)]
    assert failed.error_type == "OpenEnvTransientError"
    assert "ended without a final state" in failed.message
    assert len(set(episode_ids)) == 1 + runner_mod.DRIVE_MAX_RETRIES
    for leaf in leaves:
        leaf.save_to_file.assert_not_called()
    assert session_manager._sessions == {}
