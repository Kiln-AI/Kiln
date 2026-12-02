"""Exercise the same registration and MCP HTTP transports as a real job."""

import asyncio
import json
import os
import re
from importlib.resources import files
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI, Request
from kiln_ai.datamodel import Project, Task
from kiln_ai.memory.memory_store import MemoryStore
from kiln_mcp_server import build_kiln_mcp_server, mcp_routes

from app.desktop.studio_server.services.tuner_job_actions import ACTION_PREFIX, NATIVE
from app.desktop.studio_server.services.tuner_job_control import TunerJobControl
from kiln_harness_tuner.gateway import ops
from kiln_harness_tuner.gateway.ops import OPS, ROLE_OPS
from kiln_harness_tuner.gateway.trainset import FILE_NAME, TrainSet
from kiln_harness_tuner.generality import parent_trace_files, trace_copies
from kiln_harness_tuner.job_connection import JobRegistration, JobScope, bind_job

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(os.name != "posix", reason="POSIX owner control socket"),
]


def registration(root: Path, job: str) -> JobRegistration:
    run = root / "run"
    reg = JobRegistration(
        scope=JobScope(
            item_key="item",
            baseline_config_id="parent",
            parents=["parent"],
            configs=["parent"],
            evals=["eval"],
            specs=[],
            items=[],
            samples={},
            max_drives=1,
        ),
        job=job,
        project_id="project",
        task_id="task",
        run_dir=run,
        project_path=root / "project",
        scratch_dir=run / "jobs" / job,
        traces_dir=run / "scratch" / "traces",
        eval_build_enabled=job == "eval_build",
    )
    for path in (reg.run_dir, reg.project_path, reg.scratch_dir, reg.traces_dir):
        path.mkdir(parents=True, exist_ok=True)
    project_file = reg.project_path / "project.kiln"
    if not project_file.is_file():
        project = Project(id=reg.project_id, name="Fixture", path=project_file)
        project.save_to_file()
        Task(
            id=reg.task_id, parent=project, name="Fixture task", instruction="Read."
        ).save_to_file()
    TrainSet().write(run / FILE_NAME)
    return reg


async def rpc(client, path, token, method, params=None):
    response = await client.post(
        path,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json, text/event-stream",
        },
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
    )
    if response.status_code != 200:
        return response.status_code
    msg = json.loads(
        next(
            line[6:] for line in response.text.splitlines() if line.startswith("data: ")
        )
    )
    return msg["result"]


async def tool(client, grant, method, path, body=None, **kwargs):
    args = {"method": method, "url_path": path, **kwargs}
    if body is not None:
        args["body"] = body
    result = await rpc(
        client,
        grant.endpoint,
        grant.token,
        "tools/call",
        {"name": "call_kiln_api", "arguments": args},
    )
    assert not result["isError"], result
    return json.loads(result["content"][0]["text"])


@pytest.fixture
def subject_fixture():
    return {}


@pytest.fixture
async def server(tmp_path, monkeypatch, subject_fixture):
    monkeypatch.setattr(
        "app.desktop.studio_server.services.tuner_job_control.project_from_id",
        lambda project_id: (
            Project.load_from_file(tmp_path / "project" / "project.kiln")
            if project_id == "project"
            else None
        ),
    )
    kiln = FastAPI()
    subject_fixture["app"] = kiln
    calls = []

    @kiln.get("/ping")
    def ping():
        return subject_fixture.get("ping", "pong")

    @kiln.get("/api/projects/project/tasks/task")
    def task(request: Request):
        calls.append(request.headers.get("X-Kiln-Role"))
        return {
            "id": "task",
            "name": "Assigned task",
            "extra_secret": "hidden",
            "turn_mode": subject_fixture.get("turn_mode"),
        }

    @kiln.get("/api/projects/project/tasks/task/evals/eval")
    def evaluation():
        return {
            "id": "eval",
            "current_config_id": "judge",
            "output_scores": [
                {
                    "name": "Quality",
                    "type": "pass_fail",
                    "direction": "higher_is_better",
                }
            ],
        }

    @kiln.get("/api/projects/project/tasks/task/evals/eval/eval_config/judge")
    def judge():
        return {
            "id": "judge",
            "config_type": "v2",
            "properties": {"type": "exact_match"},
        }

    @kiln.get("/api/projects/project/tasks/task/run_configs")
    def configs():
        if subject_fixture.get("config_removed"):
            return []
        return [
            {
                "id": "parent",
                "run_config_properties": {
                    "type": "kiln_agent",
                    **subject_fixture.get("properties", {}),
                    "model_name": "fixture",
                    "model_provider_name": "openai",
                    "temperature": 0.4,
                    "top_p": 0.9,
                    "thinking_level": "low",
                    "structured_output_mode": "json_mode",
                },
            }
        ]

    @kiln.post("/api/projects/project/tasks/task/run_configs")
    async def fork(request: Request):
        body = await request.json()
        return {"id": "child", **body}

    @kiln.get("/api/available_models")
    def available_models():
        return {"models": []}

    @kiln.get("/api/projects/project/memories/by_ids")
    def memories():
        return [
            {
                "id": "issue",
                "scope": "task::task",
                "overview": "Fixture issue",
                "content": "Fixture evidence",
            }
        ]

    @kiln.post("/api/projects/project/tasks/task/run")
    async def drive():
        if callback := subject_fixture.get("drive"):
            try:
                await asyncio.create_task(callback())
            except ValueError as exc:
                from fastapi import HTTPException

                raise HTTPException(403, str(exc)) from exc
        return {
            "id": "drive",
            "trace": [{"role": "assistant", "content": "Train answer."}],
            "output": {"output": "Train answer."},
        }

    @kiln.get(
        "/api/projects/project/tasks/task/evals/eval/eval_config/judge/run_config/parent/results"
    )
    def results(split: str):
        assert split == "train"
        rows = []
        for item in ("selected", "other", "heldout"):
            rows.append(
                {
                    "id": "result-" + item,
                    "eval_input_id": item,
                    "scores": {"quality": 0},
                    "input": "sample " + item,
                    "output": "the runner identified the unusual fruit in the basket",
                    "intermediate_outputs": {
                        "judge_reason": "the judge saw the secret answer from this fixture"
                    },
                    "task_run_trace": subject_fixture.get("trace_override")
                    or [
                        {
                            "role": "tool"
                            if subject_fixture.get("historical")
                            or item in subject_fixture.get("historical_items", ())
                            else "system",
                            "content": "always keep the names of the fruit in order",
                        },
                        {
                            "role": "assistant",
                            "content": "the runner identified the unusual fruit in the basket",
                        },
                    ],
                }
            )
        return {"results": rows}

    url = "http://127.0.0.1:8757"
    transport = httpx.ASGITransport(app=kiln)
    control = TunerJobControl(url, transport)
    server = build_kiln_mcp_server(
        api_app=kiln,
        app_version="test",
        host="127.0.0.1",
        port=8757,
        tmp_root=tmp_path / "shared",
        api_transport=transport,
        job_bindings=control,
    )
    kiln.router.routes.extend(mcp_routes(server))
    ready, stop = asyncio.Event(), asyncio.Event()

    async def serve():
        async with server.run():
            ready.set()
            await stop.wait()

    async with (
        asyncio.TaskGroup() as tasks,
        httpx.AsyncClient(transport=transport, base_url=url) as client,
    ):
        tasks.create_task(serve())
        await asyncio.wait_for(ready.wait(), 5)
        try:
            yield client, control.socket, calls
        finally:
            stop.set()


