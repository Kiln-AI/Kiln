"""Sub-agents: other Kiln tasks that the subject task calls as tools.

A sub-agent is a Kiln task in the subject task's project. A tool server of
the type `kiln_task` pins that task and ONE of its run configs, and a run
config of the subject task attaches the server as the tool
`kiln_task::<tool_server_id>`. Each call of the tool is one new run of the
sub-agent's task: one turn, with no state from an earlier call.

This module is the one reader of that structure. The gateway and the loop's
own code both use it, so they agree on what a sub-agent is:

- `read_sub_agent`, `read_sub_agent_tree`: the sub-agents a run config
  attaches, each with its task and the run config its tool pins, and the
  sub-agents of those. The model policy and the integrity checks read the
  sub-agent's model and its text from here.
- `sub_agent_calls`: the calls of sub-agent tools that a task run's trace
  shows. This is the evidence that the lever was applied.
- `read_sub_agent_reach`: the tools by which a run of one run config can
  call a sub-agent: each attached `kiln_task::` tool, and each attached
  code tool whose allowlist reaches one.
- `latency_measured`, `cost_measured`: whether a run's latency and cost
  are those of the whole request. The tests of the guard, per run.
- `read_sub_agent_usage`: what one task run shows of its sub-agents' usage,
  for information.

**Cost.** Before Kiln-AI/Kiln#2077, the `usage` of a task run sums the
model calls of that run only. The sub-agent's run is a task run of the
sub-agent's task, with its own `usage`, and the tool message of the
parent's trace names it (`kiln_task_tool_data`:
`<project>:::<tool id>:::<task id>:::<run id>`). Kiln saves that run only
when it saves the parent's run: the run endpoint does, an eval job does
not, and the run id is then `None`. With that Kiln change, a run's `usage`
holds the tokens and the cost of each sub-agent call, in an eval job too,
and the tool message carries a `usage` key. The same Kiln change puts a
`usage` key on two more tool messages, with no `kiln_task_tool_data`: the
error message of a failed sub-agent call that spent before it failed, and
the message of a code tool whose code called a sub-agent. A sub-agent call
that fails before it spends, and every failed call on an earlier Kiln,
leaves no mark but the call itself. The tuner reads cost from the same
place as before and never adds a sub-agent's usage itself. It trusts the
cost of a run only when each tool message that answers a call of a
sub-agent, or of a code tool that can call one, records a numeric cost.

**Latency.** `usage.subject_elapsed_ms` includes time spent executing tools
and sub-agents. On records carrying only provider latency, a tool call
leaves the subject's elapsed time unknown.

A run config with a drive whose latency or cost is not measured has no
value of that metric, on any item: no comparison of it gives a verdict.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
from typing import Any

from kiln_harness_tuner.kiln import KilnAPIError, KilnError
from kiln_harness_tuner.restrictions import CODE_TOOL_PREFIX as CODE_TOOL
from kiln_harness_tuner.restrictions import ToolLock

Call = Callable[..., Awaitable[Any]]

KILN_TASK_TOOL_PREFIX = "kiln_task::"
TOOL_DATA_KEY = "kiln_task_tool_data"
TOOL_DATA_SEPARATOR = ":::"
# The prompts of a called task whose text uses no stored run: a saved
# prompt, a run config's frozen prompt, a fine-tune's prompt, and the
# generators that use only the task's own fields. Every other generator
# (few-shot, multi-shot, repairs) builds its text from the task's stored
# runs, which the loop does not split: one made while a held-out item was
# driven would show there. Such a prompt is named, never rendered.
RUN_FREE_PROMPT_PREFIXES = ("id::", "task_run_config::", "fine_tune_prompt::")
RUN_FREE_PROMPT_GENERATORS = frozenset(
    {"simple_prompt_builder", "simple_chain_of_thought_prompt_builder"}
)
# The run's registry of created records (`gateway_created.jsonl`, written
# by the gateway): the kinds of what `create_sub_agent` made. Each key
# carries its kind as a prefix, so no key is ever taken for the id of a
# train record. The row of a run config or a tool names its task.
CREATED_FILE = "gateway_created.jsonl"
SUB_AGENT_TASK_KIND = "sub_agent_task"
SUB_AGENT_RUN_CONFIG_KIND = "sub_agent_run_config"
SUB_AGENT_TOOL_KIND = "sub_agent_tool"


def prompt_reads_runs(prompt_id: Any) -> bool:
    """Does this prompt id name a generator that builds its text from the
    task's stored runs (few-shot, multi-shot, repairs)? A missing id is
    not one."""
    if not isinstance(prompt_id, str) or not prompt_id:
        return False
    return prompt_id not in RUN_FREE_PROMPT_GENERATORS and not prompt_id.startswith(
        RUN_FREE_PROMPT_PREFIXES
    )


# A sub-agent can attach a sub-agent of its own. The usage of nested runs
# is added down to this depth.
MAX_USAGE_DEPTH = 3
_LATENCY_KEY = "total_llm_latency_ms"
_USAGE_SUM_KEYS = (
    "cost",
    "total_llm_latency_ms",
    "input_tokens",
    "output_tokens",
    "total_tokens",
    "cached_tokens",
)


def tool_ids_of(props: Any) -> tuple[str, ...]:
    """Every tool id that run-config properties attach, in their order."""
    config = props.get("tools_config") if isinstance(props, Mapping) else None
    tools = config.get("tools") if isinstance(config, Mapping) else None
    return tuple(str(t) for t in tools or [])


def sub_agent_tool_ids(props: Any) -> tuple[str, ...]:
    """The `kiln_task::` tool ids that run-config properties attach."""
    return tuple(t for t in tool_ids_of(props) if t.startswith(KILN_TASK_TOOL_PREFIX))


@dataclass(frozen=True)
class SubAgent:
    """One sub-agent as a run config attaches it. `run_config`: the row of
    the run config that the tool pins, or None when the task has no such
    run config."""

    tool_id: str
    tool_name: str
    tool_description: str
    task_id: str
    run_config_id: str
    task: dict[str, Any]
    run_config: dict[str, Any] | None
    archived: bool = False

    @property
    def server_id(self) -> str:
        return self.tool_id.removeprefix(KILN_TASK_TOOL_PREFIX)

    @property
    def properties(self) -> dict[str, Any]:
        props = (self.run_config or {}).get("run_config_properties")
        return props if isinstance(props, dict) else {}

    @property
    def prompt_reads_runs(self) -> bool:
        """Is the prompt a generator that builds its text from the task's
        stored runs? A frozen prompt on the run config is never one."""
        if isinstance((self.run_config or {}).get("prompt"), dict):
            return False
        return prompt_reads_runs(self.properties.get("prompt_id"))

    @property
    def pair(self) -> tuple[str | None, str | None]:
        """The (provider, model) the sub-agent runs on."""
        provider = self.properties.get("model_provider_name")
        model = self.properties.get("model_name")
        return (
            provider if isinstance(provider, str) else None,
            model if isinstance(model, str) else None,
        )


def _rows(response: Any) -> list[dict[str, Any]]:
    if isinstance(response, dict) and isinstance(response.get("run_configs"), list):
        response = response["run_configs"]
    return [r for r in response or [] if isinstance(r, dict)]


async def read_sub_agent(
    call: Call, project_id: str, tool_id: str, *, with_task: bool = True
) -> SubAgent | None:
    """The sub-agent behind a `kiln_task::` tool id (or a bare tool server
    id), or None when the server is not a Kiln task tool. Reads the saved
    tool server, the task's own record (unless `with_task` is False: a
    reader that needs only the run config) and its run configs: never the
    task's runs or evals. Raises `KilnError` when Kiln does not answer."""
    server_id = tool_id.removeprefix(KILN_TASK_TOOL_PREFIX)
    project = f"/api/projects/{project_id}"
    # `/config` reads the saved record only. The plain route also asks an
    # MCP server for its tools.
    server = await call("GET", f"{project}/tool_servers/{server_id}/config")
    server = server if isinstance(server, dict) else {}
    props = server.get("properties")
    props = props if isinstance(props, dict) else {}
    if server.get("type") != "kiln_task" or not props.get("task_id"):
        return None
    task_id = str(props["task_id"])
    base = f"{project}/tasks/{task_id}"
    task = await call("GET", base) if with_task else {}
    rc_id = str(props.get("run_config_id") or "")
    rows = _rows(await call("GET", f"{base}/run_configs"))
    return SubAgent(
        tool_id=f"{KILN_TASK_TOOL_PREFIX}{server_id}",
        tool_name=str(props.get("name") or server.get("name") or ""),
        tool_description=str(
            props.get("description") or server.get("description") or ""
        ),
        task_id=task_id,
        run_config_id=rc_id,
        task=task if isinstance(task, dict) else {},
        run_config=next((r for r in rows if str(r.get("id")) == rc_id), None),
        archived=props.get("is_archived") is True,
    )


