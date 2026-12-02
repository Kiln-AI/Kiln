"""The pinned MCP tools and job-bound MCP calls, on independent fixture runs.

Only the upstream Kiln HTTP responses are simulated. Operations use the donor
FastMCP tool and the candidate's issued connection, private routes and audit.
No provider, embedding or model-authored Python executes.
"""

import inspect
import json
import os
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from fastapi import FastAPI
from jsonschema import Draft202012Validator
from kiln_ai.datamodel import Project, Task
from kiln_ai.datamodel.datamodel_enums import TaskOutputRatingType
from kiln_ai.datamodel.eval import (
    Eval,
    EvalConfig,
    EvalInput,
    EvalInputSplit,
    EvalOutputScore,
    ExactMatchProperties,
    SingleTurnEvalInputData,
    UserMessage,
)
from kiln_mcp_server import build_kiln_mcp_server, mcp_routes
from kiln_server.spec_api import SpecCreationRequest
from mcp.server.fastmcp import FastMCP
from mcp.types import TextContent

from app.desktop.studio_server import eval_api
from app.desktop.studio_server.services.tuner_job_actions import ACTION_PREFIX, NATIVE
from app.desktop.studio_server.services.tuner_job_control import TunerJobControl
from app.desktop.studio_server.test_tuner_job_connections import registration, tool
from kiln_harness_tuner.gateway import ops
from kiln_harness_tuner.gateway.server import create_server, load_job_state
from kiln_harness_tuner.gateway.trainset import FILE_NAME, TrainSet
from kiln_harness_tuner.job_connection import (
    JobGrant,
    JobRegistration,
    JobScope,
    bind_job,
)
from kiln_harness_tuner.kiln import KilnClient

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(os.name != "posix", reason="POSIX job owner socket"),
]
P = "/api/projects/project"
T = P + "/tasks/task"
BUILD = "create_experiment_rc"
PLAN = "batch_plan"
EVAL = "eval_build"
HOST = "http://127.0.0.1:8757"
PROPS = {
    "type": "kiln_agent",
    "model_name": "fixture",
    "model_provider_name": "openai",
    "structured_output_mode": "json_schema",
}
RC = {"id": "parent", "run_config_properties": PROPS}
EXACT_MATCH = {"type": "exact_match", "expected_value": "apple"}
JUDGE = {"id": "judge", "properties": EXACT_MATCH}
EVALUATION = {
    "id": "eval",
    "current_config_id": "judge",
    "output_scores": [
        {"name": "Quality", "type": "pass_fail", "direction": "higher_is_better"}
    ],
}
MEM = {
    "id": "memo",
    "scope": "task::task",
    "overview": "Train issue",
    "tags": ["issue"],
}
RAG = {"id": "rag", "name": "Library", "extractor_config": {"id": "extractor"}}


def fixture_routes():
    routes = {
        ("GET", "/ping"): "pong",
        ("GET", T): {
            "id": "task",
            "name": "Task",
            "instruction": "Classify fruit.",
            "turn_mode": "single_turn",
        },
        ("GET", T + "/run_configs"): [RC],
        ("GET", T + "/prompts"): {"prompts": [{"id": "saved", "prompt": "Classify."}]},
        ("GET", T + "/gen_prompt/id::saved"): {"prompt": "Classify."},
        ("GET", "/api/available_models"): [
            {"provider_id": "openai", "models": [{"id": "fixture", "name": "Fixture"}]}
        ],
        ("GET", T + "/evals"): {"evals": [EVALUATION]},
        ("GET", T + "/evals/eval"): EVALUATION,
        ("GET", T + "/evals/eval/eval_config/judge"): JUDGE,
        ("GET", T + "/tools/t/definition"): {"type": "function", "name": "fixture"},
        ("GET", P + "/available_tools"): [
            {"type": "code", "tools": [{"id": "t", "name": "Fixture tool"}]}
        ],
        ("GET", P + "/openenv_servers"): [],
        ("GET", P + "/tool_servers/sub/config"): {
            "type": "kiln_task",
            "properties": {"task_id": "helper", "run_config_id": "helper-rc"},
        },
        ("GET", P + "/tasks/helper"): {"id": "helper", "instruction": "Count fruit."},
        ("GET", P + "/tasks/helper/run_configs"): [
            {"id": "helper-rc", "run_config_properties": PROPS}
        ],
        ("GET", P + "/skills/skill/content"): {"content": "Count fruit."},
        ("GET", P + "/documents"): [
            {"id": "doc", "name": "Handbook", "tags": ["manual"]}
        ],
        ("GET", P + "/rag_configs"): [RAG],
        ("GET", P + "/rag_configs/rag"): RAG,
        ("POST", P + "/rag_configs/rag/search"): {
            "results": [{"document_id": "doc", "chunk_text": "Garden notes."}]
        },
        ("GET", "/api/available_embedding_models"): [],
        ("GET", "/api/available_reranker_models"): [],
        ("GET", P + "/memories"): {"listings": [MEM], "matched": 1, "remaining": 0},
        ("GET", P + "/memories/by_ids"): [MEM],
        ("GET", P + "/memories/summary"): {"scope": "task::task", "total": 1},
        ("POST", "/api/statistics"): {
            "estimate": 0.5,
            "interval": [0.1, 0.9],
            "metadata": {"omit": True},
        },
        ("POST", "/api/validate_input_transform_template"): {"valid": True},
    }
    for collection, row in [
        (T + "/specs", {"id": "spec", "name": "Accuracy"}),
        (P + "/code_tools", {"id": "code", "name": "Lookup"}),
        (P + "/skills", {"id": "skill", "name": "Fruit skill"}),
    ]:
        routes["GET", collection] = [row]
        routes["GET", collection + "/" + row["id"]] = row
    for collection in (
        "extractor_configs",
        "chunker_configs",
        "embedding_configs",
        "reranker_configs",
        "vector_store_configs",
    ):
        routes["GET", P + "/" + collection] = []
    return routes