@pytest.mark.parametrize("job", tuple(ROLE_OPS))
async def test_job_grants_revocation_and_saved_results(tmp_path, server, job):
    client, socket, calls = server
    reg = registration(tmp_path, job)
    async with bind_job(socket, reg) as grant:
        tools = await rpc(client, grant.endpoint, grant.token, "tools/list")
        assert {tool["name"] for tool in tools["tools"]} == {
            "kiln_skill",
            "call_kiln_api",
        }
        assert await rpc(client, "/mcp/open", grant.token, "tools/list") == 403
        assert await rpc(client, grant.endpoint, "expired", "tools/list") == 403
        assert (await tool(client, grant, "GET", "/api/projects/other/tasks/task"))[
            "status_code"
        ] == 403
        assert (
            await tool(
                client,
                grant,
                "POST",
                "/api/harness_tuner/actions/rename_run_config",
                {"id": "other", "name": "new"},
            )
        )["status_code"] == 403
        path = "/ping" if job == "preflight" else "/api/projects/project/tasks/task"
        reply = await tool(client, grant, "GET", path, save_to_tmpfile=True)
        saved = Path(reply["body_path"])
        assert saved.parent == grant.saved_files_dir
        for protected in (
            reg.project_path,
            reg.run_dir,
            reg.scratch_dir,
            reg.traces_dir,
            socket.parent,
        ):
            assert not saved.is_relative_to(protected)
        if job == "preflight":
            assert json.loads(saved.read_text()) == "pong"
        else:
            data = json.loads(saved.read_text())
            assert data["id"] == "task" and "extra_secret" not in data
            assert calls == [grant.profile]
        unavailable = {"create_code_tool", "test_code_tool"}
        assert set(grant.unavailable_actions) == unavailable.intersection(ROLE_OPS[job])
        assert not unavailable.intersection(grant.actions)
        assert grant.native_routes == {
            op: (
                method,
                template.format(
                    project_id=reg.project_id, task_id=reg.task_id, id="{id}"
                ),
            )
            for op, (method, template) in NATIVE.items()
            if op in ROLE_OPS[job]
        }
        installer = "install_skill_bundle" in grant.actions
        assert installer == (job in {"probe", "create_experiment_rc"})
        for action, allowed in (
            ("install_skill_bundle", installer),
            ("export_skill_bundle", job == "create_experiment_rc"),
        ):
            if not allowed:
                assert (
                    await tool(
                        client,
                        grant,
                        "POST",
                        "/api/harness_tuner/actions/" + action,
                        {},
                    )
                )["status_code"] == 403
    assert grant.evidence.failed_calls >= 2
    assert {"method": "GET", "url_path": path} in grant.evidence.api_calls
    assert grant.evidence.total_calls >= grant.evidence.failed_calls + 1
    assert not saved.exists()
    assert await rpc(client, grant.endpoint, grant.token, "tools/list") == 403


async def test_tool_evidence_counts_each_received_call_once(
    tmp_path, server, subject_fixture
):
    client, socket, _ = server
    reg = registration(tmp_path, "preflight")
    async with bind_job(socket, reg) as grant:

        async def call(name, args):
            return await rpc(
                client,
                grant.endpoint,
                grant.token,
                "tools/call",
                {"name": name, "arguments": args},
            )

        # Discovery and a request rejected before authentication are outside the lease.
        assert (await rpc(client, grant.endpoint, grant.token, "tools/list"))["tools"]
        assert not (
            await rpc(client, "/mcp", "", "tools/call", {"name": "kiln_skill"})
        )["isError"]
        assert (
            await rpc(
                client, grant.endpoint, "invalid", "tools/call", {"name": "absent"}
            )
            == 403
        )
        skill, missing_skill, unknown, schema, ping, forbidden = await asyncio.gather(
            call("kiln_skill", {}),
            call("kiln_skill", {"path": "missing-procedure"}),
            call("unknown-tool", {}),
            call("call_kiln_api", {"method": "GET"}),
            tool(client, grant, "GET", "/ping"),
            tool(client, grant, "GET", "/api/projects/other/tasks/task"),
        )
        assert not skill["isError"] and missing_skill["isError"]
        assert unknown["isError"] and schema["isError"]
        assert ping["body"] == "pong" and forbidden["status_code"] == 403
        too_long = await call(
            "call_kiln_api", {"method": "GET", "url_path": "/ping", "body_limit": 1}
        )
        assert too_long["isError"]
        # Check the complete operation body even if the caller saves its answer.
        for body in (
            {"error": "fixture refusal"},
            {"ok": False},
            {"error": None},
            {"error": "partial", "items": []},
        ):
            subject_fixture["ping"] = body
            saved = await tool(client, grant, "GET", "/ping", save_to_tmpfile=True)
            assert saved["status_code"] == 200
            assert json.loads(Path(saved["body_path"]).read_text()) == body

    assert grant.evidence.call_observer_version == 1
    assert grant.evidence.total_calls == 11
    assert grant.evidence.failed_calls == 7
    assert grant.evidence.skill_reads == ["SKILL.md"]
    assert grant.evidence.api_calls == [{"method": "GET", "url_path": "/ping"}]


async def test_job_filter_only_sees_scoped_fields_and_saves_filtered_result(
    tmp_path, server
):
    client, socket, _ = server
    reg = registration(tmp_path, "probe")
    path = "/api/projects/project/tasks/task"
    async with bind_job(socket, reg) as grant:
        saved = await tool(
            client,
            grant,
            "GET",
            path,
            jq_filter="{id, extra_secret}",
            save_to_tmpfile=True,
        )
        target = Path(saved["body_path"])
        assert target.parent == grant.saved_files_dir
        assert json.loads(target.read_text()) == {"id": "task", "extra_secret": None}
        assert (await tool(client, grant, "GET", path, jq_filter=".id", body_limit=6))[
            "body"
        ] == "task"
        forbidden = await tool(
            client,
            grant,
            "GET",
            "/api/projects/other/tasks/task",
            jq_filter=".id",
            body_limit=1,
            save_to_tmpfile=True,
        )
        assert forbidden["status_code"] == 403 and "body" in forbidden
    assert grant.evidence.total_calls == 3 and grant.evidence.failed_calls == 1
    assert grant.evidence.api_calls == [{"method": "GET", "url_path": path}]


