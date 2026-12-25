import ast
import inspect
import json
import re
import textwrap
from pathlib import Path

import httpx
import pytest
from fastapi import Depends, FastAPI, Response
from fastapi.routing import APIRoute
from kiln_server.access import ROLES
from kiln_server.access.guard import ROLE_HEADER, role_guard
from kiln_server.utils.agent_checks import route_eval_data, route_roles

from app.desktop.desktop_server import make_app

# The endpoints that agents may not call over Kiln's MCP server. Adding or
# removing a row is a policy change: the Kiln skill tells agents what to do
# instead for each blocked capability, so it must agree with this list.
PRIVATE_WRITES = {
    ("POST", "/api/projects/{project_id}/rag_configs/{rag_config_id}/run_checked"),
    ("POST", "/api/projects/{project_id}/code_tools/save_tested"),
}
EXPECTED_NO_MCP: frozenset[tuple[str, str]] = frozenset(
    {
        *PRIVATE_WRITES,
        ("POST", "/api/projects/{project_id}/tasks/{task_id}/archive_tuner_config"),
        ("GET", "/api/git_sync/oauth/status/{state}"),
        ("POST", "/api/git_sync/oauth/start"),
        ("GET", "/api/git_sync/oauth/callback"),
        ("GET", "/api/git_sync/oauth/authorize"),
        ("POST", "/api/git_sync/test_access"),
        ("POST", "/api/git_sync/list_branches"),
        ("POST", "/api/git_sync/clone"),
        ("POST", "/api/git_sync/test_write_access"),
        ("POST", "/api/git_sync/scan_projects"),
        ("POST", "/api/git_sync/rename_clone"),
        ("POST", "/api/git_sync/save_config"),
        ("GET", "/api/git_sync/config/{project_id}"),
        ("PATCH", "/api/git_sync/config/{project_id}"),
        ("DELETE", "/api/git_sync/config/{project_id}"),
        ("GET", "/api/select_kiln_file"),
        ("GET", "/api/mcp/info"),
        ("POST", "/api/chat"),
        ("POST", "/api/chat/execute-tools"),
        ("GET", "/api/jobs/events"),
        ("POST", "/api/provider/create_kiln_copilot_api_key"),
        ("POST", "/api/settings"),
        ("POST", "/api/open_logs"),
        ("POST", "/api/open_project_folder/{project_id}"),
        (
            "POST",
            "/api/projects/{project_id}/documents/{document_id}/open_enclosing_folder",
        ),
        ("POST", "/api/projects/{project_id}/skills/{skill_id}/open_enclosing_folder"),
        ("GET", "/api/projects/{project_id}/documents/{document_id}/download"),
        ("POST", "/api/provider/connect_api_key"),
        ("POST", "/api/provider/disconnect_api_key"),
        ("POST", "/api/provider/openai_compatible"),
        ("DELETE", "/api/provider/openai_compatible"),
        ("POST", "/api/projects/{project_id}/add_code_trust"),
        ("GET", "/api/projects/{project_id}/tasks/{task_id}/run_configs/comparison"),
        (
            "GET",
            "/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/changed_cases",
        ),
        (
            "GET",
            "/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/changed_cases/counts",
        ),
        (
            "GET",
            "/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/eval_config/{eval_config_id}/eval_run/{eval_run_id}/result",
        ),
    }
)

PROJECT = "/api/projects/{project_id}"
TASK = PROJECT + "/tasks/{task_id}"