class KilnFixture:
    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    async def respond(self, request):
        key = (request.method, request.url.path)
        query = list(request.url.params.multi_items())
        body = json.loads(request.content) if request.content else None
        self.calls.append((*key, query, body))
        assert key in self.routes, key
        result = self.routes[key]
        if callable(result):
            result = result(query, body)
        if inspect.isawaitable(result):
            result = await result
        return httpx.Response(200, json=result)


def saved_trace_contents(value, root):
    """Compare the actual file bytes, allowing each job its own filenames."""
    if isinstance(value, list):
        return [saved_trace_contents(row, root) for row in value]
    if isinstance(value, dict):
        return {
            key: Path(item).read_text().replace(str(root), "<traces>")
            if key.endswith("_path")
            and isinstance(item, str)
            and Path(item).is_absolute()
            else saved_trace_contents(item, root)
            for key, item in value.items()
        }
    return value.replace(str(root), "<traces>") if isinstance(value, str) else value


@dataclass
class Pair:
    donor: FastMCP
    client: httpx.AsyncClient
    grant: JobGrant
    donor_kiln: KilnFixture
    job_kiln: KilnFixture
    donor_reg: JobRegistration
    job_reg: JobRegistration

    async def schema(self, op):
        response = await tool(
            self.client, self.grant, "GET", ACTION_PREFIX + op + "/schema"
        )
        assert response["status_code"] == 200, response
        return response["body"]

    async def candidate(self, op, args):
        if op in NATIVE:
            method, template = NATIVE[op]
            path = template.format(
                project_id="project", task_id="task", id=args.get("id")
            )
        else:
            method, path = "POST", ACTION_PREFIX + op
        return await tool(
            self.client,
            self.grant,
            method,
            path,
            args if method == "POST" else None,
            save_to_tmpfile=True,
        )

    async def outputs(self, op, args):
        (text,) = await self.donor.call_tool(op, args)
        assert isinstance(text, TextContent)
        donor = json.loads(text.text)
        if isinstance(donor, dict):
            assert set(donor) != {"error"}, donor
        response = await self.candidate(op, args)
        assert response["status_code"] == 200, response
        return donor, json.loads(Path(response["body_path"]).read_text())

    async def compare(self, op, args, *, check_requests=True, extra_reads=()):
        d_before, c_before = len(self.donor_kiln.calls), len(self.job_kiln.calls)
        donor, candidate = await self.outputs(op, args)
        if op == "ping":
            assert donor == {"ok": True} and candidate == "pong"
        else:
            assert saved_trace_contents(
                candidate, self.grant.saved_files_dir / "traces"
            ) == saved_trace_contents(donor, self.donor_reg.traces_dir)
        d_calls, c_calls = (
            self.donor_kiln.calls[d_before:],
            self.job_kiln.calls[c_before:],
        )
        if check_requests:
            for path in extra_reads:
                c_calls.remove(("GET", path, [], None))
            assert c_calls == d_calls
        else:
            assert [row for row in c_calls if row[0] != "GET"] == [
                row for row in d_calls if row[0] != "GET"
            ]
        return candidate


@pytest.fixture
def pair(tmp_path, monkeypatch):
    @asynccontextmanager
    async def make(job, extra_routes=None, prepare=None, scope=None):
        regs = []
        for label in ("donor", "candidate"):
            reg = registration(tmp_path / label, job)
            reg = reg.model_copy(
                update={
                    "scope": scope
                    or JobScope(
                        item_key="issue",
                        baseline_config_id="parent",
                        parents=["parent"],
                        configs=["parent"],
                        evals=None,
                        specs=None,
                    )
                }
            )
            TrainSet(
                eval_inputs=frozenset({"one", "two"}),
                per_eval={"eval": frozenset({"one", "two"})},
            ).write(reg.run_dir / FILE_NAME)
            task = Task.from_id_and_parent_path(
                "task", reg.project_path / "project.kiln"
            )
            for item in ("one", "two"):
                EvalInput(
                    id=item,
                    parent=task,
                    tags=["train_items"],
                    data=SingleTurnEvalInputData(
                        user_message=UserMessage(text="Which fruit is " + item + "?")
                    ),
                    reference={"answer": "apple"},
                ).save_to_file()
            if prepare:
                prepare(reg)
            regs.append(reg)
        donor_reg, job_reg = regs
        monkeypatch.setattr(
            "app.desktop.studio_server.services.tuner_job_control.project_from_id",
            lambda project_id: Project.load_from_file(
                job_reg.project_path / "project.kiln"
            ),
        )
        donor_kiln, job_kiln = [
            KilnFixture(fixture_routes() | (extra_routes() if extra_routes else {}))
            for _ in regs
        ]
        transport = httpx.MockTransport(job_kiln.respond)
        api = FastAPI()
        control = TunerJobControl(HOST, transport)
        server = build_kiln_mcp_server(
            api_app=api,
            app_version="test",
            host="127.0.0.1",
            port=8757,
            tmp_root=tmp_path / "mcp",
            api_transport=transport,
            job_bindings=control,
        )
        api.router.routes.extend(mcp_routes(server))
        state = load_job_state(
            project_id="project",
            task_id="task",
            role=job,
            run_dir=donor_reg.run_dir,
            project_path=donor_reg.project_path,
            max_concurrent_evals=None,
            traces_dir=donor_reg.traces_dir,
        )
        async with (
            server.run(),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=api), base_url=HOST
            ) as client,
            httpx.AsyncClient(
                transport=httpx.MockTransport(donor_kiln.respond)
            ) as upstream,
        ):
            gateway = ops.Gateway(KilnClient(HOST, client=upstream).call, state)
            donor = create_server(gateway, job)
            assert control.socket is not None
            async with bind_job(control.socket, job_reg) as grant:
                yield Pair(
                    donor, client, grant, donor_kiln, job_kiln, donor_reg, job_reg
                )

    return make