@pytest.mark.parametrize(
    "refusal", [{"ok": False, "reason": "outside job"}, {"error": "fixture refusal"}]
)
async def test_job_filter_preserves_typed_refusal_and_receipt(
    tmp_path, server, subject_fixture, refusal
):
    client, socket, _ = server
    subject_fixture["ping"] = refusal
    async with bind_job(socket, registration(tmp_path, "preflight")) as grant:
        result = await tool(
            client,
            grant,
            "GET",
            "/ping",
            jq_filter=".id",
            save_to_tmpfile=True,
            body_limit=1,
        )
        assert result == {"status_code": 200, "body": refusal}
    assert grant.evidence.total_calls == grant.evidence.failed_calls == 1
    assert grant.evidence.api_calls == []


@pytest.mark.parametrize("job", ["probe", "create_experiment_rc"])
async def test_skill_bundle_inside_job_scratch(tmp_path, server, job):
    client, socket, _ = server
    reg = registration(tmp_path, job)
    source = reg.scratch_dir / "new"
    source.mkdir()
    manifest = (
        "---\nname: train-skill\ndescription: Train guidance.\n---\nRead the input.\n"
    )
    (source / "SKILL.md").write_text(manifest)
    async with bind_job(socket, reg) as grant:
        install = "/api/harness_tuner/actions/install_skill_bundle"
        export = "/api/harness_tuner/actions/export_skill_bundle"
        args = {
            "bundle_path": str(source),
            "provenance_notes": "Train guidance for the candidate",
            "derived_from_ids": [],
        }
        result = (await tool(client, grant, "POST", install, args))["body"]
        assert result["ok"], result
        linked = reg.scratch_dir / "linked"
        linked.symlink_to(reg.project_path)
        assert not (
            await tool(
                client, grant, "POST", install, {**args, "bundle_path": str(linked)}
            )
        )["body"]["ok"]
        dest = reg.scratch_dir / "copies" / "copy"
        export_args = {"skill_id": result["skill_id"], "dest_path": str(dest)}
        saved = await tool(client, grant, "POST", export, export_args)
        if job == "probe":
            assert saved["status_code"] == 403 and not dest.exists()
        else:
            assert saved["body"]["ok"]
            assert (dest / "SKILL.md").read_text() == manifest
            assert not (dest / "skill.kiln").exists()
            assert not (await tool(client, grant, "POST", export, export_args))["body"][
                "ok"
            ]
            assert not (
                await tool(
                    client,
                    grant,
                    "POST",
                    export,
                    {**export_args, "dest_path": str(linked / "outside")},
                )
            )["body"]["ok"]
            assert not (reg.project_path / "outside").exists()
    assert grant.evidence.failed_calls == (2 if job == "probe" else 3)
    assert grant.evidence.total_calls == (3 if job == "probe" else 5)


async def test_baseline_gets_selected_private_evidence_and_checker_keeps_original(
    tmp_path, server
):
    client, socket, _ = server
    reg = registration(tmp_path, "baseline_review").model_copy(
        update={
            "scope": JobScope(
                configs=["parent"],
                evals=["eval"],
                samples={"eval": ["selected"]},
                items=["selected"],
            )
        }
    )
    TrainSet(
        eval_inputs=frozenset({"selected", "other"}),
        per_eval={"eval": frozenset({"selected", "other"})},
    ).write(reg.run_dir / FILE_NAME)
    async with bind_job(socket, reg) as grant:
        args = {"eval_id": "eval", "run_config_id": "parent"}
        response = await tool(
            client, grant, "POST", ACTION_PREFIX + "get_train_results", args
        )
        assert response["status_code"] == 200, response
        rows = response["body"]["rows"]
        assert [r["item_id"] for r in rows] == ["selected"]
        assert rows[0]["scores"] == {}
        path = Path(rows[0]["trace_path"])
        assert path.is_relative_to(grant.saved_files_dir) and path.is_file()
        assert "the judge saw" not in path.read_text()
        for invalid in (
            {**args, "item_ids": ["other"]},
            {**args, "run_config_id": "another"},
        ):
            assert (
                await tool(
                    client, grant, "POST", ACTION_PREFIX + "get_train_results", invalid
                )
            )["status_code"] == 403
    assert not path.exists()
    traces, shared = parent_trace_files(SimpleNamespace(run_dir=reg.run_dir), "parent")
    assert len(traces) == len(shared) == 1
    copied = {
        "prompt": "the runner identified the unusual fruit in the basket",
        "judge": "the judge saw the secret answer from this fixture",
        "shared": "always keep the names of the fruit in order",
    }
    findings, unread = trace_copies(copied, traces, known_files=shared)
    assert unread == 0
    assert any("in prompt " in finding for finding in findings)
    assert any("in judge " in finding for finding in findings)
    assert all("in shared " not in finding for finding in findings)
    assert parent_trace_files(SimpleNamespace(run_dir=reg.run_dir), "missing") == (
        [],
        [],
    )


@pytest.mark.parametrize("job", tuple(ROLE_OPS))
async def test_every_other_job_action_is_refused(server, tmp_path, job):
    client, socket, _ = server
    async with bind_job(socket, registration(tmp_path, job)) as grant:
        for op in OPS.keys() - set(ROLE_OPS[job]):
            if op in NATIVE:
                method, template = NATIVE[op]
                path = template.format(project_id="project", task_id="task", id="other")
            else:
                method, path = "POST", ACTION_PREFIX + op
            reply = await tool(
                client, grant, method, path, {} if method == "POST" else None
            )
            assert reply["status_code"] == 403, (job, op, reply)


@pytest.mark.parametrize("job", ["probe", "create_experiment_rc"])
async def test_build_and_probe_see_only_assigned_config_and_visible_memories(
    tmp_path, server, job
):
    client, socket, _ = server
    reg = registration(tmp_path, job)
    store = MemoryStore(Project.load_from_file(reg.project_path / "project.kiln"))
    scope = "task::task"
    ids = [
        store.save_memory(overview=tag, scope=scope, tags=[tag]).id
        for tag in ("visible", "baseline", "val")
    ]
    async with bind_job(socket, reg) as grant:

        async def action(op, args):
            return await tool(client, grant, "POST", ACTION_PREFIX + op, args)

        assert (await action("get_run_config", {"id": "other"}))["status_code"] == 403
        listed = (await action("memory_list", {"scope": scope}))["body"]
        assert listed["matched"] == 1
        assert [r["id"] for r in listed["listings"]] == ids[:1]
        read = (await action("memory_get", {"ids": ids}))["body"]
        assert [r["id"] for r in read] == ids[:1]
        summary = (await action("memory_summary", {"scope": scope}))["body"]
        assert summary["total"] == 1
        assert summary["scopes"][0]["tags"] == {"visible": 1}
        assert (await action("memory_list", {"scope": scope, "tags": ["baseline"]}))[
            "status_code"
        ] == 403