SHARED = {
    ("GET", "/ping"),
    ("GET", TASK),
    ("GET", TASK + "/run_configs"),
    ("GET", TASK + "/evals"),
    ("GET", TASK + "/evals/{eval_id}"),
    ("GET", PROJECT + "/memories"),
    ("GET", PROJECT + "/memories/by_ids"),
    ("GET", PROJECT + "/memories/summary"),
}
TRAIN = {
    ("GET", TASK + "/prompts"),
    ("GET", TASK + "/gen_prompt/{prompt_id}"),
    ("GET", TASK + "/evals/{eval_id}/eval_config/{eval_config_id}"),
    ("GET", TASK + "/specs"),
    ("GET", TASK + "/specs/{spec_id}"),
    ("GET", PROJECT + "/code_tools/{code_tool_id}"),
    ("GET", PROJECT + "/skills/{skill_id}"),
    ("GET", PROJECT + "/skills/{skill_id}/content"),
    ("GET", PROJECT + "/available_tools"),
    ("GET", PROJECT + "/openenv_servers"),
    ("GET", PROJECT + "/openenv_servers/{openenv_server_id}/tools"),
    ("GET", PROJECT + "/tool_servers/{tool_server_id}/tools"),
    ("GET", TASK + "/tools/{tool_id}/definition"),
    (
        "GET",
        TASK
        + "/evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/results",
    ),
    ("GET", TASK + "/eval_inputs"),
    ("GET", TASK + "/eval_inputs/{eval_input_id}"),
    ("GET", TASK + "/runs/{run_id}/trace_text"),
}
BUILD_AND_PLAN = {
    ("GET", PROJECT + "/code_tools"),
    ("GET", PROJECT + "/skills"),
    ("GET", PROJECT + "/rag_configs"),
    ("GET", PROJECT + "/rag_configs/{rag_config_id}"),
    ("POST", PROJECT + "/rag_configs/{rag_config_id}/search"),
    ("GET", PROJECT + "/documents"),
    ("GET", PROJECT + "/tool_servers/{tool_server_id}/config"),
    ("GET", TASK + "/runs/{run_id}"),
    ("GET", "/api/model_info/models"),
    ("GET", "/api/model_info/model_details"),
    ("GET", "/api/model_info/providers"),
    ("POST", PROJECT + "/memories"),
    ("PATCH", PROJECT + "/memories/{memory_id}"),
}
BUILD = {
    ("GET", PROJECT + "/skills/{skill_id}/files"),
    ("GET", PROJECT + "/skills/{skill_id}/files/{path:path}"),
    ("POST", "/api/jobs/wait"),
    ("GET", "/api/jobs/{id}"),
    ("POST", TASK + "/run_configs"),
    ("PATCH", TASK + "/run_configs/{run_config_id}"),
    ("POST", TASK + "/prompts"),
    ("POST", PROJECT + "/code_tools/{code_tool_id}/archive"),
    ("PATCH", PROJECT + "/skills/{skill_id}"),
    ("POST", PROJECT + "/skills/from_bundle"),
    ("POST", "/api/jobs/evals/run"),
    ("POST", "/api/jobs/evals/run_batch"),
}
VAL = {
    ("POST", "/api/statistics"),
    ("GET", TASK + "/evals/{eval_id}/eval_config/{eval_config_id}/score_summary"),
    ("GET", TASK + "/eval_results_summary"),
    ("GET", TASK + "/run_configs/{run_config_id}/eval_scores"),
    ("GET", TASK + "/run_configs/eval_scores"),
    (
        "GET",
        TASK
        + "/evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/paired_comparison",
    ),
}
EXPECTED_TUNER = {
    "tuner_build": SHARED | TRAIN | BUILD_AND_PLAN | BUILD,
    "tuner_plan": SHARED | TRAIN | BUILD_AND_PLAN,
    "tuner_review": SHARED | TRAIN,
    "tuner_val": SHARED | VAL,
}

