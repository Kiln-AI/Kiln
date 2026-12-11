from __future__ import annotations

import json
from typing import Any

import pytest
from build_workflow_fixtures import run_workflow, workflows
from native_helper_fixtures import BASE, PROJECT
from test_quarantine import TASK

from kiln_harness_tuner import native_levers as levers
from kiln_harness_tuner.kiln import KilnAPIError
from kiln_harness_tuner.model_policy import ModelPolicy

SUB_TASK = "424242700001"
SUB_RC = "424242700002"
SUB_SERVER = "424242700003"
SUB_TOOL = f"kiln_task::{SUB_SERVER}"
P = f"/api/projects/{PROJECT}"
SUB_PROPS = {
    "model_name": "gpt-test",
    "model_provider_name": "openai",
    "structured_output_mode": "json_schema",
}


def _sub_agent_routes(sent: dict[str, Any]) -> dict:
    """The three creates of `create_sub_agent`; `sent` gets each body."""

    def create(kind: str, record_id: str):
        def route(_query, body):
            sent[kind] = body
            return {"id": record_id, **body}

        return route

    return {
        ("POST", f"{P}/tasks"): create("task", SUB_TASK),
        ("POST", f"{P}/tasks/{SUB_TASK}/run_configs"): create("run_config", SUB_RC),
        ("POST", f"{P}/kiln_task_tool"): create("tool", SUB_SERVER),
        # The reads of the checks: Kiln's model list (the output mode), and
        # the code tool `c1` (whether it reaches Kiln's own state).
        ("GET", "/api/available_models"): [],
        ("GET", f"{P}/code_tools/c1"): {"id": "c1", "tool_allowlist": []},
    }


def _sub_agent_args(**overrides: Any) -> dict:
    return {
        "name": "Manifest reader",
        "tool_name": "read_manifest",
        "tool_description": "Read one manifest and return its counts.",
        "instruction": "You read a freight manifest and return its counts.",
        "run_config_properties": dict(SUB_PROPS),
        **overrides,
    }


OPENAI_ONLY = {"allow": [{"provider": "openai", "model": "*"}]}