@pytest.mark.parametrize("job", tuple(ROLE_OPS))
async def test_canonical_procedure_executes_its_documented_call(server, tmp_path, job):
    client, socket, _ = server
    reg = registration(tmp_path, job)
    reg.scope.items.append("selected")
    reg.scope.samples["eval"] = ["selected"]
    TrainSet(
        eval_inputs=frozenset({"selected"}), per_eval={"eval": frozenset({"selected"})}
    ).write(reg.run_dir / FILE_NAME)
    task_path = Task.from_id_and_parent_path(
        "task", reg.project_path / "project.kiln"
    ).path.parent
    entry = task_path / "eval_inputs" / "selected" / "eval_input.kiln"
    entry.parent.mkdir(parents=True)
    entry.write_text(
        json.dumps(
            {
                "id": "selected",
                "data": {"type": "single_turn", "user_message": {"text": "Train item"}},
            }
        )
    )
    skill_path = f"references/client_guidance/harness_tuner/{job}.md"
    async with bind_job(socket, reg) as grant:
        skill = await rpc(
            client,
            grant.endpoint,
            grant.token,
            "tools/call",
            {"name": "kiln_skill", "arguments": {"path": skill_path}},
        )
        assert not skill["isError"]
        text = skill["content"][0]["text"]
        assert (
            files("kiln_mcp_server").joinpath("skill", skill_path).read_text().strip()
            in text
        )
        example = re.search(r"^```json\n(.+)\n```", text, re.MULTILINE)[1]
        for source, target in {
            "eval": "eval",
            "judge": "judge",
            "candidate": "parent",
            "baseline": "parent",
            "probe": "parent",
            "parent": "parent",
            "train": "selected",
            "sample": "selected",
            "issue": "issue",
        }.items():
            example = example.replace(source + "_example", target)
        args = json.loads(example)
        if job == "preflight":
            assert (args["method"], args["url_path"]) == NATIVE["ping"]
        else:
            op = args["url_path"].removeprefix(ACTION_PREFIX)
            assert op in grant.actions and op not in NATIVE
        response = await tool(
            client,
            grant,
            args["method"],
            args["url_path"],
            args.get("body"),
            save_to_tmpfile=True,
        )
        assert response["status_code"] == 200, response
        body = json.loads(Path(response["body_path"]).read_text())
        if job == "preflight":
            assert body == "pong"
        else:
            for field in re.findall(
                r"`([\w.\[\]]+)`", re.search(r"Response body fields: (.+)\.", text)[1]
            ):
                value = body
                for step in field.split("."):
                    if name := step.removesuffix("[]"):
                        value = value[name]
                    if step.endswith("[]"):
                        value = value[0]
        if job == "probe":
            again = await tool(client, grant, "POST", args["url_path"], args["body"])
            assert again["status_code"] == 403
    assert skill_path in grant.evidence.skill_reads
    if job == "probe":
        async with bind_job(socket, reg) as retry:
            assert (await tool(client, retry, "POST", args["url_path"], args["body"]))[
                "status_code"
            ] == 403


async def test_job_on_running_desktop(tmp_path, monkeypatch):
    import socket

    from kiln_ai.utils.config import Config

    from app.desktop.desktop_server import ThreadedServer, server_config

    reg = registration(tmp_path, "create_experiment_rc")
    monkeypatch.setattr(
        Config.shared(), "projects", [str(reg.project_path / "project.kiln")]
    )
    monkeypatch.setattr(Config.shared(), "enable_tuner_job_connections", True)
    monkeypatch.setattr(
        "app.desktop.studio_server.kiln_mcp_mount.default_tmp_root",
        lambda: tmp_path / "public",
    )
    with socket.socket() as listening:
        listening.bind(("127.0.0.1", 0))
        port = listening.getsockname()[1]
    desktop = ThreadedServer(config=server_config(port, "127.0.0.1"))
    with desktop.run_in_thread():
        async with httpx.AsyncClient(
            base_url=f"http://127.0.0.1:{port}", trust_env=False
        ) as client:
            info = (await client.get("/api/mcp/info")).json()
            async with bind_job(
                Path(info["tuner_jobs"]["control_socket"]), reg
            ) as grant:
                task = await tool(
                    client, grant, "GET", "/api/projects/project/tasks/task"
                )
                assert (
                    task["status_code"] == 200
                    and task["body"]["name"] == "Fixture task"
                )
                for op, url in NATIVE.items():
                    if op not in grant.actions or url[0] != "GET" or "{id}" in url[1]:
                        continue
                    path = url[1].format(project_id="project", task_id="task")
                    reply = await tool(client, grant, url[0], path)
                    assert reply["status_code"] == 200, (op, reply)
                prompt = await tool(
                    client,
                    grant,
                    "POST",
                    "/api/projects/project/tasks/task/prompts",
                    {"name": "Candidate", "prompt": "Read the train item."},
                )
                assert prompt["status_code"] == 200, prompt
                assert (
                    prompt["body"]["id"]
                    and prompt["body"]["prompt"] == "Read the train item."
                )
                assert (await tool(client, grant, "GET", "/api/projects"))[
                    "status_code"
                ] == 403
            assert await rpc(client, grant.endpoint, grant.token, "tools/list") == 403


async def test_probe_keeps_effective_parent_settings(server, tmp_path):
    client, socket, _ = server
    reg = registration(tmp_path, "probe")
    path = ACTION_PREFIX + "create_run_config"
    props = {
        "model_name": "fixture",
        "model_provider_name": "openai",
        "temperature": 0.4,
        "top_p": 0.9,
        "thinking_level": "low",
        "structured_output_mode": "json_mode",
    }
    body = {
        "name": "PROBE item: mechanism",
        "provenance": {"derived_from_ids": ["parent"]},
        "run_config_properties": props,
    }
    async with bind_job(socket, reg) as grant:
        for field, variant in {
            "model_name": "new",
            "model_provider_name": "other",
            "temperature": 1,
            "top_p": 1,
            "thinking_level": "high",
        }.items():
            response = await tool(
                client,
                grant,
                "POST",
                path,
                {**body, "run_config_properties": {**props, field: variant}},
            )
            assert response["status_code"] == 403, (field, response)
        # An omitted sampling property assumes Kiln's default, which differs from this parent.
        response = await tool(
            client,
            grant,
            "POST",
            path,
            {
                **body,
                "run_config_properties": {
                    k: v for k, v in props.items() if k != "temperature"
                },
            },
        )
        assert response["status_code"] == 403
        response = await tool(client, grant, "POST", path, body)
        assert response["status_code"] == 200, response
        assert response["body"]["id"] == "child"