READS = {
    "ping": ("preflight", {}),
    "get_task": (PLAN, {}),
    "list_run_configs": (PLAN, {}),
    "get_run_config": (PLAN, {"id": "parent"}),
    "list_prompts": (PLAN, {}),
    "get_prompt_text": (PLAN, {"id": "id::saved"}),
    "list_models": (PLAN, {}),
    "get_model_details": (PLAN, {"model": "fixture"}),
    "list_providers": (PLAN, {}),
    "list_evals": (PLAN, {}),
    "get_eval": (PLAN, {"id": "eval"}),
    "get_eval_config": (PLAN, {"eval_id": "eval", "eval_config_id": "judge"}),
    "list_specs": (PLAN, {}),
    "get_spec": (PLAN, {"id": "spec"}),
    "list_train_items": (BUILD, {"eval_id": "eval"}),
    "get_train_expected": (PLAN, {"eval_id": "eval", "limit": 1}),
    "memory_list": (PLAN, {"scope": "task::task"}),
    "memory_get": (PLAN, {"ids": ["memo"]}),
    "memory_summary": (PLAN, {"scope": "task::task"}),
    "list_code_tools": (PLAN, {}),
    "get_code_tool": (PLAN, {"id": "code"}),
    "list_skills": (PLAN, {}),
    "get_skill": (PLAN, {"id": "skill"}),
    "get_skill_content": (PLAN, {"id": "skill"}),
    "list_available_tools": (PLAN, {}),
    "get_tool_definition": (PLAN, {"id": "t"}),
    "get_kiln_task_tool": (PLAN, {"id": "kiln_task::sub"}),
    "list_rag_configs": (PLAN, {}),
    "get_rag_config": (PLAN, {"id": "rag"}),
    "rag_search": (PLAN, {"id": "rag", "query": "gardening"}),
    "list_documents": (PLAN, {}),
    "list_rag_parts": (PLAN, {}),
    "get_val_summary": ("promote_best", {}),
    "compute_statistics": (
        "promote_best",
        {"operation": "wilson_interval", "n": 4, "proportion": 0.5},
    ),
    "validate_input_transform": (
        BUILD,
        {"template": "Fruit: {{ input }}", "item_id": "one"},
    ),
}


@pytest.mark.parametrize("op", READS)
async def test_same_read_through_both_mcp_tools(pair, op):
    job, args = READS[op]
    async with pair(job) as run:
        result = await run.compare(op, args)
        schema = await run.schema(op)
        assert (schema["method"], schema["url_path"]) == run.grant.native_routes.get(
            op, ("POST", ACTION_PREFIX + op)
        )
        if schema["method"] == "GET":
            assert schema["body"] is None
            if "{id}" in schema["url_path"]:
                Draft202012Validator(schema["path_params"]).validate(args)
            else:
                assert schema["path_params"] is None and not args
        else:
            Draft202012Validator(schema["body"]).validate(args)
        Draft202012Validator(schema["response_body"]).validate(result)
        if op == "list_run_configs":
            filtered = await tool(
                run.client,
                run.grant,
                "GET",
                schema["url_path"],
                jq_filter="[.[] | {id, name}]",
            )
            assert filtered["body"] == [
                {"id": row["id"], "name": row["name"]} for row in result
            ]


def trusted_context(api, project_path):
    from kiln_harness_tuner.memory import MemoryWriter
    from kiln_harness_tuner.orchestrator import Ctx
    from kiln_harness_tuner.schemas import TargetBlock

    kiln = KilnClient(HOST, client=api)
    target = TargetBlock(
        project_path=str(project_path),
        project_id="project",
        task_id="task",
        kiln_host=HOST,
    )
    return Ctx(
        dispatch=Mock(),
        analyzer=Mock(),
        kiln=kiln,
        target=target,
        memory=MemoryWriter(kiln, project_id="project", task_id="task"),
    )


def created(record_id):
    def save(query, body):
        return {**(body or {}), "id": record_id}

    return save


async def test_eval_lifecycle_uses_only_issued_judge_and_train_items(pair, monkeypatch):
    monkeypatch.setattr(ops, "secrets", SimpleNamespace(token_hex=lambda n: "ab" * n))

    def routes():
        evaluation = Eval(
            id="new-eval",
            parent=Task(name="Fixture", instruction="Classify fruit."),
            name="Accuracy",
            output_scores=[
                EvalOutputScore(name="correct", type=TaskOutputRatingType.pass_fail)
            ],
            splits={"test": EvalInputSplit(filter_id="tag::test")},
        )

        def create_spec(query, body):
            request = SpecCreationRequest.model_validate(body)
            return {"id": "new-spec", **request.model_dump(mode="json")}

        def create_judge(query, body):
            request = eval_api.CreateEvalConfigRequest.model_validate(body)
            assert request.name is not None
            config = EvalConfig(
                id="new-judge",
                name=request.name,
                parent=evaluation,
                config_type=request.type,
                properties=request.properties,
            )
            return config.model_dump(mode="json")

        async def score(query, body):
            request = eval_api.TestV2EvalRequest.model_validate(body)
            assert isinstance(request.properties, ExactMatchProperties)
            result = await eval_api.run_v2_eval_test(
                "project", evaluation, request.properties, request.eval_input, HOST
            )
            return result.model_dump(mode="json")

        return {
            ("POST", T + "/specs"): create_spec,
            ("POST", T + "/create_evaluator"): created("new-eval"),
            ("PATCH", T + "/evals/new-eval"): created("new-eval"),
            ("POST", T + "/runs"): lambda query, body: {"id": body["input"]},
            ("POST", T + "/evals/new-eval/create_eval_config"): create_judge,
            ("POST", T + "/evals/new-eval/set_current_eval_config/new-judge"): {},
            ("POST", T + "/evals/new-eval/test_v2_eval"): score,
            ("GET", T + "/evals/new-eval"): {
                "id": "new-eval",
                "current_config_id": "new-judge",
            },
            ("POST", "/api/jobs/evals/run"): {"job_id": "trial"},
            ("POST", "/api/jobs/wait"): [
                {"status": "succeeded", "progress": {"success": 1, "total": 1}}
            ],
        }

    async with pair(EVAL, routes) as run:
        await run.compare(
            "create_spec",
            {
                "name": "Accuracy",
                "definition": "Match the label.",
                "properties": {
                    "spec_type": "desired_behaviour",
                    "desired_behaviour_description": "Match the fruit label.",
                },
            },
        )
        evaluation = await run.compare(
            "create_eval",
            {
                "name": "Accuracy",
                "output_scores": [{"name": "correct", "type": "pass_fail"}],
                "evaluation_data_type": "final_answer",
            },
        )
        ref = {"eval_id": evaluation["id"]}
        for split in ("train", "val", "test"):
            await run.compare(
                "add_eval_items",
                {
                    **ref,
                    "split": split,
                    "items": [{"input": split + "-item", "output": "apple"}],
                },
            )
        config = await run.compare(
            "create_eval_config",
            {
                **ref,
                "name": "Exact",
                "type": "v2",
                "properties": EXACT_MATCH,
            },
        )
        await run.compare(
            "set_current_eval_config", {**ref, "eval_config_id": config["id"]}
        )
        for answer, expected_score in [("apple", 1.0), ("pear", 0.0)]:
            scored = await run.compare(
                "test_judge",
                {**ref, "properties": EXACT_MATCH, "final_message": answer},
            )
            assert scored["scores"] == {"correct": expected_score}
        await run.compare("run_train_eval", {**ref, "run_config_id": "parent"})
        post = next(
            body
            for _, path, _, body in run.job_kiln.calls
            if path == "/api/jobs/evals/run"
        )
        assert post["split"] == "train" and post["item_ids"] == ["train-item"]
        count = len(run.job_kiln.calls)
        for op, args in [
            (
                "add_eval_items",
                {"eval_id": "eval", "split": "train", "items": [{"input": "extra"}]},
            ),
            ("set_current_eval_config", {**ref, "eval_config_id": "judge"}),
            (
                "run_train_eval",
                {**ref, "run_config_id": "parent", "item_ids": ["val-item"]},
            ),
            (
                "create_eval_config",
                {**ref, "type": "code_eval", "name": "Python", "properties": {}},
            ),
            (
                "test_judge",
                {
                    **ref,
                    "properties": {"type": "code_eval"},
                    "final_message": "example",
                },
            ),
        ]:
            assert (await run.candidate(op, args))["status_code"] == 403
        assert len(run.job_kiln.calls) == count