class TestSubAgents:
    def test_a_sub_agent_is_a_task_a_run_config_and_a_tool(self, tmp_path):
        sent: dict[str, Any] = {}
        service, kiln = workflows(tmp_path, _sub_agent_routes(sent))
        out = run_workflow(
            service,
            "build_sub_agent",
            **_sub_agent_args(
                description="Reads manifests.",
                output_json_schema={
                    "type": "object",
                    "properties": {"pallets": {"type": "integer"}},
                },
                provenance={"origin": "agent", "notes": "why"},
            ),
        )

        assert out["tool_id"] == SUB_TOOL
        assert (out["task_id"], out["run_config_id"]) == (SUB_TASK, SUB_RC)
        assert (out["model_provider_name"], out["model_name"]) == ("openai", "gpt-test")
        # The task: single-turn, the instruction as its prompt, the schemas
        # as JSON text, and a description that says where it comes from.
        task = sent["task"]
        assert task["instruction"].startswith("You read a freight manifest")
        assert task["turn_mode"] == "single_turn"
        assert json.loads(task["output_json_schema"])["properties"] == {
            "pallets": {"type": "integer"}
        }
        assert "input_json_schema" not in task
        assert task["description"].startswith("Reads manifests.")
        assert f"Sub-agent of task {TASK}" in task["description"]
        # The run config: on the NEW task, with a prompt that sends the
        # instruction, and the provenance.
        rc = sent["run_config"]
        assert rc["run_config_properties"]["prompt_id"] == "simple_prompt_builder"
        assert rc["run_config_properties"]["type"] == "kiln_agent"
        assert rc["provenance"] == {"origin": "agent", "notes": "why"}
        # The tool pins that task and that run config.
        assert sent["tool"] == {
            "name": "read_manifest",
            "description": "Read one manifest and return its counts.",
            "task_id": SUB_TASK,
            "run_config_id": SUB_RC,
            "is_archived": False,
        }
        # Nothing of the subject task was written.
        assert not [p for m, p, *_ in kiln.calls if m == "POST" and BASE in p]

    def test_what_it_created_is_in_the_runs_registry(self, tmp_path):
        from kiln_harness_tuner.sub_agents import CreatedSubAgent, created_sub_agents

        service, _ = workflows(tmp_path, _sub_agent_routes({}))
        run_workflow(service, "build_sub_agent", **_sub_agent_args())
        assert created_sub_agents(tmp_path / "run") == [
            CreatedSubAgent(SUB_TASK, SUB_RC, SUB_TOOL)
        ]
        # No registry key can be taken for a train record's id.
        assert not (set(service.s.created) & service.s.train.ids)
        assert all(":" in key for key in service.s.created)

    def test_a_model_outside_the_policy_is_refused_before_any_write(self, tmp_path):
        policy = ModelPolicy.from_json(OPENAI_ONLY)
        service, kiln = workflows(tmp_path, _sub_agent_routes({}), policy=policy)
        props = {**SUB_PROPS, "model_provider_name": "groq", "model_name": "kimi"}
        with pytest.raises(levers.LeverError, match="outside the model policy"):
            run_workflow(
                service,
                "build_sub_agent",
                **_sub_agent_args(run_config_properties=props),
            )
        assert kiln.calls == []
        run_workflow(service, "build_sub_agent", **_sub_agent_args())  # inside: allowed

    @pytest.mark.parametrize(
        "tool",
        [
            "kiln_task::424242700009",
            "kiln_tool::call_kiln_api",
            "kiln_tool::memory::search",
        ],
    )
    def test_a_sub_agent_gets_no_sub_agent_and_no_way_into_kiln(self, tmp_path, tool):
        service, kiln = workflows(tmp_path, _sub_agent_routes({}))
        props = {**SUB_PROPS, "tools_config": {"tools": ["kiln_tool::code::c1", tool]}}
        with pytest.raises(levers.LeverError, match="cannot attach"):
            run_workflow(
                service,
                "build_sub_agent",
                **_sub_agent_args(run_config_properties=props),
            )
        # Refused before any write; a code tool's record may be read.
        assert not [m for m, *_ in kiln.calls if m == "POST"]

    def test_a_code_tool_that_reaches_kiln_state_is_refused(self, tmp_path):
        """The check of the state tools follows a code tool's allowlist, as
        for the subject (`_state_tools`)."""
        routes = _sub_agent_routes({})
        routes[("GET", f"{P}/code_tools/c1")] = {
            "id": "c1",
            "tool_allowlist": ["kiln_tool::call_kiln_api"],
        }
        service, kiln = workflows(tmp_path, routes)
        props = {**SUB_PROPS, "tools_config": {"tools": ["kiln_tool::code::c1"]}}
        with pytest.raises(levers.LeverError, match="kiln_tool::code::c1 -> "):
            run_workflow(
                service,
                "build_sub_agent",
                **_sub_agent_args(run_config_properties=props),
            )
        assert not [m for m, *_ in kiln.calls if m == "POST"]

    def test_a_sub_agent_follows_the_output_mode_rules(self, tmp_path):
        """No mode given: Kiln's default for the pair is set. A mode that
        sends the schema as a tool, with a tool attached and an output
        schema, is refused before any write."""
        sent: dict[str, Any] = {}
        routes = _sub_agent_routes(sent)
        routes[("GET", "/api/available_models")] = [
            {
                "provider_id": "openai",
                "models": [{"id": "gpt-test", "structured_output_mode": "json_schema"}],
            }
        ]
        service, kiln = workflows(tmp_path, routes)
        props = {k: v for k, v in SUB_PROPS.items() if k != "structured_output_mode"}
        out = run_workflow(
            service, "build_sub_agent", **_sub_agent_args(run_config_properties=props)
        )
        mode = sent["run_config"]["run_config_properties"]["structured_output_mode"]
        assert mode == "json_schema" and "set to json_schema" in out["note"]

        schema = {"type": "object", "properties": {"n": {"type": "integer"}}}
        tool_props = {
            **SUB_PROPS,
            "structured_output_mode": "function_calling",
            "tools_config": {"tools": ["kiln_tool::code::c1"]},
        }
        kiln.calls.clear()
        with pytest.raises(
            levers.LeverError, match="sends the output schema as a tool"
        ):
            run_workflow(
                service,
                "build_sub_agent",
                **_sub_agent_args(
                    run_config_properties=tool_props, output_json_schema=schema
                ),
            )
        assert not [m for m, *_ in kiln.calls if m == "POST"]

    def test_a_sub_agent_of_a_restricted_model_is_refused(self, tmp_path):
        """The owner's restrictions hold for a sub-agent's model too."""
        policy = ModelPolicy.from_json(
            {
                "allow": [{"provider": "*", "model": "*"}],
                "restrictions": [
                    {
                        "name": "eu",
                        "statement": "Only OpenAI.",
                        "allow": [{"provider": "openai", "model": "*"}],
                    }
                ],
            }
        )
        service, kiln = workflows(tmp_path, _sub_agent_routes({}), policy=policy)
        props = {**SUB_PROPS, "model_provider_name": "groq", "model_name": "kimi"}
        with pytest.raises(levers.LeverError, match=r"restriction 'Only OpenAI\.'"):
            run_workflow(
                service,
                "build_sub_agent",
                **_sub_agent_args(run_config_properties=props),
            )
        assert kiln.calls == []

    def test_a_sub_agent_can_have_tools_of_its_own(self, tmp_path):
        sent: dict[str, Any] = {}
        service, _ = workflows(tmp_path, _sub_agent_routes(sent))
        # An OpenEnv tool too: the route of a drive reads the sub-agent's
        # tools, so such a run config is driven as an eval job.
        tools = {
            "tools": [
                "kiln_tool::code::c1",
                "mcp::remote::m1::search",
                "kiln_tool::openenv::424242700008::read_scenario",
            ]
        }
        props = {**SUB_PROPS, "tools_config": tools}
        run_workflow(
            service, "build_sub_agent", **_sub_agent_args(run_config_properties=props)
        )
        assert sent["run_config"]["run_config_properties"]["tools_config"] == tools

    @pytest.mark.parametrize(
        "bad",
        [
            {"tool_name": "ReadManifest"},
            {"tool_name": "read_manifest_"},
            {"tool_name": "read__manifest"},
            {"tool_name": "9lives"},
            {"tool_description": "x" * 129},
            {"instruction": ""},
            {"input_json_schema": {"type": "string"}},
            {"output_json_schema": {"type": "object"}},
            {"task_id": TASK},
        ],
    )
    def test_what_kiln_would_refuse_never_reaches_kiln(self, tmp_path, bad):
        service, kiln = workflows(tmp_path, _sub_agent_routes({}))
        with pytest.raises(ValueError):
            run_workflow(service, "build_sub_agent", **_sub_agent_args(**bad))
        assert kiln.calls == []

    def test_a_create_that_fails_half_way_names_what_it_left(self, tmp_path):
        from kiln_harness_tuner.sub_agents import CreatedSubAgent, created_sub_agents

        routes = _sub_agent_routes({})

        def refuse(_query, _body):
            raise KilnAPIError("POST", "x", 422, {"detail": "bad output mode"})

        routes[("POST", f"{P}/tasks/{SUB_TASK}/run_configs")] = refuse
        service, _ = workflows(tmp_path, routes)
        with pytest.raises(levers.LeverError) as err:
            run_workflow(service, "build_sub_agent", **_sub_agent_args())
        assert f"the sub-agent's task {SUB_TASK} exists" in str(err.value)
        assert "bad output mode" in str(err.value)
        assert created_sub_agents(tmp_path / "run") == [CreatedSubAgent(SUB_TASK)]

    @pytest.mark.parametrize(
        "prompt_id", ["few_shot_prompt_builder", "repairs_prompt_builder"]
    )
    def test_a_prompt_built_from_stored_runs_is_refused(self, tmp_path, prompt_id):
        service, kiln = workflows(tmp_path, _sub_agent_routes({}))
        props = {**SUB_PROPS, "prompt_id": prompt_id}
        with pytest.raises(levers.LeverError, match="stored runs"):
            run_workflow(
                service,
                "build_sub_agent",
                **_sub_agent_args(run_config_properties=props),
            )
        assert kiln.calls == []

    def test_an_input_transform_is_refused_and_nothing_is_carried(self, tmp_path):
        sent: dict[str, Any] = {}
        service, kiln = workflows(tmp_path, _sub_agent_routes(sent))
        transform = {"type": "jinja", "template": "Q: {{ input.question }}"}
        props = {**SUB_PROPS, "input_transform": transform}
        with pytest.raises(levers.LeverError, match="cannot set input_transform"):
            run_workflow(
                service,
                "build_sub_agent",
                **_sub_agent_args(run_config_properties=props),
            )
        assert kiln.calls == []
        # With no transform in the request, the sub-agent's run config has
        # none: nothing is carried from a run config of the subject task.
        run_workflow(service, "build_sub_agent", **_sub_agent_args())
        assert "input_transform" not in sent["run_config"]["run_config_properties"]