async def test_subject_search_checks_hits_before_reranking_and_stored_evidence(
    tmp_path, server, subject_fixture, monkeypatch
):
    from unittest.mock import AsyncMock, Mock

    from kiln_ai.adapters.vector_store.base_vector_store_adapter import SearchResult
    from kiln_ai.datamodel.vector_store import VectorStoreType
    from kiln_ai.tools.rag_tools import RagTool
    from kiln_server.access.retrieval import CheckedCorpus
    from kiln_server.access.withheld import WithheldItems

    client, socket, _ = server
    reg = registration(tmp_path, "create_experiment_rc")
    reg.scope.items.append("selected")
    reg.scope.samples["eval"] = ["selected"]
    project = Project.load_from_file(reg.project_path / "project.kiln")
    checked = CheckedCorpus(
        {"document": ["Approved evidence from the source folder"]}, set()
    )
    monkeypatch.setattr(
        "kiln_server.access.eval_access.checked_retrieval_corpus", lambda *args: checked
    )
    hit = SearchResult(
        document_id="document",
        chunk_idx=0,
        chunk_text="A stale fixture fragment",
        similarity=1,
    )
    store = Mock(search=AsyncMock(return_value=[hit]))

    class SubjectTool(RagTool):
        project = None
        embedding = (None, None)
        reranker = object()

    subject = object.__new__(SubjectTool)
    subject.project = project
    subject._rag_config = Mock()
    subject._vector_store_config = Mock(store_type=VectorStoreType.LANCE_DB_FTS)
    subject.vector_store = AsyncMock(return_value=store)
    subject.rerank = AsyncMock(side_effect=lambda hits, query: hits)
    subject_fixture["drive"] = lambda: subject.search("query")
    path = (
        Task.from_id_and_parent_path("task", project.path).path.parent
        / "eval_inputs"
        / "selected"
        / "eval_input.kiln"
    )
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "id": "selected",
                "data": {
                    "type": "single_turn",
                    "user_message": {"text": "Fixture item"},
                },
            }
        )
    )
    TrainSet(
        eval_inputs=frozenset({"selected"}), per_eval={"eval": frozenset({"selected"})}
    ).write(reg.run_dir / FILE_NAME)
    async with bind_job(socket, reg) as grant:
        drive = {"run_config_id": "parent", "item_id": "selected"}
        refused = await tool(client, grant, "POST", ACTION_PREFIX + "run_task", drive)
        assert refused["status_code"] == 403 and "stale fixture" not in str(refused)
        subject.rerank.assert_not_awaited()
        hit.chunk_text = "Approved evidence"
        accepted = await tool(client, grant, "POST", ACTION_PREFIX + "run_task", drive)
        assert accepted["status_code"] == 200, accepted
        subject.rerank.assert_awaited_once()
        subject_fixture["properties"] = {
            "tools_config": {"tools": ["kiln_tool::rag::old"]}
        }
        subject_fixture["historical"] = True
        monkeypatch.setattr(
            WithheldItems,
            "for_task",
            classmethod(
                lambda cls, task, splits: SimpleNamespace(inputs=[True], runs=[])
            ),
        )
        historical = await tool(
            client,
            grant,
            "POST",
            ACTION_PREFIX + "get_train_results",
            {"eval_id": "eval", "run_config_id": "parent"},
        )
        assert historical["status_code"] == 403, historical

        @subject_fixture["app"].get(
            "/api/projects/project/tool_servers/unpinned/config"
        )
        def task_reference():
            return {
                "type": "kiln_task",
                "properties": {"task_id": "task", "run_config_id": "missing-config"},
            }

        # The server ID remains the same when the owner repoints a task tool.
        # Current config resolution succeeds and leads to a tool-free child.
        child_binding = {"task_id": "child", "run_config_id": "retrieval-config"}
        backend = subject_fixture["app"]

        @backend.get("/api/projects/project/tool_servers/edited/config")
        def current_binding():
            return {"type": "kiln_task", "properties": child_binding}

        @backend.get("/api/projects/project/tasks/child/run_configs")
        def child_configs():
            return [
                {
                    "id": "retrieval-config",
                    "run_config_properties": {
                        "tools_config": {"tools": ["kiln_tool::rag::old"]}
                    },
                },
                {"id": "clean-config", "run_config_properties": {"type": "kiln_agent"}},
            ]

        @backend.get("/api/projects/project/code_tools/wrapper")
        def wrapper():
            return {"id": "wrapper", "tool_allowlist": ["kiln_task::edited"]}

        assert (
            await client.get("/api/projects/project/tool_servers/edited/config")
        ).json()["properties"]["run_config_id"] == "retrieval-config"
        child_binding["run_config_id"] = "clean-config"
        assert (
            await client.get("/api/projects/project/tool_servers/edited/config")
        ).json()["properties"]["run_config_id"] == "clean-config"
        references = [
            "kiln_task::deleted",
            "kiln_task::unpinned",
            "kiln_task::edited",
            ops.CODE_TOOL_PREFIX + "wrapper",
            "mcp::local::server::search",
        ]
        histories = [{"tools_config": {"tools": [tool_id]}} for tool_id in references]
        histories.append(
            {
                "type": "mcp",
                "tool_reference": {"tool_id": "mcp::remote::server::search"},
            }
        )
        for properties in histories:
            subject_fixture["properties"] = properties
            reply = await tool(
                client,
                grant,
                "POST",
                ACTION_PREFIX + "get_train_results",
                {"eval_id": "eval", "run_config_id": "parent"},
            )
            assert reply["status_code"] == 403, (properties, reply)
        subject_fixture["historical"] = False
        direct_mcp = await tool(
            client,
            grant,
            "POST",
            ACTION_PREFIX + "get_train_results",
            {"eval_id": "eval", "run_config_id": "parent"},
        )
        assert direct_mcp["status_code"] == 403, direct_mcp
        subject_fixture["properties"] = {
            "type": "kiln_agent",
            "tools_config": {"tools": ["kiln_task::edited"]},
        }
        subject_fixture["trace_override"] = [
            {
                "role": "assistant",
                "function_call": {"name": "subject_tool", "arguments": "{}"},
            }
        ]
        legacy = await tool(
            client,
            grant,
            "POST",
            ACTION_PREFIX + "get_train_results",
            {"eval_id": "eval", "run_config_id": "parent"},
        )
        assert legacy["status_code"] == 403, legacy
        subject_fixture.pop("trace_override")
        reply = await tool(
            client,
            grant,
            "POST",
            ACTION_PREFIX + "get_train_results",
            {"eval_id": "eval", "run_config_id": "parent"},
        )
        assert reply["status_code"] == 200, reply
        assert not list(grant.saved_files_dir.rglob("result-selected*"))
    # An ordinary subject search retains the default execution behavior.
    hit.chunk_text = "A stale fixture fragment"
    assert (await subject.search("query"))[0].chunk_text == hit.chunk_text