async def read_sub_agent_tree(
    call: Call,
    project_id: str,
    props: Any,
    depth: int = MAX_USAGE_DEPTH,
    *,
    with_task: bool = True,
) -> dict[str, SubAgent | None]:
    """tool id -> the sub-agent, for each `kiln_task::` tool that run-config
    properties attach, and for each one that those sub-agents attach,
    `depth` levels down. None: the id names no Kiln task tool (Kiln answers
    404, or the server is of another kind). Raises any other `KilnError`."""
    found: dict[str, SubAgent | None] = {}
    for tool_id in dict.fromkeys(sub_agent_tool_ids(props)):
        if tool_id in found:
            continue
        try:
            sub = await read_sub_agent(call, project_id, tool_id, with_task=with_task)
        except KilnAPIError as exc:
            if exc.status_code != 404:
                raise
            sub = None
        found[tool_id] = sub
        if sub is not None and depth > 1:
            below = await read_sub_agent_tree(
                call, project_id, sub.properties, depth - 1, with_task=with_task
            )
            for key, value in below.items():
                found.setdefault(key, value)
    return found


# ---- the owner's tool lock ----


def verified_tool_ids(props: Any) -> tuple[str, ...]:
    if not isinstance(props, dict):
        raise ValueError("Could not verify saved run config properties.")
    if props.get("type") == "mcp":
        ref = props.get("tool_reference")
        if not isinstance(ref, dict) or not isinstance(ref.get("tool_id"), str):
            raise ValueError("Could not verify the pinned MCP tool.")
        return (ref["tool_id"],)
    config = props.get("tools_config")
    if config is None:
        return ()
    tools = config.get("tools") if isinstance(config, dict) else None
    if not isinstance(tools, list) or not all(
        isinstance(tool, str) and tool for tool in tools
    ):
        raise ValueError("Could not verify the saved tool IDs.")
    return tuple(tools)