async def test_concurrent_retries_share_one_created_task(tmp_path, monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock

    from kiln_harness_tuner.dispatch import build_workflows
    from kiln_harness_tuner.native_lever_models import WorkflowRequest
    from kiln_harness_tuner.schemas import TargetBlock
    from kiln_harness_tuner.trainset import FILE_NAME

    service, kiln = workflows(tmp_path, _sub_agent_routes({}))
    service.s.train.write(service.s.run_dir / FILE_NAME)
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.call = kiln
    monkeypatch.setattr(build_workflows, "KilnClient", lambda _: client)
    target = TargetBlock(
        kiln_host="http://localhost:8757",
        project_path=str(service.s.project_path),
        project_id=PROJECT,
        task_id=TASK,
    )
    loop = build_workflows.RunWorkflows()
    req = WorkflowRequest(workflow="build_sub_agent", arguments=_sub_agent_args())
    calls = [
        loop.execute("create_experiment_rc", "same-arm", target, service.s.run_dir, req)
        for _ in range(2)
    ]
    first, retried = await asyncio.gather(*calls)
    assert first == retried and json.loads(first)["task_id"] == SUB_TASK
    assert (
        sum(
            method == "POST" and path == f"{P}/tasks" for method, path, *_ in kiln.calls
        )
        == 1
    )


@pytest.mark.parametrize(
    "job", ["probe", "batch_plan", "analyze_experiment_results", "promote_best"]
)
def test_only_the_builder_creates_a_sub_agent(tmp_path, job):
    service, kiln = workflows(tmp_path, _sub_agent_routes({}), role=job)
    with pytest.raises(levers.LeverError, match="cannot request"):
        run_workflow(service, "build_sub_agent", **_sub_agent_args())
    assert not kiln.calls


@pytest.mark.parametrize("wrapped", [True, False], ids=["code-allowlist", "direct"])
def test_subagent_retrieval_rechecks_documents_and_index_on_attach(tmp_path, wrapped):
    import asyncio

    from test_rag_lever import (
        DONE,
        EXTRACTOR,
        NEW_RAG,
        _rag_row,
        add_document,
        add_eval_input,
    )

    from conftest import make_ctx
    from kiln_harness_tuner import rag_lever

    sent = {}
    index = {}
    rag_tool = f"{rag_lever.RAG_TOOL_PREFIX}{NEW_RAG}"
    attached = "kiln_tool::code::c1" if wrapped else rag_tool
    props = {**SUB_PROPS, "tools_config": {"tools": [attached]}}
    args = _sub_agent_args(run_config_properties=props)
    routes = _sub_agent_routes(sent)
    routes.update(
        {
            ("GET", f"{P}/code_tools/c1"): {"tool_allowlist": [rag_tool]},
            ("POST", f"{P}/rag_configs/progress"): lambda _q, _b: {NEW_RAG: index},
            ("GET", f"{P}/rag_configs/{NEW_RAG}"): _rag_row(NEW_RAG),
            ("GET", f"{P}/tasks/{SUB_TASK}/run_configs"): [
                {"id": SUB_RC, "run_config_properties": props}
            ],
            ("GET", f"{P}/tool_servers/{SUB_SERVER}/config"): {
                "type": "kiln_task",
                "properties": {"task_id": SUB_TASK, "run_config_id": SUB_RC},
            },
            ("GET", f"{P}/tasks"): [{"id": TASK}, {"id": SUB_TASK}],
            ("GET", f"{BASE}/run_configs"): [],
        }
    )
    service, kiln = workflows(tmp_path, routes)
    service.s.record(f"rag_config:{NEW_RAG}", rag_lever.RAG_CONFIG_KIND, "meta")
    root = service.s.project_path
    text = "Which of these two freight depots handles the overnight crossing?"
    add_eval_input(root, TASK, "private", ["test_a"], text)
    add_document(root, "doc", text, extractor=EXTRACTOR)
    with pytest.raises(levers.LeverError, match="no complete index"):
        run_workflow(service, "build_sub_agent", **args)
    index.update(DONE)
    with pytest.raises(levers.LeverError, match="eval item"):
        run_workflow(service, "build_sub_agent", **args)
    assert not sent
    add_document(root, "doc", "Trucks load at the northern gate.", extractor=EXTRACTOR)
    new = run_workflow(service, "build_sub_agent", **args)
    ctx = make_ctx()
    ctx.kiln.call = kiln
    ctx.run_dir = service.s.run_dir
    ctx.target = ctx.target.model_copy(
        update={"project_id": PROJECT, "task_id": TASK, "project_path": str(root)}
    )
    candidate = {"tools_config": {"tools": [new["tool_id"]]}}
    asyncio.run(levers.check_saved_levers(ctx, {}, candidate))
    index.clear()
    with pytest.raises(levers.LeverError, match="no complete index"):
        asyncio.run(levers.check_saved_levers(ctx, {}, candidate))
    index.update(DONE)
    add_document(root, "doc", text, extractor=EXTRACTOR)
    with pytest.raises(levers.LeverError, match="eval item"):
        asyncio.run(levers.check_saved_levers(ctx, {}, candidate))
    with pytest.raises(levers.LeverError, match=SUB_RC):
        run_workflow(service, "archive_retrieval", id=NEW_RAG)


def test_nested_saved_wrapper_rejects_owner_lock_before_subagent_creation(tmp_path):
    from kiln_harness_tuner.restrictions import ToolLock

    routes = _sub_agent_routes({})
    routes[("GET", f"{P}/code_tools/c1")] = {"tool_allowlist": ["kiln_tool::code::c2"]}
    routes[("GET", f"{P}/code_tools/c2")] = {"tool_allowlist": ["owner_tool"]}
    service, kiln = workflows(tmp_path, routes)
    service.s.tool_lock = ToolLock(locked=("owner_tool",))
    args = _sub_agent_args(
        run_config_properties={
            **SUB_PROPS,
            "tools_config": {"tools": ["kiln_tool::code::c1"]},
        }
    )
    with pytest.raises(levers.LeverError, match="the owner locked owner_tool"):
        run_workflow(service, "build_sub_agent", **args)
    assert all(method == "GET" for method, *_ in kiln.calls)