async def test_requested_train_evidence_checks_all_and_only_requested_rows(
    tmp_path, server, subject_fixture, monkeypatch
):
    from kiln_server.access.withheld import WithheldItems

    client, socket, _ = server
    reg = registration(tmp_path, "baseline_review")
    items = ["selected", "other"]
    reg.scope.items.extend(items)
    reg.scope.samples["eval"] = items
    TrainSet(eval_inputs=frozenset(items), per_eval={"eval": frozenset(items)}).write(
        reg.run_dir / FILE_NAME
    )
    subject_fixture["historical_items"] = {"other"}
    subject_fixture["properties"] = {"tools_config": {"tools": ["kiln_tool::rag::old"]}}
    monkeypatch.setattr(
        WithheldItems,
        "for_task",
        classmethod(lambda cls, task, splits: SimpleNamespace(inputs=[True], runs=[])),
    )
    async with bind_job(socket, reg) as grant:

        async def read(**selection):
            return await tool(
                client,
                grant,
                "POST",
                ACTION_PREFIX + "get_train_results",
                {"eval_id": "eval", "run_config_id": "parent", **selection},
            )

        for selection in (
            {},
            {"item_ids": []},
            {"item_ids": ["other"]},
            {"item_ids": items, "limit": 1},
            {"item_ids": ["heldout"]},
        ):
            refused = await read(**selection)
            assert refused["status_code"] == 403, refused
        assert not list(grant.saved_files_dir.rglob("*.md"))
        assert not list(reg.traces_dir.rglob("*.md"))
        approved = await read(item_ids=["selected"], limit=1)
        assert approved["status_code"] == 200, approved
        page = approved["body"]
        assert [row["item_id"] for row in page["rows"]] == ["selected"]
        assert page["total"] == 1 and page["next_offset"] is None
        assert page["dropped"] == 1
        assert Path(page["rows"][0]["trace_path"]).is_file()
        for directory in (grant.saved_files_dir, reg.traces_dir):
            assert not list(directory.rglob("other.md"))


@pytest.mark.parametrize("origin", ["worker", "substitution", "judged_history"])
async def test_drive_certifies_only_its_worker_result(
    tmp_path, server, subject_fixture, monkeypatch, origin
):
    from kiln_ai.tools.retrieval_guard import rag_search_guard
    from kiln_server.access.withheld import WithheldItems

    from app.desktop.studio_server.jobs.registry import JobRegistry
    from app.desktop.studio_server.jobs.workers.eval import (
        DrivenTaskRun,
        EvalJobParams,
        EvalJobResult,
        EvalJobWorker,
    )

    client, socket, _ = server
    reg = registration(tmp_path, "probe")
    reg.scope.items.append("selected")
    reg.scope.samples["eval"] = ["selected"]
    TrainSet(
        eval_inputs=frozenset({"selected"}), per_eval={"eval": frozenset({"selected"})}
    ).write(reg.run_dir / FILE_NAME)
    task = Task.from_id_and_parent_path("task", reg.project_path / "project.kiln")
    path = task.path.parent / "eval_inputs" / "selected" / "eval_input.kiln"
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "id": "selected",
                "data": {
                    "type": "single_turn",
                    "user_message": {"text": "Train item."},
                },
            }
        )
    )
    (reg.run_dir / "gateway_created.jsonl").write_text(
        json.dumps(
            {
                "id": "checked_drive:old",
                "kind": "checked_drive",
                "split": "meta",
                "eval_id": "item",
            }
        )
        + "\n"
    )
    registry = JobRegistry()
    seen = []

    class FixtureWorker(EvalJobWorker):
        async def describe(self, params):
            return None

        async def compute_state(self, params):
            return None

        async def run(self, params, ctx):
            seen.append(rag_search_guard.get())
            return EvalJobResult(
                total=1,
                success=1,
                error=0,
                driven_runs=[
                    DrivenTaskRun(
                        item_source="eval_input",
                        item_id="selected",
                        task_run_id="fresh",
                    )
                ],
            )

    registry.register_type(FixtureWorker)
    monkeypatch.setattr(
        "app.desktop.studio_server.services.tuner_job_drives.job_registry", registry
    )
    monkeypatch.setattr(
        WithheldItems,
        "for_task",
        classmethod(lambda cls, task, splits: SimpleNamespace(inputs=[True], runs=[])),
    )
    subject_fixture["turn_mode"] = "multiturn"
    backend = subject_fixture["app"]

    @backend.post("/api/jobs/evals/run")
    async def start(params: EvalJobParams):
        if origin == "judged_history" and params.judge is False:
            from fastapi import HTTPException

            raise HTTPException(400, "V2 judge required")
        job = await registry.create("eval", params, project_id="project")
        return {"job_id": job.id}

    @backend.post("/api/jobs/wait")
    async def wait(request: Request):
        job = await registry.wait((await request.json())["ids"][0], 1)
        record = job.model_dump(mode="json")
        if origin == "substitution":
            subject_fixture["properties"] = {
                "tools_config": {"tools": ["kiln_task::edited"]}
            }
            record["result"]["driven_runs"][0]["task_run_id"] = "old"
        if origin == "judged_history":
            subject_fixture["historical"] = True
            subject_fixture["properties"] = {
                "tools_config": {"tools": ["kiln_tool::rag::old"]}
            }
        return [record]

    @backend.get("/api/projects/project/tasks/task/runs/{run_id}")
    def record(run_id: str):
        return {
            "id": run_id,
            "eval_source": {"source_type": "eval_input", "source_id": "selected"},
            "output": {
                "output": "Fixture answer.",
                "source": {"run_config_id": "parent"},
            },
            "trace": [{"role": "tool", "content": "Fixture retrieval."}],
        }

    async with bind_job(socket, reg) as grant:
        reply = await tool(
            client,
            grant,
            "POST",
            ACTION_PREFIX + "run_task",
            {"run_config_id": "parent", "item_id": "selected"},
        )
        assert seen and seen[0] is not None, reply
        if origin != "worker":
            assert reply["status_code"] == 403, reply
            assert (
                "checked_drive_v2:old"
                not in (reg.run_dir / "gateway_created.jsonl").read_text()
            )
        else:
            assert reply["status_code"] == 200 and reply["body"]["id"] == "fresh", reply
            subject_fixture["properties"] = {
                "tools_config": {"tools": ["kiln_task::edited"]}
            }
            cached = await tool(
                client, grant, "POST", ACTION_PREFIX + "get_task_run", {"id": "fresh"}
            )
            assert cached["status_code"] == 200, cached
            subject_fixture["config_removed"] = True
            gone = await tool(
                client, grant, "POST", ACTION_PREFIX + "get_task_run", {"id": "fresh"}
            )
            assert gone["status_code"] == 403
            subject_fixture["config_removed"] = False

            registry_file = reg.run_dir / "gateway_created.jsonl"
            rows = [json.loads(line) for line in registry_file.read_text().splitlines()]
            receipt = next(
                r for r in rows if r["id"] == "checked_drive_v2:fresh"
            ).copy()
            details = json.loads(receipt["eval_id"])
            assert details.pop("prompt_fingerprints") == []
            receipt["eval_id"] = json.dumps(details)
            with registry_file.open("a") as registry_out:
                registry_out.write(json.dumps(receipt) + "\n")
            legacy = await tool(
                client, grant, "POST", ACTION_PREFIX + "get_task_run", {"id": "fresh"}
            )
            assert legacy["status_code"] == 403