async def reachable_tool_paths(
    call: Call, project_id: str, tools: Sequence[str], *, expand_agents: bool
) -> AsyncIterator[tuple[str, ...]]:
    paths = [(tool,) for tool in tools]
    seen: set[str] = set()
    while paths:
        path = paths.pop()
        tool = path[-1]
        if tool in seen:
            continue
        seen.add(tool)
        yield path
        if tool.startswith(CODE_TOOL):
            record_id = tool.removeprefix(CODE_TOOL)
            if not re.fullmatch(r"[A-Za-z0-9_-]+", record_id):
                raise ValueError("Invalid code-tool record ID.")
            row = await call(
                "GET", f"/api/projects/{project_id}/code_tools/{record_id}"
            )
            children = row.get("tool_allowlist") if isinstance(row, dict) else None
            if not isinstance(children, list) or not all(
                isinstance(c, str) for c in children
            ):
                raise ValueError(f"Could not verify the allowlist of {tool}")
        elif expand_agents and tool.startswith(KILN_TASK_TOOL_PREFIX):
            sub = await read_sub_agent(call, project_id, tool, with_task=False)
            if sub is None or sub.run_config is None or not sub.properties:
                raise ValueError(f"Could not verify the pinned run config of {tool}")
            children = verified_tool_ids(sub.properties)
        else:
            continue
        paths.extend((*path, child) for child in children)