EXPECTED_MARKS = {
    ("DELETE", PROJECT + "/memories/{memory_id}"): "memory",
    ("GET", "/api/download_dataset_jsonl"): "bulk",
    ("GET", PROJECT + "/memories"): "memory",
    ("GET", PROJECT + "/memories/by_ids"): "memory",
    ("GET", PROJECT + "/memories/summary"): "memory",
    ("GET", TASK + "/eval_inputs"): "items",
    ("GET", TASK + "/eval_inputs/{eval_input_id}"): "item",
    ("GET", TASK + "/eval_results_summary"): "numbers",
    (
        "GET",
        TASK
        + "/evals/{eval_id}/eval_config/{eval_config_id}/eval_run/{eval_run_id}/judge_trace",
    ): "item",
    (
        "GET",
        TASK
        + "/evals/{eval_id}/eval_config/{eval_config_id}/eval_run/{eval_run_id}/result",
    ): "item",
    (
        "GET",
        TASK + "/evals/{eval_id}/eval_config/{eval_config_id}/run_comparison",
    ): "numbers",
    (
        "GET",
        TASK
        + "/evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/changed_cases",
    ): "rows",
    (
        "GET",
        TASK
        + "/evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/changed_cases/counts",
    ): "numbers",
    (
        "GET",
        TASK
        + "/evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/paired_comparison",
    ): "numbers",
    (
        "GET",
        TASK
        + "/evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/results",
    ): "rows",
    (
        "GET",
        TASK + "/evals/{eval_id}/eval_config/{eval_config_id}/score_summary",
    ): "numbers",
    ("GET", TASK + "/run_configs/comparison"): "numbers",
    ("GET", TASK + "/run_configs/eval_scores"): "numbers",
    ("GET", TASK + "/run_configs/{run_config_id}/eval_detectability"): "numbers",
    ("GET", TASK + "/run_configs/{run_config_id}/eval_scores"): "numbers",
    ("GET", TASK + "/runs"): "exclude",
    ("GET", TASK + "/runs/{run_id}"): "item",
    ("GET", TASK + "/runs/{run_id}/chain"): "item",
    ("GET", TASK + "/runs/{run_id}/feedback"): "item",
    ("GET", TASK + "/runs/{run_id}/openenv_session"): "item",
    ("GET", TASK + "/runs/{run_id}/trace_text"): "item",
    ("GET", TASK + "/runs_summaries"): "exclude",
    ("PATCH", PROJECT + "/memories/{memory_id}"): "memory",
    ("PATCH", TASK + "/eval_inputs/{eval_input_id}"): "item",
    ("PATCH", TASK + "/runs/{run_id}"): "item",
    ("POST", PROJECT + "/memories"): "memory",
    ("POST", PROJECT + "/rag_configs/{rag_config_id}/search"): "rag",
    ("POST", TASK + "/eval_builder/judge_traces"): "bulk",
    ("POST", TASK + "/run"): "item",
    ("POST", TASK + "/runs/{run_id}/feedback"): "item",
    ("POST", TASK + "/runs/{run_id}/generate_repair"): "item",
    ("POST", TASK + "/runs/{run_id}/save_repair"): "item",
}


@pytest.fixture(scope="module")
def app():
    return make_app()


@pytest.fixture(scope="module")
def operations(app):
    return {
        (method, route.path): route
        for route in app.routes
        if isinstance(route, APIRoute)
        and (route.path == "/ping" or route.path.startswith("/api/"))
        for method in route.methods
    }


def test_every_role_has_its_exact_route_map(operations):
    declarations = {key: route_roles(r.openapi_extra) for key, r in operations.items()}
    assert {key for key, value in declarations.items() if value is None} == set()
    assert {key for key, value in declarations.items() if not value} == EXPECTED_NO_MCP
    for role in ROLES:
        expected = EXPECTED_TUNER.get(role, operations.keys() - EXPECTED_NO_MCP)
        assert {
            key for key, value in declarations.items() if value and role in value
        } == expected
    assert all(
        key in EXPECTED_NO_MCP
        for key in operations
        if key[1].startswith("/api/git_sync/")
    )


def test_each_eval_data_rule_is_declared(operations):
    assert {
        (method, path): mark.value
        for (method, path), route in operations.items()
        if (mark := route_eval_data(route.openapi_extra))
    } == EXPECTED_MARKS


@pytest.fixture(scope="module")
def stub_app(operations):
    app = FastAPI(dependencies=[Depends(role_guard)])

    async def allowed():
        return Response(status_code=204)

    for (method, path), route in operations.items():
        app.add_api_route(
            path, allowed, methods=[method], openapi_extra=route.openapi_extra
        )
    return app


@pytest.mark.parametrize("role", [None, *ROLES])
async def test_guard_against_every_operation(stub_app, operations, role):
    headers = {} if role is None else {ROLE_HEADER: role}
    allowed = (
        set(operations)
        if role is None
        else EXPECTED_TUNER.get(role, operations.keys() - EXPECTED_NO_MCP)
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=stub_app), base_url="http://kiln"
    ) as client:
        for method, path in operations:
            response = await client.request(
                method, re.sub(r"\{[^}]+\}", "example", path), headers=headers
            )
            assert response.status_code == (
                204 if (method, path) in allowed else 403
            ), (method, path, role, response.text)
            if response.status_code == 403:
                assert (
                    f'{method} {path} is not in the role "{role}"'
                    in response.json()["detail"]
                )