@pytest.mark.parametrize("assigned", [True, False])
async def test_created_train_items_respect_each_eval_sample(tmp_path, server, assigned):
    client, socket, _ = server
    reg = registration(tmp_path, "baseline_review")
    selected = ["selected"] if assigned else []
    reg.scope.items.extend([*selected, "other"])
    reg.scope.evals.append("second")
    reg.scope.samples.update({"eval": selected, "second": ["other"]})
    TrainSet(
        eval_inputs=frozenset({"selected", "other"}),
        per_eval={"eval": frozenset({"selected"}), "second": frozenset({"other"})},
    ).write(reg.run_dir / FILE_NAME)
    (reg.run_dir / ops.CREATED_FILE).write_text(
        json.dumps(
            {"id": "other", "kind": "eval_item", "split": "train", "eval_id": "eval"}
        )
        + "\n"
    )
    async with bind_job(socket, reg) as grant:
        for selection in ({}, {"item_ids": []}):
            result = await tool(
                client,
                grant,
                "POST",
                ACTION_PREFIX + "get_train_results",
                {"eval_id": "eval", "run_config_id": "parent", **selection},
            )
            assert result["status_code"] == 200, result
            page = result["body"]
            assert [r["item_id"] for r in page["rows"]] == selected
            assert page["total"] == len(selected)
        assert not list(grant.saved_files_dir.rglob("other.md"))


@pytest.mark.parametrize("assigned", [True, False])
async def test_probe_expected_answers_default_to_assigned_items(
    tmp_path, server, assigned
):
    client, socket, _ = server
    reg = registration(tmp_path, "probe")
    selected = ["selected"] if assigned else []
    reg = reg.model_copy(
        update={
            "scope": reg.scope.model_copy(
                update={
                    "items": selected,
                    "samples": None,
                }
            )
        }
    )
    ids = frozenset({"selected", "other"})
    TrainSet(eval_inputs=ids, per_eval={"eval": ids}).write(reg.run_dir / FILE_NAME)
    task = Task.from_id_and_parent_path("task", reg.project_path / "project.kiln")
    for item in ids:
        entry = task.path.parent / "eval_inputs" / item / "eval_input.kiln"
        entry.parent.mkdir(parents=True)
        entry.write_text(
            json.dumps(
                {
                    "id": item,
                    "data": {"type": "single_turn", "user_message": {"text": item}},
                    "reference": item,
                }
            )
        )
    async with bind_job(socket, reg) as grant:
        for selection, expected in (({}, selected), ({"item_ids": []}, [])):
            result = await tool(
                client,
                grant,
                "POST",
                ACTION_PREFIX + "get_train_expected",
                {"eval_id": "eval", **selection},
            )
            assert result["status_code"] == 200, result
            assert [item["id"] for item in result["body"]["items"]] == expected