async def project_tool_attachments(
    call: Call, project_id: str, subject_task_id: str, tool_prefix: str
) -> dict[str, list[str]]:
    """List the saved run configs reaching each tool of the requested type."""
    from kiln_harness_tuner.probes import run_config_rows

    project = f"/api/projects/{project_id}"
    tasks = await call("GET", f"{project}/tasks")
    if not isinstance(tasks, list) or not all(
        isinstance(task, dict)
        and isinstance(task.get("id"), str)
        and re.fullmatch(r"[A-Za-z0-9_-]+", task["id"])
        for task in tasks
    ):
        raise ValueError("Could not verify the project's task listing.")
    task_ids = {task["id"] for task in tasks}
    if subject_task_id not in task_ids:
        raise ValueError("The project's task listing is incomplete.")
    attached: dict[str, list[str]] = {}
    for task_id in sorted(task_ids):
        configs = run_config_rows(
            await call("GET", f"{project}/tasks/{task_id}/run_configs")
        )
        for row in configs:
            async for path in reachable_tool_paths(
                call,
                project_id,
                verified_tool_ids(row.get("run_config_properties")),
                expand_agents=True,
            ):
                tool_id = path[-1]
                if not tool_id.startswith(tool_prefix):
                    continue
                owners = attached.setdefault(tool_id, [])
                if row["id"] not in owners:
                    owners.append(row["id"])
    return attached


async def wrapped_tool_lock_refusal(
    call: Call, project_id: str, lock: ToolLock, tools: Sequence[str]
) -> str | None:
    """New wrappers and pinned agents must respect the owner's lock at every depth."""
    if not lock:
        return None
    new = [
        tool
        for tool in tools
        if tool not in lock.baseline_tools
        and tool.startswith((CODE_TOOL, KILN_TASK_TOOL_PREFIX))
    ]
    async for path in reachable_tool_paths(call, project_id, new, expand_agents=True):
        if len(path) > 1 and path[-1] in lock.locked:
            if path[0].startswith(KILN_TASK_TOOL_PREFIX):
                return f"the owner locked {path[-1]}: a sub-agent may not call it via {' -> '.join(path)}"
            return f"{' -> '.join(path)}: {lock.wraps([path[-1]])}"
    return None


# ---- what a run created ----


@dataclass(frozen=True)
class CreatedSubAgent:
    """One sub-agent task a run created, from the run's registry. A create
    that failed half-way leaves a task with no run config or no tool."""

    task_id: str
    run_config_id: str | None = None
    tool_id: str | None = None


def created_sub_agents(run_dir: Path) -> list[CreatedSubAgent]:
    """The sub-agents this run created, in the order of their tasks. Read
    from the run's registry: an unreadable file or line reads as nothing."""
    try:
        lines = (run_dir / CREATED_FILE).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    tasks: dict[str, dict[str, str]] = {}
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        kind, _, record_id = str(row.get("id") or "").partition(":")
        if kind != row.get("kind") or not record_id:
            continue
        if kind == SUB_AGENT_TASK_KIND:
            tasks.setdefault(record_id, {})
        elif kind in (SUB_AGENT_RUN_CONFIG_KIND, SUB_AGENT_TOOL_KIND):
            tasks.setdefault(str(row.get("eval_id") or ""), {})[kind] = record_id
    return [
        CreatedSubAgent(
            task_id=task_id,
            run_config_id=found.get(SUB_AGENT_RUN_CONFIG_KIND),
            tool_id=f"{KILN_TASK_TOOL_PREFIX}{found[SUB_AGENT_TOOL_KIND]}"
            if SUB_AGENT_TOOL_KIND in found
            else None,
        )
        for task_id, found in tasks.items()
        if task_id
    ]


# ---- the calls a task run made ----


@dataclass(frozen=True)
class SubAgentCall:
    """One call of a sub-agent tool in a trace. `run_id`: the sub-agent's
    task run, or None when Kiln did not save it. `usage`: the sub-agent's
    usage as Kiln wrote it on the tool message, or None. A Kiln that adds a
    sub-agent's tokens and cost to the calling run writes it there
    (Kiln-AI/Kiln#2077); an earlier Kiln writes nothing."""

    tool_id: str
    task_id: str
    run_id: str | None
    usage: Mapping[str, Any] | None = None
    # A call that the tool message answers with an error: Kiln wrote no
    # `kiln_task_tool_data`, and `task_id` is "".
    failed: bool = False