async def test_build_fork_prompt_subagent_and_drive(pair):
    def routes():
        return {
            ("POST", T + "/prompts"): created("new-prompt"),
            ("POST", T + "/run_configs"): created("child"),
            ("PATCH", T + "/run_configs/child"): created("child"),
            ("POST", P + "/tasks"): created("helper"),
            ("POST", P + "/tasks/helper/run_configs"): created("helper-rc"),
            ("POST", P + "/kiln_task_tool"): created("sub"),
            ("POST", T + "/run"): {"id": "drive", "output": {"output": "apple"}},
            ("GET", T + "/runs/drive"): {
                "id": "drive",
                "input": "Which fruit is one?",
                "output": {"output": "apple"},
            },
        }

    async with pair(BUILD, routes) as run:
        await run.compare(
            "create_prompt",
            {
                "name": "Classify",
                "prompt": "Name the fruit.",
                "provenance": {"origin": "agent", "derived_from_ids": ["saved"]},
            },
        )
        prompt_schema = (await run.schema("create_prompt"))["body"]
        assert (
            "origin" in prompt_schema["$defs"]["KilnArtifactProvenance"]["properties"]
        )
        missing_origin = await run.candidate(
            "create_prompt",
            {
                "name": "Classify",
                "prompt": "Name the fruit.",
                "provenance": {"notes": "Train evidence"},
            },
        )
        assert missing_origin["status_code"] == 422
        fork = {
            "name": "Candidate",
            "run_config_properties": {**PROPS, "prompt_id": "simple_prompt_builder"},
            "provenance": {"origin": "agent", "derived_from_ids": ["parent"]},
        }
        fork_schema = (await run.schema("create_run_config"))["body"]
        validator = Draft202012Validator(fork_schema)
        validator.validate(fork)
        assert not validator.is_valid(
            {k: v for k, v in fork.items() if k != "provenance"}
        )
        unassigned = {
            **fork,
            "provenance": {"origin": "agent", "derived_from_ids": ["other"]},
        }
        assert not validator.is_valid(unassigned)
        assert (await run.candidate("create_run_config", unassigned))[
            "status_code"
        ] == 403
        assert {"model_name", "model_provider_name"} <= set(
            fork_schema["properties"]["run_config_properties"]["required"]
        )
        child = await run.compare("create_run_config", fork, check_requests=False)
        await run.compare("rename_run_config", {"id": child["id"], "name": "Renamed"})
        await run.compare(
            "create_sub_agent",
            {
                "name": "Helper",
                "tool_name": "count_fruit",
                "tool_description": "Count the fruit.",
                "instruction": "Return the fruit count.",
                "run_config_properties": PROPS,
            },
        )
        await run.compare("run_task", {"item_id": "one", "run_config_id": "parent"})
        await run.compare(
            "get_task_run", {"id": "drive"}, extra_reads=[T + "/run_configs"]
        )
        count = len(run.job_kiln.calls)
        for op, args in [
            ("rename_run_config", {"id": "parent", "name": "Wrong owner"}),
            ("archive_skill", {"id": "not-owned"}),
            ("archive_code_tool", {"id": "not-owned"}),
            ("index_rag_config", {"id": "not-owned"}),
            ("archive_rag_config", {"id": "not-owned"}),
            ("run_task", {"item_id": "heldout", "run_config_id": "parent"}),
        ]:
            assert (await run.candidate(op, args))["status_code"] == 403
        assert len(run.job_kiln.calls) == count


def memory_routes():
    rows = {MEM["id"]: dict(MEM)}

    def create(query, body):
        row = {"id": str(len(rows) + 1), **body}
        rows[row["id"]] = row
        return row

    def by_ids(query, body):
        return [rows[value] for key, value in query if key == "ids" and value in rows]

    def listing(query, body):
        tags = {v for k, v in query if k == "tags"}
        matches = [row for row in rows.values() if tags.issubset(row["tags"])]
        return {"listings": matches, "matched": len(matches), "remaining": 0}

    def update(record_id):
        def save(query, body):
            rows[record_id].update(body)
            return rows[record_id]

        return save

    return {
        ("POST", P + "/memories"): create,
        ("GET", P + "/memories"): listing,
        ("GET", P + "/memories/by_ids"): by_ids,
        ("PATCH", P + "/memories/2"): update("2"),
        ("PATCH", P + "/memories/3"): update("3"),
    }