async def test_scoped_generator_preview_freeze_and_historical_aliases(
    tmp_path, monkeypatch, agent_run_config_properties
):
    from functools import partial

    from kiln_ai.adapters.model_adapters.litellm_adapter import LiteLlmAdapter
    from kiln_ai.adapters.model_adapters.litellm_config import LiteLlmConfig
    from kiln_ai.adapters.prompt_builders import (
        PromptAccessError,
        prompt_builder_from_id,
    )
    from kiln_ai.datamodel import TaskOutput, TaskRun
    from kiln_ai.datamodel.eval import Eval, EvalOutputScore, TaskRunSplit
    from kiln_ai.datamodel.finetune import Finetune
    from kiln_ai.datamodel.task import TaskRunConfig
    from kiln_ai.datamodel.task_output import TaskOutputRating
    from kiln_ai.datamodel.task_run import EvalItemSource
    from kiln_ai.tools.retrieval_guard import rag_search_guard
    from kiln_ai.utils.config import Config

    from app.desktop.desktop_server import make_app
    from app.desktop.studio_server.services.tuner_job_gateway import JobEvalAccess
    from app.desktop.studio_server.services.tuner_job_prompts import JobPromptExamples
    from kiln_harness_tuner.gateway.trainset import compute

    reg = registration(tmp_path, "create_experiment_rc")
    reg = reg.model_copy(
        update={"scope": reg.scope.model_copy(update={"items": None, "samples": None})}
    )
    project = Project.load_from_file(reg.project_path / "project.kiln")
    task = project.tasks()[0]
    props = agent_run_config_properties()
    TaskRunConfig(
        id="parent", name="Parent", parent=task, run_config_properties=props
    ).save_to_file()

    def repair(item_id, tags):
        row = TaskRun(
            id=item_id,
            input=f"question-{item_id}",
            parent=task,
            tags=tags,
            output=TaskOutput(output=f"initial-{item_id}"),
            repair_instructions=f"correction-{item_id}",
            repaired_output=TaskOutput(output=f"repaired-{item_id}"),
        )
        row.save_to_file()
        return row

    repair("eligible", ["train_a"])
    repair("other", ["train_b"])
    repair("protected", ["train_a", "validation"])
    retagged = repair("retagged", ["train_a"])
    TaskRun(
        id="rated",
        parent=task,
        tags=["train_a"],
        input="rated question",
        output=TaskOutput(output="rated answer", rating=TaskOutputRating(value=5)),
    ).save_to_file()
    for eval_id, tag in (("eval", "train_a"), ("other_eval", "train_b")):
        Eval(
            id=eval_id,
            name=eval_id,
            parent=task,
            output_scores=[EvalOutputScore(name="Quality", type="pass_fail")],
            splits={
                "train": TaskRunSplit(filter_id=f"tag::{tag}"),
                "test": TaskRunSplit(filter_id="tag::validation"),
            },
        ).save_to_file()
    frozen = compute(reg.project_path, reg.task_id)
    frozen.write(reg.run_dir / FILE_NAME)
    retagged.tags.append("validation")
    retagged.save_to_file()
    repair("late", ["train_a"])

    monkeypatch.setattr(Config.shared(), "projects", [str(project.path)])
    monkeypatch.setattr(Config.shared(), "enable_tuner_job_connections", True)
    monkeypatch.setattr(
        "app.desktop.studio_server.kiln_mcp_mount.default_tmp_root",
        lambda: tmp_path / "shared",
    )
    app = make_app()
    base = "/api/projects/project/tasks/task"
    generator = "repairs_prompt_builder"
    path = f"{base}/gen_prompt/{generator}"
    props.prompt_id = generator
    create = {
        "name": "Scoped config",
        "run_config_properties": props.model_dump(mode="json"),
    }
    async with (
        app.state.kiln_mcp_server.run(),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8757"
        ) as client,
    ):
        socket = Path(
            (await client.get("/api/mcp/info")).json()["tuner_jobs"]["control_socket"]
        )
        # Owner and chat render the task's ordinary dataset, including held-out examples.
        for headers in ({}, {"X-Kiln-Role": "chat"}):
            unscoped = await client.get(path, headers=headers)
            assert unscoped.status_code == 200
            assert "repaired-protected" in unscoped.json()["prompt"]
        original = await client.post(f"{base}/run_configs", json=create)
        assert original.status_code == 200, original.text
        original_id = original.json()["id"]
        original_prompt = original.json()["run_config_properties"]["prompt_id"]
        finetune_id = "fine_tune_prompt::project::task::legacy"
        Finetune(
            id="legacy",
            parent=task,
            name="Legacy",
            provider="openai",
            base_model_id="fixture",
            dataset_split_id="split",
            train_split_name="train",
            system_message=unscoped.json()["prompt"],
        ).save_to_file()
        TaskRun(
            id="historical",
            parent=task,
            input="rated question",
            output=TaskOutput(
                output="historical answer",
                source={
                    "type": "human",
                    "properties": {"created_by": "fixture"},
                    "run_config_id": original_id,
                },
            ),
            trace=[
                {"role": "system", "content": unscoped.json()["prompt"]},
                {"role": "assistant", "content": "historical answer"},
            ],
            eval_source=EvalItemSource(source_type="task_run", source_id="rated"),
        ).save_to_file()
        reg = reg.model_copy(
            update={
                "scope": reg.scope.model_copy(
                    update={"configs": ["parent", original_id]}
                )
            }
        )
        async with bind_job(socket, reg) as grant:
            preview = await tool(client, grant, "GET", path)
            assert preview["status_code"] == 200, preview
            prompt = preview["body"]["prompt"]
            assert "correction-eligible" in prompt and "repaired-eligible" in prompt
            assert prompt.index("repaired-eligible") < prompt.index("rated answer")
            for hidden in ("other", "protected", "retagged", "late"):
                assert f"question-{hidden}" not in prompt
            denied = await tool(
                client, grant, "GET", f"{base}/gen_prompt/{original_prompt}"
            )
            assert denied["status_code"] == 403
            assert (
                await tool(client, grant, "GET", f"{base}/gen_prompt/{finetune_id}")
            )["status_code"] == 403
            history = await tool(
                client,
                grant,
                "POST",
                ACTION_PREFIX + "get_task_run",
                {"id": "historical"},
            )
            assert history["status_code"] == 403 and "stored subject prompt" in str(
                history
            )
            for suffix in ("prompts", "run_configs"):
                rows = await tool(client, grant, "GET", f"{base}/{suffix}")
                assert rows["status_code"] == 200 and "repaired-protected" not in str(
                    rows["body"]
                )
            created = await tool(
                client,
                grant,
                "POST",
                ACTION_PREFIX + "create_run_config",
                {
                    **create,
                    "provenance": {
                        "origin": "agent",
                        "derived_from_ids": ["parent"],
                    },
                },
            )
            assert created["status_code"] == 200, created
            created_id = created["body"]["id"]
            saved = TaskRunConfig.from_id_and_parent_path(created_id, task.path)
            assert saved.prompt.prompt == prompt
            assert (
                await tool(
                    client,
                    grant,
                    "GET",
                    f"{base}/gen_prompt/{saved.run_config_properties.prompt_id}",
                )
            )["body"]["prompt"] == prompt
        # Previews and config listings do not supply a prompt to a model.
        observer = JobPromptExamples(reg, frozen)
        observation = rag_search_guard.set(partial(JobEvalAccess, reg, observer))
        try:
            prompt_builder_from_id(generator, task)
            assert not observer.observed
            simple = agent_run_config_properties()
            LiteLlmAdapter(LiteLlmConfig(simple), task)
            assert not observer.observed
            adapter = LiteLlmAdapter(LiteLlmConfig(saved.run_config_properties), task)
            assert adapter.prompt_builder.build_base_prompt() == prompt
            assert observer.observed == {
                (generator, observer.fingerprint(adapter.prompt_builder))
            }
            with pytest.raises(PromptAccessError):
                LiteLlmAdapter(
                    LiteLlmConfig(
                        props.model_copy(update={"prompt_id": original_prompt})
                    ),
                    task,
                )
        finally:
            rag_search_guard.reset(observation)
        for job in ("probe", "baseline_review"):
            assigned = reg.model_copy(
                update={
                    "job": job,
                    "scope": reg.scope.model_copy(
                        update={
                            "items": ["rated"],
                            "configs": [created_id],
                            "samples": {"eval": ["rated"]},
                        }
                    ),
                }
            )
            other_observer = JobPromptExamples(assigned, frozen)
            reading = rag_search_guard.set(
                partial(JobEvalAccess, assigned, other_observer)
            )
            try:
                with pytest.raises(PromptAccessError):
                    other_observer.require_recorded(list(observer.observed))
                other_observer.require_recorded([])
            finally:
                rag_search_guard.reset(reading)
            async with bind_job(socket, assigned) as grant:
                preview = await tool(client, grant, "GET", path)
                if job == "baseline_review":
                    assert preview["status_code"] == 403
                else:
                    assert preview["status_code"] == 200
                    assert (
                        "rated answer" in preview["body"]["prompt"]
                        and "eligible" not in preview["body"]["prompt"]
                    )
                old = await tool(
                    client,
                    grant,
                    "GET",
                    f"{base}/gen_prompt/{saved.run_config_properties.prompt_id}",
                )
                assert old["status_code"] == 403