@dataclass(frozen=True)
class SubAgentReach:
    """The tools by which a run of one run config can call a sub-agent, by
    the function name that the model calls. `direct`: name -> the
    `kiln_task::` tool id. `via_code`: the names of the attached code tools
    whose allowlist reaches a `kiln_task::` tool, `MAX_USAGE_DEPTH` levels
    down. `known`: False when a Kiln task tool or a code tool of the run
    config could not be read; then any tool call may reach a sub-agent."""

    direct: Mapping[str, str] = field(default_factory=dict)
    via_code: frozenset[str] = frozenset()
    known: bool = True
    has_tools: bool = False

    @property
    def names(self) -> frozenset[str]:
        return frozenset(self.direct) | self.via_code

    @property
    def reaches(self) -> bool:
        """Can a run of this run config call a sub-agent?"""
        return bool(self.direct or self.via_code) or not self.known


NO_REACH = SubAgentReach()


async def read_sub_agent_reach(
    call: Call, project_id: str, props: Any, depth: int = MAX_USAGE_DEPTH
) -> SubAgentReach:
    """The tools of run-config properties that can call a sub-agent
    (`SubAgentReach`). Reads the saved tool server of each `kiln_task::`
    tool and the record of each code tool. A read that fails gives
    `known=False`: the guard then withholds, it never guesses."""
    direct: dict[str, str] = {}
    via_code: set[str] = set()
    known = True
    project = f"/api/projects/{project_id}"

    async def code_tool(tool_id: str) -> dict[str, Any]:
        row = await call("GET", f"{project}/code_tools/{tool_id[len(CODE_TOOL) :]}")
        return row if isinstance(row, dict) else {}

    async def code_reaches(allowlist: Any, left: int) -> bool:
        tools = [str(t) for t in allowlist] if isinstance(allowlist, list) else []
        if any(t.startswith(KILN_TASK_TOOL_PREFIX) for t in tools):
            return True
        if left <= 1:
            return False
        for tool_id in tools:
            if tool_id.startswith(CODE_TOOL):
                row = await code_tool(tool_id)
                if await code_reaches(row.get("tool_allowlist"), left - 1):
                    return True
        return False

    for tool_id in dict.fromkeys(tool_ids_of(props)):
        try:
            if tool_id.startswith(KILN_TASK_TOOL_PREFIX):
                sub = await read_sub_agent(call, project_id, tool_id, with_task=False)
                if sub is None or not sub.tool_name:
                    known = False
                else:
                    direct[sub.tool_name] = tool_id
            elif tool_id.startswith(CODE_TOOL):
                row = await code_tool(tool_id)
                name = row.get("tool_function_name")
                if not isinstance(name, str) or not name:
                    known = False
                elif await code_reaches(row.get("tool_allowlist"), depth):
                    via_code.add(name)
        except KilnError:
            known = False
    return SubAgentReach(direct, frozenset(via_code), known, bool(tool_ids_of(props)))


async def rc_reach(
    call: Call, project_id: str, task_id: str, rc_id: str
) -> SubAgentReach:
    """`read_sub_agent_reach` of a run config of the task, by its id. A run
    config that is not found, or a listing that fails, gives
    `known=False`."""
    try:
        rows = _rows(
            await call("GET", f"/api/projects/{project_id}/tasks/{task_id}/run_configs")
        )
    except KilnError:
        return SubAgentReach(known=False)
    row = next((r for r in rows if str(r.get("id")) == rc_id), None)
    if row is None:
        return SubAgentReach(known=False)
    return await read_sub_agent_reach(
        call, project_id, row.get("run_config_properties")
    )


def _trace_of(run: Mapping[str, Any]) -> list[Any] | None:
    """The run's trace, or a stored eval-run row's (`task_run_trace`, a
    list or its JSON text). None when there is none."""
    trace = run.get("trace") or run.get("task_run_trace")
    if isinstance(trace, str):
        try:
            trace = json.loads(trace)
        except ValueError:
            return None
    return trace if isinstance(trace, list) else None