async def test_memory_write_feed_and_merged_external_defect(pair):
    async with pair(PLAN, memory_routes) as run:
        memo = await run.compare(
            "memory_create",
            {"scope": "task::task", "tags": ["issue"], "overview": "New issue"},
        )
        await run.compare(
            "memory_update", {"id": memo["id"], "overview": "Updated issue"}
        )
        report = {
            "source": "fruit lookup",
            "kind": "broken_tool",
            "seen": "The valid lookup returned an empty table.",
            "checked": "Both measured runs had the same response.",
            "item_ids": ["one"],
            "blocked_item_ids": ["one"],
        }
        first = await run.compare("record_external_defect", report)
        second = await run.compare(
            "record_external_defect",
            {**report, "item_ids": ["two"], "blocked_item_ids": []},
        )
        assert first["id"] == second["id"] and second["merged"]
        assert second["item_ids"] == ["one", "two"]
        from kiln_harness_tuner.report import read_external_defects

        for kiln in (run.donor_kiln, run.job_kiln):
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(kiln.respond)
            ) as api:
                report_rows = await read_external_defects(
                    trusted_context(api, run.job_reg.project_path)
                )
                assert report_rows is not None and len(report_rows) == 1
                assert report_rows[0].memory_id == first["id"]
                assert report_rows[0].blocked_item_ids == ["one"]
        feeds = []
        for reg in (run.donor_reg, run.job_reg):
            lines = [
                json.loads(line)
                for line in (reg.run_dir / ops.MEMORY_FILE).read_text().splitlines()
            ]
            feeds.append(
                [{k: v for k, v in line.items() if k != "ts"} for line in lines]
            )
        assert feeds[0] == feeds[1]
        assert [line["op"] for line in feeds[1]] == [
            "create",
            "update",
            "create",
            "update",
        ]
        count = len(run.job_kiln.calls)
        for op, args in [
            (
                "memory_create",
                {"scope": "project", "overview": "reserved", "tags": ["baseline"]},
            ),
            ("record_external_defect", {**report, "item_ids": ["heldout"]}),
        ]:
            assert (await run.candidate(op, args))["status_code"] == 403
        assert len(run.job_kiln.calls) == count


async def test_multirow_train_traces_failure_cards_and_archive(pair):
    def routes():
        rows = [
            {
                "id": "row-" + item,
                "eval_input_id": item,
                "scores": {"quality": score},
                "input": "Which fruit is " + item + "?",
                "output": "apple" if score else "pear",
                "intermediate_outputs": {"reason": "Judge checked the fruit names."},
                "task_run_trace": [
                    {"role": "system", "content": "Accept ordinary fruit names only."},
                    {"role": "assistant", "content": "Fixture reply for " + item},
                ],
            }
            for item, score in [("one", 0), ("two", 1), ("heldout", 0)]
        ]
        return {
            ("GET", T + "/evals/eval/eval_config/judge/run_config/parent/results"): {
                "results": rows
            }
        }

    def prepare(reg):
        from kiln_harness_tuner.failure_notes import append_notes
        from kiln_harness_tuner.schemas import FailureNote

        append_notes(
            reg.run_dir,
            [
                FailureNote(
                    eval_id="eval",
                    item_id="one",
                    kind="config",
                    lost_at="Chose the wrong label at the final reply.",
                )
            ],
            run_config_id="parent",
            by="batch_plan",
            source="plan",
        )

    async with pair(PLAN, routes, prepare) as run:
        ref = {"eval_id": "eval", "run_config_id": "parent"}
        # The candidate verifies the saved execution type before treating the transcript as tool-free.
        config_read = (T + "/run_configs",)
        results = await run.compare("get_train_results", ref, extra_reads=config_read)
        filtered = await tool(
            run.client,
            run.grant,
            "POST",
            ACTION_PREFIX + "get_train_results",
            ref,
            jq_filter="[.rows[] | {item_id, scores}]",
        )
        assert filtered["body"] == [
            {"item_id": row["item_id"], "scores": row["scores"]}
            for row in results["rows"]
        ]
        assert [r["item_id"] for r in results["rows"]] == ["one", "two"]
        assert results["dropped"] == 1
        cards = await run.compare("get_failure_cards", ref, extra_reads=config_read)
        (card,) = cards["cards"]
        assert card["item_id"] == "one" and card["matching_success"]["item_id"] == "two"
        assert card["read_by"] == "batch_plan" and card["failure_kind"] == "config"
        assert "apple" in card["expected"]
        for reg in (run.donor_reg, run.job_reg):
            archive = reg.traces_dir / "parent"
            assert sorted(f.stem for f in (archive / "eval").glob("*.md")) == [
                "one",
                "two",
            ]
            assert "Fixture reply for one" in (archive / "eval" / "one.md").read_text()
        assert (
            await run.candidate("get_failure_cards", {**ref, "item_ids": ["heldout"]})
        )["status_code"] == 403