def test_real_app_uses_guard(app):
    assert any(dep.dependency is role_guard for dep in app.router.dependencies)


def test_agent_policies_are_unchanged_by_the_block(app):
    operations = {
        (method.upper(), path): op
        for path, methods in app.openapi()["paths"].items()
        for method, op in methods.items()
    }
    assert not PRIVATE_WRITES.intersection(operations)
    agent_policies = {
        row: operations[row]["x-agent-policy"]
        for row in EXPECTED_NO_MCP - PRIVATE_WRITES
    }
    assert agent_policies.pop(("GET", "/api/jobs/events")) == {
        "permission": "allow",
        "requires_approval": False,
    }
    open_logs = agent_policies.pop(("POST", "/api/open_logs"))
    assert open_logs["permission"] == "allow"
    assert open_logs["requires_approval"] is True
    assert all(
        policy == {"permission": "deny", "requires_approval": False}
        for policy in agent_policies.values()
    )


def test_annotations_match_live_operations(app, tmp_path):
    from kiln_server.utils.agent_checks import dump_annotations

    source = tmp_path / "schema.json"
    output = tmp_path / "annotations"
    source.write_text(json.dumps(app.openapi()))
    assert dump_annotations.dump_annotations(str(source), str(output)) == 0
    committed = Path(dump_annotations.__file__).with_name("annotations")
    for annotation in output.iterdir():
        assert annotation.read_bytes() == (committed / annotation.name).read_bytes()


def test_declared_eval_data_handlers_enforce_the_rule(operations):
    from kiln_server.access.eval_access import eval_access

    methods = {
        "rows": {"require_rows"},
        "item": {"require_item"},
        "items": {"require_items"},
        "exclude": {"require_excluded_splits"},
        "bulk": {"require_no_withheld_items"},
        "numbers": {"require_numbers"},
        "rag": {"require_safe_retrieval"},
        "memory": {"hidden_memory_tags", "require_writable_tags"},
    }
    for key, mark in EXPECTED_MARKS.items():
        route = operations[key]
        assert any(dep.call is eval_access for dep in route.dependant.dependencies), key
        tree = ast.parse(textwrap.dedent(inspect.getsource(route.endpoint)))
        calls = {
            node.func.attr
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        }
        assert methods[mark] & calls, key


# These writes return the caller's input or a newly generated sample. The batch
# status route reports samples generated from the batch job's submitted inputs.
UNMARKED_ITEM_RESPONSES = {
    ("POST", TASK + tail)
    for tail in (
        "/runs",
        "/eval_inputs",
        "/generate_categories",
        "/generate_inputs",
        "/generate_sample",
        "/save_sample",
        "/generate_qna",
        "/save_qna_pair",
    )
} | {("GET", TASK + "/generate_outputs_batch/{job_id}")}


def test_routes_that_return_eval_records_have_a_rule(app):
    spec = app.openapi()
    components = spec["components"]["schemas"]
    records = {
        "TaskRun",
        "TaskRun-Output",
        "EvalInput",
        "EvalRun",
        "RunSummary",
        "ScoreSummary",
        "Memory",
        "MemoryListing",
    }

    def referenced_models(value, seen):
        if isinstance(value, list):
            for child in value:
                referenced_models(child, seen)
        elif isinstance(value, dict):
            for key, child in value.items():
                if key == "$ref":
                    name = child.rsplit("/", 1)[-1]
                    if name not in seen:
                        seen.add(name)
                        referenced_models(components[name], seen)
                else:
                    referenced_models(child, seen)

    unmarked = set()
    for path, routes in spec["paths"].items():
        for method, op in routes.items():
            assert op.get("tags"), (method, path)
            seen = set()
            for status, response in op["responses"].items():
                if status.startswith("2"):
                    referenced_models(response, seen)
            if records & seen and not route_eval_data(op):
                unmarked.add((method.upper(), path))
    assert unmarked == UNMARKED_ITEM_RESPONSES