def _called(trace: list[Any]) -> dict[str, str]:
    """tool call id -> the function name that the model called."""
    names: dict[str, str] = {}
    for message in trace:
        if not isinstance(message, Mapping) or message.get("role") != "assistant":
            continue
        calls = message.get("tool_calls")
        for tool_call in calls if isinstance(calls, list) else []:
            if not isinstance(tool_call, Mapping):
                continue
            fn = tool_call.get("function")
            name = fn.get("name") if isinstance(fn, Mapping) else tool_call.get("name")
            if tool_call.get("id") is not None:
                names[str(tool_call["id"])] = str(name or "")
    return names


def calls_no_tool(run: Mapping[str, Any]) -> bool:
    """Does the run's trace show that it called no tool at all? Such a run
    called no sub-agent, whatever its run config attaches. False when the
    run has no trace."""
    trace = _trace_of(run)
    if trace is None:
        return False
    return not any(
        isinstance(m, Mapping)
        and (
            m.get("role") == "tool"
            or (m.get("role") == "assistant" and m.get("tool_calls"))
        )
        for m in trace
    )


def observed_usage_cost(usage: Any) -> float | None:
    value = usage.get("cost") if isinstance(usage, Mapping) else None
    return (
        float(value)
        if isinstance(value, (int, float))
        and not isinstance(value, bool)
        and value >= 0
        and math.isfinite(value)
        else None
    )


def _usage_of(message: Mapping[str, Any]) -> Mapping[str, Any] | None:
    usage = message.get("usage")
    return usage if isinstance(usage, Mapping) and usage else None


def sub_agent_calls(
    run: Mapping[str, Any], reach: SubAgentReach = NO_REACH
) -> list[SubAgentCall] | None:
    """The sub-agent calls in a task run's trace, in order. None when the
    run has no trace: then the calls are not known. A stored eval-run row
    is read too. The proof of a call is the parent's tool message: in an
    eval job no run of the sub-agent is saved. A tool message with
    `kiln_task_tool_data` is a call that answered. With `reach`, a tool
    message that answers a call of one of its `direct` names, with no such
    data, is a call that failed (`failed=True`)."""
    trace = _trace_of(run)
    if trace is None:
        return None
    called = _called(trace) if reach.direct else {}
    calls: list[SubAgentCall] = []
    for message in trace:
        if not isinstance(message, Mapping):
            continue
        data = message.get(TOOL_DATA_KEY)
        if not isinstance(data, str):
            name = called.get(str(message.get("tool_call_id")))
            if message.get("role") == "tool" and name in reach.direct:
                calls.append(
                    SubAgentCall(
                        reach.direct[name], "", None, _usage_of(message), failed=True
                    )
                )
            continue
        parts = data.split(TOOL_DATA_SEPARATOR)
        if len(parts) != 4:
            continue
        _project, tool_id, task_id, run_id = parts
        saved = run_id and run_id != "None"
        calls.append(
            SubAgentCall(
                tool_id, task_id, run_id if saved else None, _usage_of(message)
            )
        )
    return calls


def calls_by_tool(
    run: Mapping[str, Any], reach: SubAgentReach = NO_REACH
) -> dict[str, int] | None:
    """tool id -> how many times the run called that sub-agent, a failed
    call included when `reach` names the tool. None when the run has no
    trace."""
    calls = sub_agent_calls(run, reach)
    if calls is None:
        return None
    counts: dict[str, int] = {}
    for call in calls:
        counts[call.tool_id] = counts.get(call.tool_id, 0) + 1
    return counts


# ---- the cost and the latency of a run that calls a sub-agent ----

# What a number is called when it is withheld, and why. A run config with
# one such drive has no value of that metric, on any item.
LATENCY_NOT_MEASURED = "not measured: a drive may call a tool or sub-agent, and has no elapsed subject timing"


def calls_a_sub_agent(run: Mapping[str, Any], reach: SubAgentReach = NO_REACH) -> bool:
    """Does the run's trace (or the eval-run row's) show a sub-agent call,
    a failed one included when `reach` names the tool?"""
    return bool(sub_agent_calls(run, reach))