@pytest.mark.parametrize("jq_filter", [None, ".id"])
async def test_continuation_reassembles_the_once_written_prompt(pair, jq_filter):
    def routes():
        return {("POST", T + "/prompts"): created("large")}

    async with pair(BUILD, routes) as run:
        body = {"name": "Long prompt", "prompt": "word " * (ops.ANSWER_MAX_CHARS // 4)}
        (reply,) = await run.donor.call_tool("create_prompt", body)
        donor = json.loads(reply.text)
        first = await tool(
            run.client,
            run.grant,
            "POST",
            T + "/prompts",
            body,
            jq_filter=jq_filter,
            body_limit=1,
        )
        candidate = first["body"]
        assert first["status_code"] == 200
        assert candidate["truncated"] and candidate["next_offset"] is not None
        for name, initial in [("donor", donor), ("candidate", candidate)]:
            page = initial
            pieces = [page["part"]]
            while page["next_offset"] is not None:
                args = {
                    "continuation": page["continuation"],
                    "offset": page["next_offset"],
                }
                if name == "donor":
                    (part,) = await run.donor.call_tool("get_answer_part", args)
                    page = json.loads(part.text)
                else:
                    response = await tool(
                        run.client,
                        run.grant,
                        "POST",
                        ACTION_PREFIX + "get_answer_part",
                        args,
                        jq_filter=jq_filter,
                        save_to_tmpfile=True,
                    )
                    assert response["status_code"] == 200
                    page_file = Path(response["body_path"])
                    assert page_file.parent == run.grant.saved_files_dir
                    page = json.loads(page_file.read_text())
                pieces.append(page["part"])
            assert json.loads("".join(pieces))["prompt"] == body["prompt"]
        for kiln in (run.donor_kiln, run.job_kiln):
            assert len(kiln.calls) == 1
        assert (
            await run.candidate(
                "get_answer_part", {"continuation": donor["continuation"], "offset": 0}
            )
        )["status_code"] == 403
    assert run.grant.evidence.total_calls == len(pieces) + 1
    assert run.grant.evidence.failed_calls == 1


def add_library(reg):
    document = reg.project_path / "documents" / "doc - Handbook"
    extract = document / "extractions" / "x"
    extract.mkdir(parents=True)
    (document / "document.kiln").write_text(
        json.dumps(
            {"id": "doc", "name": "Handbook", "kind": "document", "tags": ["manual"]}
        )
    )
    (extract / "extraction.kiln").write_text(
        json.dumps(
            {
                "id": "x",
                "extractor_config_id": "extractor",
                "output": {"path": "notes.md"},
            }
        )
    )
    (extract / "notes.md").write_text("A library of gardening notes for beginners.")


def rag_routes():
    stored = {**RAG, "id": "new-rag"}
    completed = {
        "total_document_count": 1,
        "total_document_completed_count": 1,
        "total_chunk_count": 3,
        "total_chunk_completed_count": 3,
    }

    def archive(query, body):
        stored.update(body)
        return stored

    return {
        ("GET", P + "/extractor_configs"): [{"id": "extractor"}],
        ("GET", P + "/embedding_configs"): [{"id": "embedding"}],
        ("GET", P + "/chunker_configs"): [
            {"id": "chunker", "chunker_type": "fixed_window"}
        ],
        ("GET", P + "/vector_store_configs"): [{"id": "store"}],
        ("POST", P + "/rag_configs/create_rag_config"): created("new-rag"),
        ("GET", P + "/rag_configs/new-rag/run"): "data: "
        + json.dumps(completed)
        + "\n\n",
        ("POST", P + "/rag_configs/progress"): {"new-rag": completed},
        ("GET", P + "/rag_configs/new-rag"): stored,
        ("PATCH", P + "/rag_configs/new-rag"): archive,
    }


RAG_CREATE = {
    "name": "Manual",
    "tool_name": "search_manual",
    "tool_description": "Search gardening notes.",
    "extractor_config_id": "extractor",
    "chunker_config_id": "chunker",
    "embedding_config_id": "embedding",
    "vector_store_config_id": "store",
    "tags": ["manual"],
}


async def test_rag_create_reindex_archive_ownership_and_index_state(pair):
    async with pair(BUILD, rag_routes, add_library) as run:
        made = await run.compare("create_rag_config", RAG_CREATE)
        assert made["index"]["complete"] and made["paid_documents"] == 1
        rid = made["rag_config"]["id"]
        assert (
            await run.compare("index_rag_config", {"id": rid}, check_requests=False)
        )["complete"]
        assert (await run.compare("archive_rag_config", {"id": rid}))["is_archived"]
        count = len(run.job_kiln.calls)
        for op in ("archive_rag_config", "index_rag_config"):
            assert (await run.candidate(op, {"id": "rag"}))["status_code"] == 403
        assert len(run.job_kiln.calls) == count


async def test_legacy_owned_tool_archives_and_python_refusal(pair):
    def prepare(reg):
        record = {
            "id": "code_tool:code",
            "kind": "code_tool",
            "split": "meta",
            "eval_id": "",
        }
        (reg.run_dir / ops.CREATED_FILE).write_text(json.dumps(record) + "\n")

    def routes():
        return {
            ("POST", P + "/code_tools/code/archive"): {
                "id": "code",
                "is_archived": True,
            },
            ("GET", P + "/add_code_trust"): {"trusted": True},
            ("POST", P + "/add_code_trust"): {},
        }

    async with pair(BUILD, routes, prepare) as run:
        await run.compare("archive_code_tool", {"id": "code"})
        donor, candidate = await run.outputs("trust_code_tools", {})
        assert donor == candidate == {"ok": True}
        assert run.donor_kiln.calls[-1][:2] == ("POST", P + "/add_code_trust")
        assert run.job_kiln.calls[-1][:2] == ("GET", P + "/add_code_trust")
        count = len(run.job_kiln.calls)
        for operation in ("create_code_tool", "test_code_tool"):
            assert operation not in run.grant.actions
            response = await run.candidate(operation, {})
            assert response["status_code"] == 403
        assert len(run.job_kiln.calls) == count


async def test_install_export_and_archive_skill_files(pair):
    from kiln_harness_tuner.skill_installer.mcp_server import build_server

    async with pair(BUILD) as run:
        sidecars = []
        file_lists = []
        names = []
        for reg in (run.donor_reg, run.job_reg):
            source = reg.scratch_dir / "source"
            refs = source / "references"
            refs.mkdir(parents=True)
            (source / "SKILL.md").write_text(
                "---\nname: fruit-count\ndescription: Count the fruit.\n---\nReturn the fruit count.\n"
            )
            (refs / "labels.md").write_text("apple\npear\n")
            args = {
                "bundle_path": str(source),
                "provenance_notes": "The counts need consistent labels.",
                "derived_from_ids": [],
            }
            installer = build_server(reg.project_path, reg.scratch_dir)

            async def invoke(op, args):
                if reg is run.donor_reg:
                    (text,) = await installer.call_tool(op, args)
                    assert isinstance(text, TextContent)
                    return json.loads(text.text)
                response = await run.candidate(op, args)
                assert response["status_code"] == 200
                return json.loads(Path(response["body_path"]).read_text())

            installed = await invoke("install_skill_bundle", args)
            assert (
                installed["ok"]
                and installed["tool_id"] == "kiln_tool::skill::" + installed["skill_id"]
            )
            names.append(installed["skill_name"])
            (sidecar,) = (reg.project_path / "skills").glob("*/skill.kiln")
            stored = json.loads(sidecar.read_text())
            assert stored["id"] == installed["skill_id"]
            sidecars.append(
                {k: v for k, v in stored.items() if k not in {"id", "created_at"}}
            )
            dest = reg.scratch_dir / "export"
            export_args = {"skill_id": installed["skill_id"], "dest_path": str(dest)}
            result = await invoke("export_skill_bundle", export_args)
            assert result["ok"] and Path(result["path"]) == dest
            file_lists.append(sorted(result["files"]))
            assert {
                str(f.relative_to(dest)): f.read_bytes()
                for f in dest.rglob("*")
                if f.is_file()
            } == {
                str(f.relative_to(source)): f.read_bytes()
                for f in source.rglob("*")
                if f.is_file()
            }
            assert not (await invoke("export_skill_bundle", export_args))["ok"]
            # Each installation mints its own ID. Compare the archive of each
            # install and its actual PATCH body, using that lane's generated ID.
            kid = installed["skill_id"]
            kiln = run.donor_kiln if reg is run.donor_reg else run.job_kiln
            kiln.routes["PATCH", P + "/skills/" + kid] = {
                "id": kid,
                "is_archived": True,
            }
            if reg is run.donor_reg:
                (text,) = await run.donor.call_tool("archive_skill", {"id": kid})
                archived = json.loads(text.text)
            else:
                response = await run.candidate("archive_skill", {"id": kid})
                assert response["status_code"] == 200
                archived = json.loads(Path(response["body_path"]).read_text())
            assert archived["id"] == kid and archived["is_archived"]
            assert kiln.calls[-1] == (
                "PATCH",
                P + "/skills/" + kid,
                [],
                {"is_archived": True},
            )
        assert names == ["fruit-count", "fruit-count"] and sidecars[0] == sidecars[1]
        assert file_lists[0] == file_lists[1] == ["SKILL.md", "references/labels.md"]


async def test_trusted_repeat_clone_cannot_become_the_build_jobs_parent(pair):
    from kiln_harness_tuner.noise import create_clone
    from kiln_harness_tuner.repeats import REPEAT_NAME_PREFIX, clone_refusal

    def routes():
        configs = [RC]

        def add(query, body):
            clone = {"id": "repeat", **body}
            configs.append(clone)
            return clone

        return {("GET", T + "/run_configs"): configs, ("POST", T + "/run_configs"): add}

    async with pair(BUILD, routes) as run:
        for kiln in (run.donor_kiln, run.job_kiln):
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(kiln.respond)
            ) as api:
                ctx = trusted_context(api, run.job_reg.project_path)
                clone = await create_clone(
                    ctx, "parent", REPEAT_NAME_PREFIX + "fruit", "Measure a second time"
                )
                assert clone == "repeat" and await clone_refusal(ctx, clone)
                posted = next(
                    body for method, path, _, body in kiln.calls if method == "POST"
                )
                assert posted["run_config_properties"] == PROPS and posted[
                    "provenance"
                ]["derived_from_ids"] == ["parent"]
        donor, candidate = await run.outputs("list_run_configs", {})
        assert [rc["id"] for rc in donor] == ["parent", "repeat"]
        assert [rc["id"] for rc in candidate] == ["parent"]
        assert (await run.candidate("get_run_config", {"id": "repeat"}))[
            "status_code"
        ] == 403
        assert (
            await run.candidate(
                "create_run_config",
                {
                    "name": "Invalid parent",
                    "run_config_properties": PROPS,
                    "provenance": {"derived_from_ids": ["repeat"]},
                },
            )
        )["status_code"] == 403
        assert [c[0] for c in run.job_kiln.calls].count("POST") == 1


# Mutually exclusive counts of operations in the pinned registry. Installer
# grants are separate. Python creation and testing remain unavailable until
# Kiln provides a job-confined executor.
WORKFLOWS = {
    "eval_lifecycle": {
        "create_spec",
        "create_eval",
        "add_eval_items",
        "create_eval_config",
        "set_current_eval_config",
        "test_judge",
        "run_train_eval",
    },
    "build": {
        "create_run_config",
        "create_prompt",
        "rename_run_config",
        "create_sub_agent",
        "run_task",
        "get_task_run",
    },
    "memory": {"memory_create", "memory_update", "record_external_defect"},
    "traces": {"get_train_results", "get_failure_cards"},
    "continuation": {"get_answer_part"},
    "index": {"create_rag_config", "index_rag_config", "archive_rag_config"},
    "owned_archives": {"archive_code_tool", "archive_skill", "trust_code_tools"},
}
UNSUPPORTED_PYTHON = {"create_code_tool", "test_code_tool"}
# donor registered, candidate native, candidate private, separate installer.
JOBS = {
    "preflight": (1, 1, 0, 0),
    "describe_eval": (7, 3, 4, 0),
    "batch_plan": (36, 15, 21, 0),
    BUILD: (51, 16, 33, 2),
    "probe": (35, 13, 20, 1),
    "analyze_experiment_results": (34, 15, 19, 0),
    "promote_best": (10, 3, 7, 0),
    "report_writer": (8, 2, 6, 0),
    "baseline_review": (21, 10, 11, 0),
    EVAL: (24, 4, 18, 0),
}


@pytest.mark.parametrize("job", JOBS)
async def test_issued_job_inventory_and_readonly_lookups(pair, job):
    workflow_ops = set.union(*WORKFLOWS.values())
    assert len(READS) == 35 and len(workflow_ops) == 25 and len(UNSUPPORTED_PYTHON) == 2
    assert set(READS) | workflow_ops | UNSUPPORTED_PYTHON == set(ops.OPS)
    scope = JobScope(
        item_key="issue",
        baseline_config_id="parent",
        parents=["parent"],
        configs=["parent"],
        evals=["eval"],
        specs=["spec"],
        items=["one", "two"],
        samples={"eval": ["one", "two"]},
        max_drives=1,
    )
    async with pair(job, scope=scope) as run:
        donor_names = {tool.name for tool in await run.donor.list_tools()}
        granted = set(run.grant.actions)
        native = granted & NATIVE.keys()
        private = (granted & ops.OPS.keys()) - native
        installer = granted - ops.OPS.keys()
        assert (len(donor_names), len(native), len(private), len(installer)) == JOBS[
            job
        ]
        assert native | private == donor_names - UNSUPPORTED_PYTHON
        for op in granted:
            schema = await run.schema(op)
            assert schema["response_body"]
        refused = next(name for name in ops.OPS if name not in granted)
        assert (
            await tool(
                run.client, run.grant, "GET", ACTION_PREFIX + refused + "/schema"
            )
        )["status_code"] == 403
        if job in {
            "preflight",
            "describe_eval",
            "promote_best",
            "report_writer",
            "baseline_review",
        }:
            for op in sorted(donor_names & READS.keys()):
                await run.compare(
                    op, READS[op][1], check_requests=op != "get_eval_config"
                )


async def test_index_and_search_refuse_heldout_document_before_execution(pair):
    def prepare(reg):
        task = Task.from_id_and_parent_path("task", reg.project_path / "project.kiln")
        Eval(
            parent=task,
            name="Fruit quality",
            output_scores=[
                EvalOutputScore(name="Accuracy", type=TaskOutputRatingType.pass_fail)
            ],
            splits={
                s: EvalInputSplit(filter_id="tag::" + s + "_items")
                for s in ("train", "val", "test")
            },
        ).save_to_file()
        heldout = "The garden bags hold yellow apples from the western orchard."
        EvalInput(
            parent=task,
            tags=["val_items"],
            data=SingleTurnEvalInputData(user_message=UserMessage(text=heldout)),
        ).save_to_file()
        add_library(reg)
        (extract,) = reg.project_path.glob("documents/*/extractions/*/notes.md")
        extract.write_text("Reference notes. " + heldout)

    async with pair(BUILD, rag_routes, prepare) as run:
        for op, args in [
            ("create_rag_config", RAG_CREATE),
            ("rag_search", {"id": "rag", "query": "apples"}),
        ]:
            (donor,) = await run.donor.call_tool(op, args)
            assert "error" in json.loads(donor.text)
            assert (await run.candidate(op, args))["status_code"] == 403
        for kiln in (run.job_kiln, run.donor_kiln):
            assert all(method == "GET" for method, _, _, _ in kiln.calls)
            assert all(not path.endswith("/run") for _, path, _, _ in kiln.calls)


async def test_compiled_transform_can_fail_on_real_train_inputs(pair):
    async with pair(BUILD) as run:
        result = await run.compare(
            "validate_input_transform", {"template": "{{ input['missing'].quantity }}"}
        )
        assert result["valid"] and result["applies"]
        assert {r["item_id"] for r in result["render_failures"]} == {"one", "two"}
        assert result["render_failure_count"] == 2


async def test_catalog_prices_and_policy_are_loaded_from_the_registered_run(pair):
    from kiln_harness_tuner.model_catalog import (
        Catalog,
        CatalogEntry,
        CatalogModel,
        Source,
        write_catalog,
    )

    def prepare(reg):
        entry = CatalogEntry(
            provider="openai",
            provider_model_id="test/fixture",
            input_price=0.75,
            output_price=None,
        )
        model = CatalogModel(
            model="fixture", display_name="Fruit model", entries=[entry]
        )
        write_catalog(
            reg.run_dir,
            Catalog(
                kiln=Source(state="ok"), models_dev=Source(state="ok"), models=[model]
            ),
        )
        (reg.run_dir / "model_policy.json").write_text(
            json.dumps({"deny": [{"provider": "openai", "model": "fixture"}]})
        )

    async with pair(PLAN, prepare=prepare) as run:
        result = await run.compare(
            "get_model_details", {"model": "fixture", "provider": "openai"}
        )
        schema = await run.schema("get_model_details")
        validator = Draft202012Validator(schema["body"])
        assert validator.is_valid({"model": "fixture", "provider": "openai"})
        bad = {"model_name": "fixture"}
        assert not validator.is_valid(bad)
        assert (await run.candidate("get_model_details", bad))["status_code"] == 422
        (provider,) = result["providers"]
        assert provider["input_price"] == 0.75 and provider["output_price"] is None
        assert provider["status"] != "ready"
        ready = await run.compare("list_models", {})
        assert ready["models"] == []
        listed = await run.compare(
            "list_models", {"limit": 3, "include_not_available": True}
        )
        filtered = await tool(
            run.client,
            run.grant,
            "POST",
            ACTION_PREFIX + "list_models",
            {"limit": 3, "include_not_available": True},
            jq_filter=".models | sort_by(.model) | map({model, display_name})",
        )
        assert filtered["body"] == [
            {"model": row["model"], "display_name": row["display_name"]}
            for row in sorted(listed["models"], key=lambda row: row["model"])
        ]
        assert filtered["body"]


async def test_aggregate_tables_preserve_thin_evidence_and_scope(pair):
    def prepare(reg):
        table = {
            "rc_id": "parent",
            "experiment_memory_id": "issue",
            "per_eval": [],
            "ineligible": True,
            "skipped": ["missing score"],
            "unverified": "One changed item",
        }
        (reg.run_dir / ops.VAL_SUMMARY_FILE).write_text(
            json.dumps({"candidates": [table, {**table, "rc_id": "unassigned"}]})
        )

    async with pair("promote_best", prepare=prepare) as run:
        donor, candidate = await run.outputs("get_val_summary", {})
        schema = (await run.schema("get_val_summary"))["response_body"]
        Draft202012Validator(schema).validate(candidate)
        assert "per_eval" in schema["$defs"]["CandidateValTable"]["required"]
        assert [c["rc_id"] for c in donor["candidates"]] == ["parent", "unassigned"]
        assert candidate["candidates"] == donor["candidates"][:1]
        (row,) = candidate["candidates"]
        assert row["unverified"] == "One changed item" and row["ineligible"]
        assert run.job_kiln.calls == []