def latency_measured(run: Mapping[str, Any], reach: SubAgentReach) -> bool:
    """Provider-only timing is usable for a legacy run only when no tool ran."""
    usage = run.get("task_run_usage") or run.get("usage")
    if (
        isinstance(usage, Mapping)
        and isinstance(usage.get("subject_elapsed_ms"), (float, int))
        and usage["subject_elapsed_ms"] > 0
    ):
        return True
    if _trace_of(run) is not None:
        return calls_no_tool(run)
    return not reach.has_tools and not reach.reaches


def cost_measured(run: Mapping[str, Any], reach: SubAgentReach) -> bool:
    """Whether all delegated work has a verified price, including nested calls.

    Older tool messages may have a numeric subtotal even when a grandchild
    had no price. Budget accounting still uses that observed subtotal.
    """
    usage = run.get("task_run_usage") or run.get("usage")
    if isinstance(usage, Mapping) and usage.get("cost_complete") is False:
        return False
    if calls_no_tool(run):
        return True
    trace = _trace_of(run)
    if trace is None or not reach.known:
        return not reach.reaches
    names = reach.names
    called = _called(trace) if names else {}
    for message in trace:
        if not isinstance(message, Mapping) or message.get("role") != "tool":
            continue
        answers = isinstance(message.get(TOOL_DATA_KEY), str) or (
            names and called.get(str(message.get("tool_call_id")), "") in names
        )
        if answers:
            delegated = _usage_of(message)
            if (
                delegated is None
                or delegated.get("cost_complete") is not True
                or observed_usage_cost(delegated) is None
            ):
                return False
    return True


def not_measured_note(who: str, metrics: Sequence[str]) -> str:
    """Explain a missing request metric using only the arm and measurement category."""
    why = []
    if "latency" in metrics:
        why.append("lack elapsed timing for tool execution")
    if "cost" in metrics:
        why.append("lack complete sub-agent usage")
    return (
        f"{' and '.join(metrics)} not measured: the drives of {who} {' and '.join(why)}"
    )


@dataclass(frozen=True)
class SubAgentUsage:
    """What ONE task run shows of its sub-agents, for information. It is
    never added to the run's usage. `calls`: the sub-agent calls in the
    run. `unread`: the calls with no usage record (none on the tool
    message, and no saved run). `cost`, `usage`: the sum over the calls
    that have one. `latency_ms`: the sum of the latencies of the saved
    sub-agent runs. `in_run_usage`: the run's own usage already holds the
    tokens and the cost of every call (`cost_measured`)."""

    calls: int = 0
    unread: int = 0
    cost: float = 0.0
    latency_ms: float = 0.0
    usage: dict[str, Any] | None = None
    in_run_usage: bool = True
    elapsed_measured: bool = False

    @property
    def note(self) -> str:
        """One line for an agent, or "" when the run called no sub-agent."""
        if not self.calls:
            return ""
        if self.unread == self.calls:
            return (
                f"{self.calls} sub-agent call(s) have no usage record: an eval"
                " job saves no run for a sub-agent, and a failed call may have"
                " none. "
                + (
                    "Their tokens and cost are already in `usage`"
                    if self.in_run_usage
                    else "`usage` may leave them out"
                )
            )
        text = f"sub_agent_usage is the usage of the {self.calls} sub-agent call(s)"
        if self.unread:
            text += f"; {self.unread} of them have no usage record"
        text += (
            "; its tokens and cost are already in `usage`"
            if self.in_run_usage
            else "; it is not in `usage`"
        )
        if self.elapsed_measured:
            return text + ". Subject elapsed time includes the sub-agent call."
        return text + ". Provider-only latency omits the sub-agent call."


def lower_bound_note(metrics: Sequence[str]) -> str:
    """The line for a comparison whose reference calls a sub-agent: its
    numbers are lower bounds, so the comparison can only understate a
    gain. "" when there is none."""
    if not metrics:
        return ""
    return (
        f"the baseline's {' and '.join(metrics)} leave its sub-agent out: a"
        " lower bound, so a gain against it is a real gain"
    )


def usage_line(infos: Sequence[SubAgentUsage], drives: int) -> str:
    """One line for a candidate's record on what its timing drives show of
    its sub-agents: how many drives call one, which of latency and cost is
    measured, and the usage of the sub-agents' calls. "" when no drive
    calls a sub-agent."""
    if not infos:
        return ""
    head = f"{len(infos)} of {max(drives, len(infos))} drives call a sub-agent"
    counted = all(i.in_run_usage for i in infos)
    if all(i.elapsed_measured for i in infos):
        state = "elapsed time includes the sub-agent"
        state += ", cost includes the sub-agent" if counted else ", cost not measured"
    else:
        state = (
            "latency not measured, cost includes the sub-agent"
            if counted
            else "latency and cost not measured"
        )
    read = [i for i in infos if i.unread < i.calls]
    if not read:
        return f"{head}: {state} (the sub-agent's calls have no usage record)"
    own = f"the sub-agent's calls: median ${median(i.cost for i in read):.4f}"
    timed = [i.latency_ms for i in read if i.latency_ms > 0]
    if timed:
        own += f" and {median(timed):.0f} ms"
    return f"{head}: {state} ({own} per request)"


def _number(value: Any) -> float:
    return float(value) if isinstance(value, (int, float)) else 0.0


async def read_sub_agent_usage(
    call: Call,
    project_id: str,
    run: Mapping[str, Any],
    depth: int = MAX_USAGE_DEPTH,
    reach: SubAgentReach = NO_REACH,
    *,
    unreported_only: bool = False,
) -> SubAgentUsage:
    """What a task run shows of the sub-agents it called. The tokens and
    the cost of a call come from the tool message when Kiln wrote them
    there, else from the sub-agent's saved task run. The latency comes from
    the saved run only. Only the `usage` and the trace of a sub-agent's run
    are read. The latencies are summed: when the model calls two
    sub-agents in one turn, Kiln runs them at the same time, and the sum
    is then above the wall-clock time. With `reach` (the run config's), a
    failed call counts too, and `in_run_usage` is its `cost_measured`. A
    saved sub-agent run is read with no reach: its own failed calls are
    not seen."""
    calls = sub_agent_calls(run, reach) or []
    if unreported_only:
        calls = [entry for entry in calls if entry.usage is None]
    if not calls:
        return SubAgentUsage()
    total = unread = len(calls)
    summed: dict[str, Any] = {}
    latency = 0.0

    def add(part: Mapping[str, Any]) -> None:
        for key in _USAGE_SUM_KEYS:
            if key != _LATENCY_KEY and isinstance(part.get(key), (int, float)):
                summed[key] = summed.get(key, 0) + part[key]

    for sub_call in calls:
        sub_run: Any = None
        if sub_call.run_id is not None and depth > 0:
            path = (
                f"/api/projects/{project_id}/tasks/{sub_call.task_id}"
                f"/runs/{sub_call.run_id}"
            )
            try:
                sub_run = await call("GET", path)
            except KilnError:
                sub_run = None
        saved = sub_run.get("usage") if isinstance(sub_run, Mapping) else None
        saved = saved if isinstance(saved, Mapping) else None
        if saved is not None:
            latency += _number(saved.get(_LATENCY_KEY))
        if sub_call.usage is not None:
            # Kiln's own figure for the call: it holds the nested calls.
            unread -= 1
            add(sub_call.usage)
        elif isinstance(sub_run, Mapping) and saved is not None:
            unread -= 1
            add(saved)
            if depth > 0:
                # Only add calls omitted from the saved subtotal. A reported
                # legacy subtotal may already include priced grandchildren.
                nested = await read_sub_agent_usage(
                    call, project_id, sub_run, depth - 1, unreported_only=True
                )
                total += nested.calls
                unread += nested.unread
                latency += nested.latency_ms
                add(nested.usage or {})
    if latency:
        summed[_LATENCY_KEY] = latency
    return SubAgentUsage(
        calls=total,
        unread=unread,
        cost=_number(summed.get("cost")),
        latency_ms=latency,
        usage=summed or None,
        in_run_usage=cost_measured(run, reach),
        elapsed_measured=latency_measured(run, reach),
    )
