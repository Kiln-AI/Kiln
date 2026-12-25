from __future__ import annotations

import asyncio
import json
import uuid
from unittest.mock import patch

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from kiln_ai.adapters.eval.eval_runner import EvalRunner
from kiln_ai.adapters.ml_model_list import ModelProviderName
from kiln_ai.datamodel import (
    DataSource,
    DataSourceType,
    Project,
    Task,
    TaskOutput,
    TaskOutputRatingType,
    TaskRun,
)
from kiln_ai.datamodel.datamodel_enums import EvalStatus
from kiln_ai.datamodel.eval import (
    Eval,
    EvalConfig,
    EvalConfigType,
    EvalInput,
    EvalInputSplit,
    EvalOutputScore,
    EvalRun,
    ExactMatchProperties,
    SingleTurnEvalInputData,
    SkippedReason,
    TaskRunSplit,
    UserMessage,
)
from kiln_ai.datamodel.openenv import OpenEnvReset, OpenEnvServer
from kiln_ai.datamodel.run_config import KilnAgentRunConfigProperties, ToolsRunConfig
from kiln_ai.datamodel.spec import Spec
from kiln_ai.datamodel.spec_properties import DesiredBehaviourProperties, SpecType
from kiln_ai.datamodel.task import StructuredOutputMode, TaskRunConfig
from kiln_ai.datamodel.tool_id import build_openenv_tool_id
from pydantic import BaseModel

from app.desktop.studio_server.eval_api import connect_evals_api
from app.desktop.studio_server.jobs import api as jobs_api
from app.desktop.studio_server.jobs import error_log
from app.desktop.studio_server.jobs.api import connect_jobs_api
from app.desktop.studio_server.jobs.models import (
    JOB_MAX_CONCURRENCY,
    BackgroundJobStatus,
    JobDerivedState,
    JobWorker,
)
from app.desktop.studio_server.jobs.registry import JobOperationError, JobRegistry
from app.desktop.studio_server.jobs.workers.eval import EvalJobResult, EvalJobWorker
from app.desktop.studio_server.jobs.workers.noop import NoopJobWorker


async def _safe_cancel(registry: JobRegistry, job_id: str) -> None:
    """Best-effort cleanup cancel; ignore a job that already reached terminal."""
    try:
        await registry.cancel(job_id)
    except JobOperationError:
        pass


@pytest.fixture(autouse=True)
def temp_error_log_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "app.desktop.studio_server.jobs.error_log.tempfile.gettempdir",
        lambda: str(tmp_path),
    )


# -- supporting test workers -------------------------------------------------


class _ProjectParams(BaseModel):
    project_id: str
    steps: int = 50
    sleep_per_step_seconds: float = 0.05


class _EmptyResult(BaseModel):
    pass


class ProjectScopedWorker(JobWorker[_ProjectParams, _EmptyResult]):
    """A worker whose params carry a project_id, so the record gets one."""

    type_name = "project_scoped"
    params_model = _ProjectParams
    result_model = _EmptyResult
    supports_pause = True
    generic_create_allowed = True

    async def run(self, params, ctx):
        await asyncio.sleep(5)
        return _EmptyResult()


class _EmptyParams(BaseModel):
    pass


class ReconcileCompleteWorker(JobWorker[_EmptyParams, _EmptyResult]):
    """compute_state flips to complete once `done` is set, so a GET reconciles
    the job to succeeded once no live task supervises it."""

    type_name = "reconcile_complete"
    params_model = _EmptyParams
    result_model = _EmptyResult
    supports_pause = True
    generic_create_allowed = True
    done = False

    async def compute_state(self, params):
        complete = type(self).done
        return JobDerivedState(
            total=3, success=3 if complete else 1, error=0, is_complete=complete
        )

    async def run(self, params, ctx):
        await asyncio.sleep(5)
        return _EmptyResult()


class NonPausableWorker(JobWorker[_EmptyParams, _EmptyResult]):
    type_name = "nonpausable"
    params_model = _EmptyParams
    result_model = _EmptyResult
    supports_pause = False
    generic_create_allowed = True

    async def run(self, params, ctx):
        await asyncio.sleep(5)
        return _EmptyResult()


# -- fixtures ----------------------------------------------------------------


@pytest.fixture
def registry(monkeypatch):
    """Patch a fresh registry in for isolation, then register the test workers."""
    reg = JobRegistry(max_concurrent=10)
    monkeypatch.setattr(jobs_api, "job_registry", reg)
    reg.register_type(NoopJobWorker)
    reg.register_type(ProjectScopedWorker)
    reg.register_type(ReconcileCompleteWorker)
    reg.register_type(NonPausableWorker)
    return reg


@pytest.fixture
def app(registry):
    app = FastAPI()
    connect_jobs_api(app)
    return app


@pytest_asyncio.fixture
async def client(app):
    # Async client over ASGI so handlers AND the registry's background tasks
    # share the test's event loop — background jobs progress while we await.
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as http_client:
        yield http_client


async def _wait_for_status(
    registry: JobRegistry,
    job_id: str,
    target: BackgroundJobStatus | set[BackgroundJobStatus],
    timeout: float = 3.0,
) -> None:
    targets = {target} if isinstance(target, BackgroundJobStatus) else target
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        job = registry._jobs.get(job_id)
        if job is not None and job.status in targets:
            return
        await asyncio.sleep(0.01)
    job = registry._jobs.get(job_id)
    actual = job.status if job else "missing"
    raise AssertionError(f"Job {job_id} did not reach {targets}; was {actual}")


async def _create_noop(client, **params) -> str:
    body = {"steps": 50, "sleep_per_step_seconds": 0.05}
    body.update(params)
    resp = await client.post("/api/jobs/noop", json={"params": body})
    assert resp.status_code == 201, resp.text
    return resp.json()["job_id"]


# -- create ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_returns_201_and_status(client):
    resp = await client.post(
        "/api/jobs/noop",
        json={"params": {"steps": 3, "sleep_per_step_seconds": 0.01}},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["job_id"].startswith("j_")
    assert body["status"] in ("pending", "running")


@pytest.mark.asyncio
async def test_create_unknown_type_404(client):
    resp = await client.post("/api/jobs/does_not_exist", json={"params": {}})
    assert resp.status_code == 404
    assert resp.json()["detail"] == (
        "Unknown job type: does_not_exist. Registered job types: eval, "
        "nonpausable, noop, project_scoped, reconcile_complete."
    )


@pytest.mark.asyncio
async def test_create_invalid_params_422(client):
    resp = await client.post("/api/jobs/noop", json={"params": {"steps": "not-an-int"}})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_create_stores_metadata_and_project_id(client, registry):
    resp = await client.post(
        "/api/jobs/project_scoped",
        json={"params": {"project_id": "p_abc"}, "metadata": {"source": "test"}},
    )
    assert resp.status_code == 201
    job_id = resp.json()["job_id"]
    record = registry._jobs[job_id]
    assert record.project_id == "p_abc"
    assert record.metadata == {"source": "test"}
    await registry.cancel(job_id)


@pytest.mark.asyncio
async def test_create_noop_has_null_project_id(client, registry):
    job_id = await _create_noop(client)
    assert registry._jobs[job_id].project_id is None
    await registry.cancel(job_id)


@pytest.mark.asyncio
async def test_create_explicit_project_id_scopes_typeless_job(client, registry):
    # A job whose params carry no project_id (noop) still gets scoped when the
    # request body sets project_id explicitly — this is what the project-filtered
    # jobs panel / SSE stream rely on to show such jobs.
    resp = await client.post(
        "/api/jobs/noop",
        json={
            "params": {"steps": 50, "sleep_per_step_seconds": 0.05},
            "project_id": "p_explicit",
        },
    )
    assert resp.status_code == 201
    job_id = resp.json()["job_id"]
    assert registry._jobs[job_id].project_id == "p_explicit"
    rows = (await client.get("/api/jobs", params={"project_id": "p_explicit"})).json()
    assert any(r["id"] == job_id for r in rows)
    await registry.cancel(job_id)


# -- list --------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_empty(client):
    resp = await client.get("/api/jobs")
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.asyncio
async def test_list_returns_jobs_sorted_desc(client, registry):
    first = await _create_noop(client)
    second = await _create_noop(client)
    resp = await client.get("/api/jobs")
    assert resp.status_code == 200
    ids = [r["id"] for r in resp.json()]
    assert ids[0] == second
    assert ids[1] == first
    await registry.cancel(first)
    await registry.cancel(second)


@pytest.mark.asyncio
async def test_list_filter_by_type(client, registry):
    await _create_noop(client)
    await client.post("/api/jobs/project_scoped", json={"params": {"project_id": "p1"}})
    resp = await client.get("/api/jobs", params={"type": "project_scoped"})
    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) == 1
    assert rows[0]["type"] == "project_scoped"


@pytest.mark.asyncio
async def test_list_filter_by_status(client, registry):
    job_id = await _create_noop(client, steps=2, sleep_per_step_seconds=0.01)
    await _wait_for_status(registry, job_id, BackgroundJobStatus.SUCCEEDED)
    resp = await client.get("/api/jobs", params={"status": "succeeded"})
    assert [r["id"] for r in resp.json()] == [job_id]
    resp = await client.get("/api/jobs", params={"status": "running"})
    assert resp.json() == []


@pytest.mark.asyncio
async def test_list_filter_by_project_id(client):
    await client.post(
        "/api/jobs/project_scoped", json={"params": {"project_id": "p_one"}}
    )
    await client.post(
        "/api/jobs/project_scoped", json={"params": {"project_id": "p_two"}}
    )
    resp = await client.get("/api/jobs", params={"project_id": "p_one"})
    rows = resp.json()
    assert len(rows) == 1
    assert rows[0]["project_id"] == "p_one"


@pytest.mark.asyncio
async def test_list_limit(client):
    for _ in range(3):
        await _create_noop(client)
    resp = await client.get("/api/jobs", params={"limit": 2})
    assert len(resp.json()) == 2


@pytest.mark.asyncio
async def test_list_since_excludes_older(client, registry):
    old_id = await _create_noop(client)
    newer_id = await _create_noop(client)
    cutoff = registry._jobs[newer_id].created_at.isoformat()
    resp = await client.get("/api/jobs", params={"since": cutoff})
    ids = [r["id"] for r in resp.json()]
    assert newer_id in ids
    assert old_id not in ids


# -- get ---------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_returns_record(client, registry):
    job_id = await _create_noop(client)
    resp = await client.get(f"/api/jobs/{job_id}")
    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == job_id
    assert body["type"] == "noop"
    assert "progress" in body
    await registry.cancel(job_id)


@pytest.mark.asyncio
async def test_get_unknown_404(client):
    resp = await client.get("/api/jobs/j_missing")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_reconciles_to_succeeded(client, registry):
    # A running job keeps its status on a GET and takes only the new progress:
    # its worker finishes it. A paused job has no worker, so a GET finishes it.
    ReconcileCompleteWorker.done = False
    resp = await client.post("/api/jobs/reconcile_complete", json={"params": {}})
    job_id = resp.json()["job_id"]
    await _wait_for_status(registry, job_id, BackgroundJobStatus.RUNNING)
    # The supervisor's check before run() sets the total; after it, run() owns the job.
    while registry._jobs[job_id].progress.total != 3:
        await asyncio.sleep(0.01)
    ReconcileCompleteWorker.done = True
    got = await client.get(f"/api/jobs/{job_id}")
    assert got.status_code == 200
    assert got.json()["status"] == "running"
    assert got.json()["progress"]["success"] == 3

    paused = await client.post(f"/api/jobs/{job_id}/pause")
    assert paused.status_code == 202, paused.text
    got = await client.get(f"/api/jobs/{job_id}")
    assert got.status_code == 200
    assert got.json()["status"] == "succeeded"
    assert got.json()["progress"]["success"] == 3


# -- result ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_result_200_when_terminal(client, registry):
    job_id = await _create_noop(client, steps=3, sleep_per_step_seconds=0.01)
    await _wait_for_status(registry, job_id, BackgroundJobStatus.SUCCEEDED)
    resp = await client.get(f"/api/jobs/{job_id}/result")
    assert resp.status_code == 200
    assert resp.json() == {"completed_steps": 3}


@pytest.mark.asyncio
async def test_result_404_when_not_terminal(client, registry):
    job_id = await _create_noop(client)
    await _wait_for_status(registry, job_id, BackgroundJobStatus.RUNNING)
    resp = await client.get(f"/api/jobs/{job_id}/result")
    assert resp.status_code == 404
    await registry.cancel(job_id)


@pytest.mark.asyncio
async def test_result_404_unknown(client):
    resp = await client.get("/api/jobs/j_missing/result")
    assert resp.status_code == 404


# -- errors ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_errors_returns_array(client, registry):
    resp = await client.post(
        "/api/jobs/noop",
        json={
            "params": {
                "steps": 4,
                "sleep_per_step_seconds": 0.01,
                "error_at_steps": [1, 3],
            }
        },
    )
    job_id = resp.json()["job_id"]
    await _wait_for_status(registry, job_id, BackgroundJobStatus.SUCCEEDED)
    resp = await client.get(f"/api/jobs/{job_id}/errors")
    assert resp.status_code == 200
    messages = [e["error_message"] for e in resp.json()]
    assert "intentional error at step 1" in messages
    assert "intentional error at step 3" in messages


@pytest.mark.asyncio
async def test_errors_empty_when_none(client, registry):
    job_id = await _create_noop(client, steps=2, sleep_per_step_seconds=0.01)
    await _wait_for_status(registry, job_id, BackgroundJobStatus.SUCCEEDED)
    resp = await client.get(f"/api/jobs/{job_id}/errors")
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.asyncio
async def test_errors_unknown_job_returns_empty_200(client):
    resp = await client.get("/api/jobs/j_missing/errors")
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.asyncio
async def test_owner_can_read_legacy_errors_by_run_id(client):
    run_id = str(uuid.uuid4())
    error_log.append_error(run_id, {"error_message": "from a past run"})
    resp = await client.get("/api/jobs/j_missing/errors", params={"run_id": run_id})
    assert resp.status_code == 200
    assert resp.json() == [{"error_message": "from a past run"}]


@pytest.mark.asyncio
async def test_errors_survive_registry_restart(client, registry, monkeypatch):
    job_id = await _create_noop(
        client, steps=2, sleep_per_step_seconds=0.01, error_at_steps=[1]
    )
    job = await registry.wait(job_id)
    monkeypatch.setattr(jobs_api, "job_registry", JobRegistry())
    params = {"run_id": job.run_id}
    historical = await client.get(f"/api/jobs/{job_id}/errors", params=params)
    assert [e["error_message"] for e in historical.json()] == [
        "intentional error at step 1"
    ]
    assert (await client.get("/api/jobs/other/errors", params=params)).json() == []


# -- pause / resume / cancel -------------------------------------------------


@pytest.mark.asyncio
async def test_pause_then_resume(client, registry):
    job_id = await _create_noop(client, steps=50, sleep_per_step_seconds=0.03)
    await _wait_for_status(registry, job_id, BackgroundJobStatus.RUNNING)

    resp = await client.post(f"/api/jobs/{job_id}/pause")
    assert resp.status_code == 202
    assert registry._jobs[job_id].status == BackgroundJobStatus.PAUSED

    resp = await client.post(f"/api/jobs/{job_id}/resume")
    assert resp.status_code == 202
    assert registry._jobs[job_id].status in (
        BackgroundJobStatus.PENDING,
        BackgroundJobStatus.RUNNING,
    )

    await registry.cancel(job_id)


@pytest.mark.asyncio
async def test_pause_409_when_not_running(client, registry):
    job_id = await _create_noop(client, steps=2, sleep_per_step_seconds=0.01)
    await _wait_for_status(registry, job_id, BackgroundJobStatus.SUCCEEDED)
    resp = await client.post(f"/api/jobs/{job_id}/pause")
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_pause_409_when_unsupported(client, registry):
    resp = await client.post("/api/jobs/nonpausable", json={"params": {}})
    job_id = resp.json()["job_id"]
    await _wait_for_status(registry, job_id, BackgroundJobStatus.RUNNING)
    resp = await client.post(f"/api/jobs/{job_id}/pause")
    assert resp.status_code == 409
    await registry.cancel(job_id)


@pytest.mark.asyncio
async def test_pause_unknown_404(client):
    resp = await client.post("/api/jobs/j_missing/pause")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_resume_409_when_not_paused(client, registry):
    job_id = await _create_noop(client)
    await _wait_for_status(registry, job_id, BackgroundJobStatus.RUNNING)
    resp = await client.post(f"/api/jobs/{job_id}/resume")
    assert resp.status_code == 409
    await registry.cancel(job_id)


@pytest.mark.asyncio
async def test_cancel_202(client, registry):
    job_id = await _create_noop(client)
    await _wait_for_status(registry, job_id, BackgroundJobStatus.RUNNING)
    resp = await client.post(f"/api/jobs/{job_id}/cancel")
    assert resp.status_code == 202
    assert registry._jobs[job_id].status == BackgroundJobStatus.CANCELLED


@pytest.mark.asyncio
async def test_cancel_409_when_terminal(client, registry):
    job_id = await _create_noop(client, steps=2, sleep_per_step_seconds=0.01)
    await _wait_for_status(registry, job_id, BackgroundJobStatus.SUCCEEDED)
    resp = await client.post(f"/api/jobs/{job_id}/cancel")
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_cancel_unknown_404(client):
    resp = await client.post("/api/jobs/j_missing/cancel")
    assert resp.status_code == 404


# -- delete ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_delete_204_when_terminal(client, registry):
    job_id = await _create_noop(client, steps=2, sleep_per_step_seconds=0.01)
    await _wait_for_status(registry, job_id, BackgroundJobStatus.SUCCEEDED)
    resp = await client.delete(f"/api/jobs/{job_id}")
    assert resp.status_code == 204
    assert job_id not in registry._jobs
    assert (await client.get("/api/jobs")).json() == []


@pytest.mark.asyncio
async def test_delete_409_when_in_flight(client, registry):
    job_id = await _create_noop(client)
    await _wait_for_status(registry, job_id, BackgroundJobStatus.RUNNING)
    resp = await client.delete(f"/api/jobs/{job_id}")
    assert resp.status_code == 409
    await registry.cancel(job_id)


@pytest.mark.asyncio
async def test_delete_unknown_404(client):
    resp = await client.delete("/api/jobs/j_missing")
    assert resp.status_code == 404


# -- wait --------------------------------------------------------------------


@pytest.mark.asyncio
async def test_wait_endpoint_200_terminal_record(client):
    resp = await client.post(
        "/api/jobs/noop", json={"params": {"steps": 3, "sleep_per_step_seconds": 0.02}}
    )
    job_id = resp.json()["job_id"]
    got = await client.get(f"/api/jobs/{job_id}/wait", timeout=10.0)
    assert got.status_code == 200, got.text
    body = got.json()
    assert body["id"] == job_id
    assert body["status"] == "succeeded"
    assert body["result"] == {"completed_steps": 3}


@pytest.mark.asyncio
async def test_wait_endpoint_404_unknown(client):
    resp = await client.get("/api/jobs/j_missing/wait")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_wait_endpoint_504_on_timeout(client, registry):
    job_id = await _create_noop(client, steps=50, sleep_per_step_seconds=0.05)
    await _wait_for_status(registry, job_id, BackgroundJobStatus.RUNNING)
    resp = await client.get(f"/api/jobs/{job_id}/wait", params={"timeout": 0.01})
    assert resp.status_code == 504
    await registry.cancel(job_id)


@pytest.mark.asyncio
async def test_create_wait_true_returns_terminal_record(client):
    resp = await client.post(
        "/api/jobs/noop",
        params={"wait": "true"},
        json={"params": {"steps": 3, "sleep_per_step_seconds": 0.02}},
        timeout=10.0,
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["id"].startswith("j_")
    assert body["status"] == "succeeded"
    assert body["result"] == {"completed_steps": 3}


@pytest.mark.asyncio
async def test_create_wait_false_returns_create_response(client, registry):
    resp = await client.post(
        "/api/jobs/noop",
        params={"wait": "false"},
        json={"params": {"steps": 50, "sleep_per_step_seconds": 0.05}},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["job_id"].startswith("j_")
    assert body["status"] in ("pending", "running")
    assert "result" not in body
    await registry.cancel(body["job_id"])


@pytest.mark.asyncio
async def test_create_wait_true_timeout_504(client, registry):
    resp = await client.post(
        "/api/jobs/noop",
        params={"wait": "true", "timeout": 0.01},
        json={"params": {"steps": 50, "sleep_per_step_seconds": 0.05}},
    )
    assert resp.status_code == 504
    # The job was still created and keeps running despite the awaiter timing out.
    running = [r for r in registry.list_jobs() if not r.status.is_terminal]
    assert len(running) == 1
    await registry.cancel(running[0].id)


# -- wiring ------------------------------------------------------------------


def test_connect_jobs_api_registers_noop_idempotently(monkeypatch):
    reg = JobRegistry(max_concurrent=2)
    monkeypatch.setattr(jobs_api, "job_registry", reg)
    app = FastAPI()
    connect_jobs_api(app)
    connect_jobs_api(app)  # second call must not raise
    assert "noop" in reg._workers
    assert "eval" in reg._workers


@pytest.mark.parametrize("name", ["wait", "evals"])
def test_route_segment_names_are_reserved_job_types(name):
    class ReservedWorker(NoopJobWorker):
        type_name = name

    with pytest.raises(ValueError, match="reserved"):
        JobRegistry(max_concurrent=2).register_type(ReservedWorker)


def test_static_job_routes_register_before_the_generic_create(app):
    # Routes match in registration order, so the static POST routes must come
    # before POST /api/jobs/{type}, or "wait" would be read as a job type.
    post_paths = [
        route.path
        for route in app.routes
        if "POST" in getattr(route, "methods", set())
        and getattr(route, "path", "").startswith("/api/jobs/")
    ]
    generic = post_paths.index("/api/jobs/{type}")
    assert post_paths.index("/api/jobs/wait") < generic
    assert post_paths.index("/api/jobs/evals/run") < generic
    assert post_paths.index("/api/jobs/evals/run_batch") < generic


# -- SSE ---------------------------------------------------------------------


def test_format_sse_wire_format():
    from app.desktop.studio_server.jobs.events import JobEvent

    event = JobEvent(event="job", data={"id": "j_abc", "status": "running"})
    wire = jobs_api._format_sse(event)
    assert wire == 'event: job\ndata: {"id": "j_abc", "status": "running"}\n\n'


@pytest.mark.asyncio
async def test_event_stream_forwards_snapshot_then_job(registry):
    # Unit-level test of the generator (independent of any HTTP transport): a
    # subscriber gets the initial snapshot, and a job created afterward produces
    # a `job` event. Proves pure-observer forwarding of the Phase 1 bus.
    stream = jobs_api._event_stream(job_id=None, type_name=None, project_id=None)
    try:
        first = await asyncio.wait_for(stream.__anext__(), timeout=3.0)
        assert first.startswith("event: snapshot\n")

        job = await registry.create(
            "noop", {"steps": 40, "sleep_per_step_seconds": 0.05}
        )
        # Drain until we see a job event for our job.
        deadline = asyncio.get_event_loop().time() + 3.0
        saw_job = False
        while asyncio.get_event_loop().time() < deadline:
            chunk = await asyncio.wait_for(stream.__anext__(), timeout=3.0)
            if chunk.startswith("event: job\n") and job.id in chunk:
                saw_job = True
                break
        assert saw_job
        await _safe_cancel(registry, job.id)
    finally:
        await stream.aclose()


def _parse_sse_block(block: str) -> tuple[str | None, dict | None]:
    event_name: str | None = None
    data: dict | None = None
    for line in block.splitlines():
        if line.startswith("event:"):
            event_name = line[len("event:") :].strip()
        elif line.startswith("data:"):
            data = json.loads(line[len("data:") :].strip())
    return event_name, data


# The SSE endpoint is now a correctly *infinite* stream (it pings forever until
# the client disconnects or the bus shuts down). httpx's ASGITransport runs the
# app to completion and buffers the whole body before returning a response, and
# its `receive()` only yields http.disconnect once the response is complete — so
# it cannot exercise an open-ended stream incrementally or simulate a mid-stream
# disconnect. We therefore drive `_event_stream` / `subscribe` directly for the
# streaming-content behavior, and keep one HTTP-level test that ends the stream
# via `events.shutdown()` so ASGITransport can return the buffered response.


async def _read_stream_until(stream, target: str, timeout: float = 3.0) -> dict:
    """Pull SSE blocks straight from the `_event_stream` async generator until
    one matches `target`; return its parsed data."""
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        chunk = await asyncio.wait_for(stream.__anext__(), timeout=timeout)
        event_name, data = _parse_sse_block(chunk)
        if event_name == target and data is not None:
            return data
    raise AssertionError(f"did not see event '{target}' within {timeout}s")


def _parse_sse_body(body: str) -> list[tuple[str | None, dict | None]]:
    return [_parse_sse_block(b) for b in body.split("\n\n") if b.strip()]


@pytest.mark.asyncio
async def test_sse_endpoint_returns_event_stream_and_ends_on_shutdown(app, registry):
    # Full HTTP path: correct status + content-type and an initial snapshot.
    # The stream is infinite, and ASGITransport buffers the whole body, so we
    # end it with events.shutdown() (the same hook the server uses on reload)
    # to let the buffered response come back.
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test"
    ) as http_client:
        get = asyncio.ensure_future(http_client.get("/api/jobs/events"))
        # Wait until the endpoint's subscription is registered, then shut the
        # bus so the (otherwise infinite) stream returns.
        for _ in range(300):
            if registry.events._subscribers:
                break
            await asyncio.sleep(0.01)
        else:
            raise AssertionError("SSE subscription never registered")
        registry.events.shutdown()

        response = await asyncio.wait_for(get, timeout=3.0)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        blocks = _parse_sse_body(response.text)
        assert ("snapshot", {"jobs": []}) in blocks


@pytest.mark.asyncio
async def test_event_stream_emits_keepalive_ping(registry, monkeypatch):
    # The keepalive is the regression we fixed: a timeout must yield a `: ping`
    # comment WITHOUT finalizing the generator, so MANY pings arrive over time.
    monkeypatch.setattr(jobs_api, "KEEPALIVE_SECONDS", 0.05)
    stream = jobs_api._event_stream(job_id=None, type_name=None, project_id=None)
    try:
        first = await asyncio.wait_for(stream.__anext__(), timeout=3.0)
        assert first.startswith("event: snapshot\n")
        # Two consecutive pings prove the stream survives repeated timeouts.
        for _ in range(2):
            chunk = await asyncio.wait_for(stream.__anext__(), timeout=3.0)
            assert chunk == ": ping\n\n"
    finally:
        await stream.aclose()


@pytest.mark.asyncio
async def test_event_stream_filters_by_job_id(registry):
    # Both jobs run; only `target`'s events reach a job_id-filtered stream.
    other = await registry.create("noop", {"steps": 40, "sleep_per_step_seconds": 0.05})
    target = await registry.create(
        "noop", {"steps": 40, "sleep_per_step_seconds": 0.05}
    )
    stream = jobs_api._event_stream(job_id=target.id, type_name=None, project_id=None)
    try:
        snapshot = await _read_stream_until(stream, "snapshot")
        snapshot_ids = {j["id"] for j in snapshot["jobs"]}
        assert target.id in snapshot_ids
        assert other.id not in snapshot_ids

        # Every live event that arrives is for the target, never `other`.
        data = await _read_stream_until(stream, "job")
        assert data["id"] == target.id
    finally:
        await stream.aclose()
    await _safe_cancel(registry, other.id)
    await _safe_cancel(registry, target.id)


@pytest.mark.asyncio
async def test_event_stream_disconnect_leaves_job_running(registry):
    """The decoupling guarantee: dropping the SSE stream mid-run must NOT stop
    the job. Only explicit cancel/pause stops a job. Closing the generator is
    exactly what CancellableStreamingResponse does on a real client disconnect."""
    job = await registry.create("noop", {"steps": 6, "sleep_per_step_seconds": 0.05})

    stream = jobs_api._event_stream(job_id=None, type_name=None, project_id=None)
    await _read_stream_until(stream, "snapshot")
    # Observe at least one live job event so we know the run is underway.
    await _read_stream_until(stream, "job")
    # Simulate the client disconnecting mid-stream.
    await stream.aclose()

    assert registry._jobs[job.id].status in (
        BackgroundJobStatus.RUNNING,
        BackgroundJobStatus.SUCCEEDED,
    )
    await _wait_for_status(registry, job.id, BackgroundJobStatus.SUCCEEDED)
    assert registry._jobs[job.id].result == {"completed_steps": 6}


# -- eval jobs (typed endpoint) ------------------------------------------------


_EVAL_RUN_PATH = "/api/jobs/evals/run"
_EVAL_BATCH_PATH = "/api/jobs/evals/run_batch"

_EVAL_PARAMS = {
    "project_id": "p_split",
    "task_id": "t_split",
    "eval_id": "e_split",
    "eval_config_id": "ec_split",
    "run_config_id": "rc_split",
    "concurrency": None,
    "split": "test",
    "item_ids": None,
    "judge": True,
}


def _eval_params(**overrides) -> dict:
    return {**_EVAL_PARAMS, **overrides}


@pytest.fixture
def stub_eval_worker(monkeypatch):
    """Keep the EvalJobWorker's run off disk: compute_state is a no-op and run
    returns a fixed result. Request checks and describe() still read disk."""

    async def fake_compute_state(self, params):
        return None

    async def fake_run(self, params, ctx):
        return EvalJobResult(total=0, success=0, error=0)

    monkeypatch.setattr(EvalJobWorker, "compute_state", fake_compute_state)
    monkeypatch.setattr(EvalJobWorker, "run", fake_run)


@pytest.fixture
def split_eval(tmp_path):
    """A real on-disk eval with a test and a train split but no val split, plus
    the eval config and run config that _EVAL_PARAMS names.

    task_from_id binds project_from_id into kiln_server.task_api, so it is
    patched there (the name as looked up), not at its definition site.
    """
    project = Project(
        id="p_split", name="Split Project", path=tmp_path / "project.kiln"
    )
    project.save_to_file()
    task = Task(
        id="t_split",
        name="Split Task",
        description="test",
        instruction="do the thing",
        parent=project,
    )
    task.save_to_file()
    eval = Eval(
        id="e_split",
        name="Split Eval",
        description="test",
        eval_set_filter_id="tag::eval_set",
        train_set_filter_id="tag::train_set",
        output_scores=[
            EvalOutputScore(
                name="Accuracy",
                instruction="Check accuracy",
                type=TaskOutputRatingType.pass_fail,
            ),
        ],
        parent=task,
    )
    eval.save_to_file()
    EvalConfig(
        id="ec_split",
        name="Split Eval Config",
        model_name="gpt-4",
        model_provider="openai",
        properties={"eval_steps": ["step1"]},
        parent=eval,
    ).save_to_file()
    TaskRunConfig(
        id="rc_split",
        name="Split Run Config",
        description="test",
        run_config_properties=KilnAgentRunConfigProperties(
            model_name="gpt-4",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
            structured_output_mode=StructuredOutputMode.json_schema,
        ),
        parent=task,
    ).save_to_file()
    with patch("kiln_server.task_api.project_from_id", return_value=project):
        yield eval


def _make_split_item(eval: Eval, tag: str) -> TaskRun:
    task = eval.parent_task()
    assert task is not None
    task_run = TaskRun(
        parent=task,
        input="test",
        input_source=DataSource(
            type=DataSourceType.synthetic,
            properties={
                "model_name": "gpt-4",
                "model_provider": "openai",
                "adapter_name": "test_adapter",
            },
        ),
        tags=[tag],
        output=TaskOutput(output="test"),
    )
    task_run.save_to_file()
    return task_run


@pytest.mark.asyncio
async def test_run_eval_job_creates_typed_eval_job(
    client, registry, stub_eval_worker, split_eval
):
    resp = await client.post(_EVAL_RUN_PATH, json=_EVAL_PARAMS)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] in {
        BackgroundJobStatus.PENDING.value,
        BackgroundJobStatus.RUNNING.value,
    }

    job = registry._jobs[body["job_id"]]
    assert job.type == "eval"
    assert job.project_id == "p_split"
    assert job.params == _EVAL_PARAMS
    # describe() runs unstubbed against the fixture's entities, and registry.create
    # swallows its exceptions. A populated block proves it succeeded.
    assert job.properties is not None
    assert job.properties["eval_name"] == "Split Eval"


@pytest.mark.asyncio
async def test_run_eval_job_without_a_split_422(client, registry, stub_eval_worker):
    params = {k: v for k, v in _EVAL_PARAMS.items() if k != "split"}
    resp = await client.post(_EVAL_RUN_PATH, json=params)

    assert resp.status_code == 422, resp.text
    assert registry._jobs == {}


@pytest.mark.asyncio
async def test_run_eval_job_with_a_split_the_eval_lacks_422(
    client, registry, stub_eval_worker, split_eval
):
    resp = await client.post(_EVAL_RUN_PATH, json=_eval_params(split="val"))

    assert resp.status_code == 422, resp.text
    # This test app is a bare FastAPI without the studio's error-shape handlers, so
    # assert on the raw body rather than a field name the real app would rewrite.
    assert "'val' split" in resp.text
    assert "e_split" in resp.text
    assert registry._jobs == {}


@pytest.mark.asyncio
async def test_run_eval_job_with_an_unknown_eval_404(
    client, registry, stub_eval_worker, split_eval
):
    resp = await client.post(_EVAL_RUN_PATH, json=_eval_params(eval_id="e_missing"))

    assert resp.status_code == 404, resp.text
    assert registry._jobs == {}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("override", "missing"),
    [
        ({"eval_config_id": "ec_missing"}, "ec_missing"),
        ({"run_config_id": "rc_missing"}, "rc_missing"),
    ],
)
async def test_run_eval_job_with_an_unknown_config_404(
    client, registry, stub_eval_worker, split_eval, override, missing
):
    resp = await client.post(_EVAL_RUN_PATH, json=_eval_params(**override))

    assert resp.status_code == 404, resp.text
    assert missing in resp.text
    assert registry._jobs == {}


@pytest.mark.asyncio
async def test_run_eval_job_with_a_v1_judge_on_eval_inputs_400(
    client, registry, stub_eval_worker, split_eval
):
    task = split_eval.parent_task()
    assert task is not None
    input_eval = Eval(
        id="e_inputs",
        name="Input Eval",
        description="test",
        splits={"test": EvalInputSplit(filter_id="tag::inputs")},
        output_scores=split_eval.output_scores,
        parent=task,
    )
    input_eval.save_to_file()
    EvalConfig(
        id="ec_inputs",
        name="V1 Judge",
        model_name="gpt-4",
        model_provider="openai",
        properties={"eval_steps": ["step1"]},
        parent=input_eval,
    ).save_to_file()

    resp = await client.post(
        _EVAL_RUN_PATH,
        json=_eval_params(eval_id="e_inputs", eval_config_id="ec_inputs"),
    )

    assert resp.status_code == 400, resp.text
    assert registry._jobs == {}


@pytest.mark.asyncio
async def test_run_eval_job_with_undrivable_multi_turn_items_400(
    client, registry, stub_eval_worker, split_eval
):
    with patch.object(
        EvalRunner,
        "validate_multi_turn_drive_readiness",
        side_effect=ValueError("run config 'MCP one' is not a Kiln agent config"),
    ):
        resp = await client.post(_EVAL_RUN_PATH, json=_EVAL_PARAMS)

    assert resp.status_code == 400, resp.text
    assert "MCP one" in resp.text
    assert registry._jobs == {}


@pytest.mark.asyncio
async def test_run_eval_job_drive_only_with_a_v1_judge(
    client, registry, stub_eval_worker, split_eval
):
    resp = await client.post(_EVAL_RUN_PATH, json=_eval_params(judge=False))

    assert resp.status_code == 201, resp.text
    assert registry._jobs[resp.json()["job_id"]].params["judge"] is False


@pytest.fixture
def openenv_eval(split_eval):
    """An EvalInput-backed eval with a V2 judge, a run config that lists the tools of
    an environment in the project, and two items: one in that environment, one with no environment. The
    server is never reached: the check needs none."""
    task = split_eval.parent_task()
    assert task is not None
    project = task.parent_project()
    assert project is not None
    openenv_server = OpenEnvServer(
        id="offline_openenv_server",
        name="Offline",
        url="http://127.0.0.1:1",
        parent=project,
    )
    openenv_server.save_to_file()
    eval = Eval(
        id="e_openenv",
        name="Environment Eval",
        description="test",
        splits={"test": EvalInputSplit(filter_id="tag::openenv_items")},
        output_scores=split_eval.output_scores,
        parent=task,
    )
    eval.save_to_file()
    EvalConfig(
        id="ec_openenv",
        name="Exact Match",
        config_type=EvalConfigType.v2,
        properties=ExactMatchProperties(expected_value="x"),
        parent=eval,
    ).save_to_file()
    TaskRunConfig(
        id="rc_openenv",
        name="Environment Run Config",
        run_config_properties=KilnAgentRunConfigProperties(
            model_name="gpt-4",
            model_provider_name=ModelProviderName.openai,
            prompt_id="simple_prompt_builder",
            structured_output_mode=StructuredOutputMode.json_schema,
            tools_config=ToolsRunConfig(
                tools=[build_openenv_tool_id(openenv_server.id, "append_note")]
            ),
        ),
        parent=task,
    ).save_to_file()
    for item_id, openenv_reset in [
        (
            "ei_in_openenv",
            OpenEnvReset(openenv_server_id=openenv_server.id, reset_kwargs={}),
        ),
        ("ei_no_openenv_server", None),
    ]:
        EvalInput(
            id=item_id,
            data=SingleTurnEvalInputData(user_message=UserMessage(text="hi")),
            tags=["openenv_items"],
            openenv_reset=openenv_reset,
            parent=task,
        ).save_to_file()
    return eval


_OPENENV_EVAL_PARAMS = _eval_params(
    eval_id="e_openenv",
    eval_config_id="ec_openenv",
    run_config_id="rc_openenv",
)


@pytest.mark.asyncio
async def test_run_eval_job_with_an_item_outside_its_openenv_400(
    client, registry, stub_eval_worker, openenv_eval
):
    resp = await client.post(_EVAL_RUN_PATH, json=_OPENENV_EVAL_PARAMS)

    assert resp.status_code == 400, resp.text
    assert "have no openenv_reset: ei_no_openenv_server" in resp.text
    assert "ei_in_openenv" not in resp.text
    assert registry._jobs == {}


@pytest.mark.asyncio
async def test_run_eval_job_checks_only_the_requested_items_in_their_openenv_servers(
    client, registry, stub_eval_worker, openenv_eval
):
    resp = await client.post(
        _EVAL_RUN_PATH,
        json={**_OPENENV_EVAL_PARAMS, "item_ids": ["ei_in_openenv"]},
    )

    assert resp.status_code == 201, resp.text


def _torn_read() -> json.JSONDecodeError:
    # What a load raises on a file that another writer has truncated and not yet
    # written.
    return json.JSONDecodeError("Expecting value", "", 0)


@pytest.mark.asyncio
async def test_run_eval_job_reads_again_after_a_torn_read(
    client, registry, stub_eval_worker, split_eval, monkeypatch
):
    monkeypatch.setattr("kiln_ai.utils.torn_read.TORN_READ_RETRY_DELAY_SECONDS", 0)
    original = jobs_api.task_run_config_from_id
    calls: list[int] = []

    def task_run_config_from_id(*args):
        calls.append(1)
        if len(calls) == 1:
            raise _torn_read()
        return original(*args)

    monkeypatch.setattr(jobs_api, "task_run_config_from_id", task_run_config_from_id)

    resp = await client.post(_EVAL_RUN_PATH, json=_EVAL_PARAMS)

    assert resp.status_code == 201, resp.text
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_run_eval_job_is_503_when_the_read_stays_torn(
    client, registry, stub_eval_worker, split_eval, monkeypatch
):
    # A file that is still unreadable after the retry is a server state, not a bad
    # request: the client can try again.
    monkeypatch.setattr("kiln_ai.utils.torn_read.TORN_READ_RETRY_DELAY_SECONDS", 0)

    def task_run_config_from_id(*args):
        raise _torn_read()

    monkeypatch.setattr(jobs_api, "task_run_config_from_id", task_run_config_from_id)

    resp = await client.post(_EVAL_RUN_PATH, json=_EVAL_PARAMS)

    assert resp.status_code == 503, resp.text
    assert "try again" in resp.json()["detail"]
    assert resp.headers["retry-after"] == "1"
    assert registry._jobs == {}


@pytest.mark.asyncio
async def test_run_eval_job_torn_read_in_the_runner_check_is_503_not_400(
    client, registry, stub_eval_worker, split_eval, monkeypatch
):
    # JSONDecodeError is a ValueError. The runner check maps a ValueError to 400,
    # so a torn read there must not be taken for a bad request.
    monkeypatch.setattr("kiln_ai.utils.torn_read.TORN_READ_RETRY_DELAY_SECONDS", 0)
    with patch.object(
        EvalRunner, "validate_multi_turn_drive_readiness", side_effect=_torn_read()
    ):
        resp = await client.post(_EVAL_RUN_PATH, json=_EVAL_PARAMS)

    assert resp.status_code == 503, resp.text
    assert registry._jobs == {}


@pytest.mark.asyncio
async def test_run_eval_job_with_an_invalid_split_value_422(
    client, registry, stub_eval_worker, split_eval
):
    resp = await client.post(_EVAL_RUN_PATH, json=_eval_params(split="holdout"))

    assert resp.status_code == 422, resp.text
    assert registry._jobs == {}


@pytest.mark.asyncio
async def test_run_eval_job_with_items_outside_the_split_422(
    client, registry, stub_eval_worker, split_eval
):
    inside = _make_split_item(split_eval, "train_set")
    other_split = _make_split_item(split_eval, "eval_set")

    resp = await client.post(
        _EVAL_RUN_PATH,
        json=_eval_params(split="train", item_ids=[inside.id, other_split.id, "nope"]),
    )

    assert resp.status_code == 422, resp.text
    assert str(other_split.id) in resp.text
    assert "nope" in resp.text
    assert str(inside.id) not in resp.text
    assert registry._jobs == {}


@pytest.mark.asyncio
async def test_run_eval_job_with_empty_item_ids_422(
    client, registry, stub_eval_worker, split_eval
):
    resp = await client.post(_EVAL_RUN_PATH, json=_eval_params(item_ids=[]))

    assert resp.status_code == 422, resp.text
    assert registry._jobs == {}


@pytest.mark.asyncio
async def test_run_eval_job_with_concurrency_above_the_max_422(
    client, registry, stub_eval_worker, split_eval
):
    resp = await client.post(
        _EVAL_RUN_PATH, json=_eval_params(concurrency=JOB_MAX_CONCURRENCY + 1)
    )

    assert resp.status_code == 422, resp.text
    assert "concurrency" in resp.text
    assert registry._jobs == {}


@pytest.mark.asyncio
async def test_run_eval_job_with_concurrency_at_the_max_201(
    client, registry, stub_eval_worker, split_eval
):
    resp = await client.post(
        _EVAL_RUN_PATH, json=_eval_params(concurrency=JOB_MAX_CONCURRENCY)
    )

    assert resp.status_code == 201, resp.text


@pytest.mark.asyncio
async def test_run_eval_job_invalid_params_422(client, registry):
    resp = await client.post(_EVAL_RUN_PATH, json={"project_id": "p_split"})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_generic_create_refuses_a_type_with_a_typed_endpoint(
    client, registry, split_eval
):
    # The generic route is agent-allowed; the typed route asks for approval and
    # checks the split. The generic route must not be a way around either.
    resp = await client.post("/api/jobs/eval", json={"params": _EVAL_PARAMS})

    assert resp.status_code == 400, resp.text
    assert _EVAL_RUN_PATH in resp.json()["detail"]
    assert registry._jobs == {}


class _NotOptedInWorker(JobWorker[_EmptyParams, _EmptyResult]):
    type_name = "not_opted_in"
    params_model = _EmptyParams
    result_model = _EmptyResult

    async def run(self, params, ctx):
        return _EmptyResult()


@pytest.mark.asyncio
async def test_generic_create_refuses_a_type_that_did_not_opt_in(client, registry):
    # The generic route lets an agent create a job without approval, so a worker
    # that declares nothing is refused there rather than allowed by default.
    registry.register_type(_NotOptedInWorker)

    resp = await client.post("/api/jobs/not_opted_in", json={"params": {}})

    assert resp.status_code == 400, resp.text
    assert registry._jobs == {}


def test_eval_endpoints_agent_policy(app):
    schema = app.openapi()
    run = schema["paths"][_EVAL_RUN_PATH]["post"]["x-agent-policy"]
    assert run["permission"] == "allow"
    assert run["requires_approval"] is True
    batch = schema["paths"][_EVAL_BATCH_PATH]["post"]["x-agent-policy"]
    assert batch["permission"] == "allow"
    assert batch["requires_approval"] is True
    assert "several evals" in batch["approval_description"]
    wait = schema["paths"]["/api/jobs/wait"]["post"]["x-agent-policy"]
    assert wait["permission"] == "allow"
    assert wait["requires_approval"] is False


# -- eval jobs: the contract an external client relies on ---------------------


class _ScriptedRunJob:
    """Stands in for EvalRunner.run_job: stores an EvalRun for each item, except
    items in `failing`, which raise the way a failed judge call does."""

    def __init__(self) -> None:
        self.failing: set[str] = set()
        self.seen: list[str] = []

    async def run_job(self, runner, job) -> bool:
        item_id = str(job.item.id)
        self.seen.append(item_id)
        if item_id in self.failing:
            raise ValueError(f"judge failed on {item_id}")
        EvalRun(
            parent=job.eval_config,
            dataset_id=job.item.id,
            task_run_config_id=job.task_run_config.id,
            input="test",
            output="test",
            scores={"accuracy": 1.0},
        ).save_to_file()
        return True


@pytest.fixture
def scripted_run_job():
    script = _ScriptedRunJob()

    async def run_job(runner, job) -> bool:
        return await script.run_job(runner, job)

    with patch("kiln_ai.adapters.eval.eval_runner.EvalRunner.run_job", new=run_job):
        yield script


async def _run_eval_job(client, **overrides) -> tuple[dict, list[dict]]:
    created = await client.post(_EVAL_RUN_PATH, json=_eval_params(**overrides))
    assert created.status_code == 201, created.text
    job_id = created.json()["job_id"]
    waited = await client.post(
        "/api/jobs/wait", json={"ids": [job_id], "timeout": 10.0}, timeout=10.0
    )
    assert waited.status_code == 200, waited.text
    assert waited.json()[0]["id"] == job_id
    # GET reconciles against disk, which is where a lost error count would show.
    record = (await client.get(f"/api/jobs/{job_id}")).json()
    errors = (await client.get(f"/api/jobs/{job_id}/errors")).json()
    return record, errors


@pytest.mark.asyncio
async def test_eval_job_contract_failures_retries_and_skips(
    client, registry, split_eval, scripted_run_job
):
    items = [_make_split_item(split_eval, "train_set") for _ in range(3)]
    _make_split_item(split_eval, "eval_set")
    failing_id = str(items[1].id)
    scripted_run_job.failing = {failing_id}

    # A failed item does not fail the job. It stays counted in progress.error, and
    # its row in the error log names the item, the run config and the store.
    record, errors = await _run_eval_job(client, split="train")
    assert record["status"] == "succeeded"
    assert record["progress"]["total"] == 3
    assert record["progress"]["success"] == 2
    assert record["progress"]["error"] == 1
    assert record["result"] == {
        "total": 3,
        "success": 2,
        "error": 1,
        "driven_runs": None,
    }
    assert len(errors) == 1
    assert "judge failed" in errors[0]["error_message"]
    assert errors[0]["dataset_id"] == failing_id
    assert errors[0]["run_config_id"] == "rc_split"
    assert errors[0]["item_source"] == "task_run"

    # The failed item stored no EvalRun, so the next job runs it and only it.
    # The total still covers the split, and the scored items count as success.
    scripted_run_job.failing = set()
    scripted_run_job.seen.clear()
    record, errors = await _run_eval_job(client, split="train")
    assert scripted_run_job.seen == [failing_id]
    assert record["status"] == "succeeded"
    assert record["progress"]["total"] == 3
    assert record["progress"]["success"] == 3
    assert record["progress"]["error"] == 0
    assert errors == []

    # A combination that is fully measured runs no item at all. The registry sees
    # it complete on disk before run() starts, so the job has progress but no result.
    scripted_run_job.seen.clear()
    record, _ = await _run_eval_job(client, split="train")
    assert scripted_run_job.seen == []
    assert record["status"] == "succeeded"
    assert record["progress"]["total"] == 3
    assert record["progress"]["success"] == 3
    assert record["progress"]["error"] == 0
    assert record["result"] is None


@pytest.mark.asyncio
async def test_eval_job_item_ids_narrow_the_job(
    client, registry, split_eval, scripted_run_job
):
    items = [_make_split_item(split_eval, "train_set") for _ in range(4)]
    named = [str(items[0].id), str(items[2].id)]

    record, _ = await _run_eval_job(client, split="train", item_ids=named)
    assert sorted(scripted_run_job.seen) == sorted(named)
    assert record["status"] == "succeeded"
    assert record["progress"]["total"] == 2
    assert record["progress"]["success"] == 2

    # The rows the subset stored are reused: the full split runs only the rest,
    # and its total covers the whole split.
    scripted_run_job.seen.clear()
    record, _ = await _run_eval_job(client, split="train")
    assert sorted(scripted_run_job.seen) == sorted([str(items[1].id), str(items[3].id)])
    assert record["progress"]["total"] == 4
    assert record["progress"]["success"] == 4


# -- multi-job wait -------------------------------------------------------------


@pytest.mark.asyncio
async def test_wait_many_endpoint_returns_records_in_id_order(client, registry):
    a = await _create_noop(client, steps=3, sleep_per_step_seconds=0.02)
    b = await _create_noop(client, steps=1, sleep_per_step_seconds=0.01)
    got = await client.post(
        "/api/jobs/wait", json={"ids": [a, b, a], "timeout": 10.0}, timeout=10.0
    )
    assert got.status_code == 200, got.text
    body = got.json()
    assert [r["id"] for r in body] == [a, b, a]
    assert all(r["status"] == "succeeded" for r in body)


@pytest.mark.asyncio
async def test_wait_many_endpoint_empty_ids_returns_empty(client):
    got = await client.post("/api/jobs/wait", json={})
    assert got.status_code == 200
    assert got.json() == []


@pytest.mark.asyncio
async def test_wait_many_endpoint_rejects_an_unknown_field(client):
    got = await client.post("/api/jobs/wait", json={"job_ids": ["j_1"]})
    assert got.status_code == 422
    assert got.json()["detail"][0]["loc"] == ["body", "job_ids"]


@pytest.mark.asyncio
async def test_wait_many_endpoint_404_unknown(client, registry):
    job_id = await _create_noop(client, steps=2, sleep_per_step_seconds=0.02)
    resp = await client.post("/api/jobs/wait", json={"ids": [job_id, "j_missing"]})
    assert resp.status_code == 404
    await _safe_cancel(registry, job_id)


@pytest.mark.asyncio
async def test_wait_many_endpoint_504_on_timeout(client, registry):
    fast = await _create_noop(client, steps=1, sleep_per_step_seconds=0.01)
    slow = await _create_noop(client, steps=50, sleep_per_step_seconds=0.05)
    await _wait_for_status(registry, slow, BackgroundJobStatus.RUNNING)
    resp = await client.post(
        "/api/jobs/wait", json={"ids": [fast, slow], "timeout": 0.05}
    )
    assert resp.status_code == 504
    await registry.cancel(slow)


@pytest.mark.asyncio
async def test_wait_many_endpoint_rejects_an_unbounded_timeout(client):
    resp = await client.post("/api/jobs/wait", json={"ids": [], "timeout": 3601})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_identical_eval_job_request_returns_the_unfinished_job(
    client, registry, split_eval, monkeypatch
):
    # Two identical requests while the first job is still running get the same job,
    # so the same items are not scored (and paid for) twice. Concurrency is not part
    # of the identity; a different split is a different job.
    release = asyncio.Event()

    async def fake_compute_state(self, params):
        return None

    async def held_run(self, params, ctx):
        await release.wait()
        return EvalJobResult(total=0, success=0, error=0)

    monkeypatch.setattr(EvalJobWorker, "compute_state", fake_compute_state)
    monkeypatch.setattr(EvalJobWorker, "run", held_run)
    try:
        first = await client.post(_EVAL_RUN_PATH, json=_EVAL_PARAMS)
        again = await client.post(_EVAL_RUN_PATH, json=_eval_params(concurrency=5))
        other = await client.post(_EVAL_RUN_PATH, json=_eval_params(split="train"))
    finally:
        release.set()

    assert first.status_code == 201, first.text
    assert again.status_code == 201, again.text
    assert other.status_code == 201, other.text
    assert again.json()["job_id"] == first.json()["job_id"]
    assert other.json()["job_id"] != first.json()["job_id"]
    assert len(registry._jobs) == 2


@pytest.mark.asyncio
async def test_identical_eval_job_request_returns_a_paused_job_as_is(
    client, registry, split_eval, monkeypatch
):
    # A pause that the user set stays in place: an identical request gets the paused
    # job back with status paused, and does not resume it. A wait on it times out
    # until someone resumes it, so the client reads `status` and resumes it itself.
    release = asyncio.Event()

    async def fake_compute_state(self, params):
        return None

    async def held_run(self, params, ctx):
        await release.wait()
        return EvalJobResult(total=0, success=0, error=0)

    monkeypatch.setattr(EvalJobWorker, "compute_state", fake_compute_state)
    monkeypatch.setattr(EvalJobWorker, "run", held_run)
    try:
        first = await client.post(_EVAL_RUN_PATH, json=_EVAL_PARAMS)
        assert first.status_code == 201, first.text
        job_id = first.json()["job_id"]
        await _wait_for_status(registry, job_id, BackgroundJobStatus.RUNNING)
        paused = await client.post(f"/api/jobs/{job_id}/pause")
        assert paused.status_code == 202, paused.text

        again = await client.post(_EVAL_RUN_PATH, json=_EVAL_PARAMS)
        assert again.status_code == 201, again.text
        assert again.json() == {"job_id": job_id, "status": "paused"}
        assert registry._jobs[job_id].status == BackgroundJobStatus.PAUSED
        assert len(registry._jobs) == 1

        waited = await client.post(
            "/api/jobs/wait", json={"ids": [job_id], "timeout": 0.1}
        )
        assert waited.status_code == 504

        resumed = await client.post(f"/api/jobs/{job_id}/resume")
        assert resumed.status_code == 202, resumed.text
        await _wait_for_status(registry, job_id, BackgroundJobStatus.RUNNING)
    finally:
        release.set()
    await _wait_for_status(registry, job_id, BackgroundJobStatus.SUCCEEDED)


@pytest.mark.asyncio
async def test_run_eval_job_drive_only_creates_an_unpausable_job(
    client, registry, stub_eval_worker, openenv_eval
):
    params = _eval_params(
        eval_id="e_openenv",
        eval_config_id="ec_openenv",
        run_config_id="rc_openenv",
        item_ids=["ei_in_openenv"],
        judge=False,
    )
    first = await client.post(_EVAL_RUN_PATH, json=params)
    second = await client.post(_EVAL_RUN_PATH, json=params)

    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text
    # Never deduplicated: each drive-only job is its own measurement.
    assert first.json()["job_id"] != second.json()["job_id"]
    job = registry._jobs[first.json()["job_id"]]
    assert job.params["judge"] is False
    assert job.supports_pause is False


@pytest.mark.parametrize("role", ["tuner_build", "chat", "open"])
async def test_role_can_start_held_out_eval_and_only_read_allowed_traces(
    registry, split_eval, role
):
    from kiln_ai.adapters.eval.base_eval import TaskRunGenerator
    from kiln_ai.datamodel.eval import TaskRunSplit

    from app.desktop.desktop_server import make_app

    split_eval.set_split("val", TaskRunSplit(filter_id="tag::withheld"))
    split_eval.save_to_file()
    item = _make_split_item(split_eval, "withheld")
    assert item.id
    task = split_eval.parent_task()

    async def generate(self, eval_job_item, run_config_id):
        return TaskRun(
            parent=task,
            input=eval_job_item.input,
            output=TaskOutput(
                output="private output",
                source=DataSource(
                    type=DataSourceType.synthetic,
                    run_config_id=run_config_id,
                    properties={
                        "model_name": "test",
                        "model_provider": "test",
                        "adapter_name": "test",
                    },
                ),
            ),
        )

    headers = {"X-Kiln-Role": role}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=make_app()), base_url="http://test"
    ) as api:
        with patch.object(TaskRunGenerator, "run_task", new=generate):
            resp = await api.post(
                _EVAL_RUN_PATH,
                json=_eval_params(split="val", judge=False),
                headers=headers,
            )
            assert resp.status_code == 201, resp.text
            waited = await api.post(
                "/api/jobs/wait",
                json={"ids": [resp.json()["job_id"]], "timeout": 10},
                headers=headers,
            )
        if role != "open":
            if role == "chat":
                assert waited.status_code == 200
                assert waited.json()[0]["result"] is None
            else:
                assert waited.status_code == 403
            assert item.id not in waited.text
            waited = await api.post(
                "/api/jobs/wait", json={"ids": [resp.json()["job_id"]]}
            )
        assert waited.status_code == 200
        [job] = waited.json()
        assert job["status"] == "succeeded" and job["result"]["success"] == 1, job
        [driven] = job["result"]["driven_runs"]
        assert driven["item_id"] == item.id and "private output" not in waited.text
        url = f"/api/projects/p_split/tasks/t_split/runs/{driven['task_run_id']}"
        assert (await api.get(url)).json()["output"]["output"] == "private output"
        assert (await api.get(url, headers=headers)).status_code == (
            200 if role == "open" else 403
        )
        with patch.object(
            EvalJobWorker,
            "run",
            return_value=EvalJobResult(total=1, success=1, error=0),
        ):
            judged = await api.post(
                _EVAL_RUN_PATH,
                json=_eval_params(split="val", judge=True),
                headers=headers,
            )
            assert judged.status_code == 201
            await api.post(
                "/api/jobs/wait",
                json={"ids": [judged.json()["job_id"]], "timeout": 10},
                headers=headers,
            )


async def test_held_out_diagnostics_are_private_on_all_job_reads(
    registry, split_eval, monkeypatch
):
    from kiln_ai.datamodel.eval import TaskRunSplit

    from app.desktop.desktop_server import make_app

    split_eval.set_split("val", TaskRunSplit(filter_id="tag::withheld"))
    split_eval.save_to_file()
    held = _make_split_item(split_eval, "withheld")
    assert held.id
    marker = "synthetic-private-validation-message"

    async def fail(self, params, ctx):
        await ctx.report_progress(0, error=1, total=1, message=marker)
        await ctx.report_error(marker, dataset_id=held.id)
        raise RuntimeError(marker)

    monkeypatch.setattr(EvalJobWorker, "run", fail)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=make_app()), base_url="http://test"
    ) as api:
        created = await api.post(
            _EVAL_RUN_PATH, json=_eval_params(split="val", item_ids=[held.id])
        )
        assert created.status_code == 201, created.text
        job_id = created.json()["job_id"]
        path = f"/api/jobs/{job_id}"
        full = await api.get(path + "/wait")
        run_id = full.json()["run_id"]
        assert (
            marker in (await api.get(path + "/errors", params={"run_id": run_id})).text
        )
        assert (
            await api.get("/api/jobs/another/errors", params={"run_id": run_id})
        ).json() == []
        for role in ("chat", "tuner_build"):
            headers = {"X-Kiln-Role": role}
            for response in (
                await api.get("/api/jobs", headers=headers),
                await api.get(path, headers=headers),
                await api.get(path + "/result", headers=headers),
                await api.get(path + "/wait", headers=headers),
                await api.post(
                    "/api/jobs/wait", json={"ids": [job_id]}, headers=headers
                ),
                await api.get(
                    path + "/errors", params={"run_id": run_id}, headers=headers
                ),
            ):
                assert response.status_code in {200, 403, 404}, response.text
                assert marker not in response.text and held.id not in response.text
        safe = await api.get(path, headers={"X-Kiln-Role": "chat"})
        assert (
            safe.json()["status"] == "failed" and safe.json()["progress"]["error"] == 1
        )
        headers = {"X-Kiln-Role": "chat"}
        monkeypatch.setattr(jobs_api, "job_registry", JobRegistry())
        params = {"run_id": run_id}
        assert marker in (await api.get(path + "/errors", params=params)).text
        assert (
            await api.get(path + "/errors", params=params, headers=headers)
        ).json() == []
        legacy_id = str(uuid.uuid4())
        error_log.append_error(legacy_id, {"error_message": marker})
        assert (
            await api.get(
                path + "/errors", params={"run_id": legacy_id}, headers=headers
            )
        ).json() == []


def test_shared_job_view_limits_background_payloads_to_eval_data(split_eval):
    from fastapi import HTTPException
    from kiln_server.access import ROLES
    from kiln_server.access.eval_access import EvalAccess

    from app.desktop.studio_server.jobs.api import _visible_job
    from app.desktop.studio_server.jobs.models import JobRecord

    access = EvalAccess(ROLES["tuner_build"])
    job = JobRecord(
        id="job",
        type=EvalJobWorker.type_name,
        status=BackgroundJobStatus.SUCCEEDED,
        params=_eval_params(split="train"),
        result={"total": 1, "success": 1, "error": 0},
        properties={"private": "worker description"},
        metadata={"private": "extra"},
    )
    seen = _visible_job(job, access)
    assert seen.result["success"] == 1
    assert seen.metadata == {} and seen.properties is None
    for restricted in (
        job.model_copy(update={"type": "other"}),
        job.model_copy(update={"params": _eval_params(split="test")}),
    ):
        with pytest.raises(HTTPException) as error:
            _visible_job(restricted, access)
        assert error.value.status_code == 403


async def test_shared_roles_read_a_fresh_guarded_tool_trace(registry, split_eval):
    from kiln_ai.adapters.eval.base_eval import TaskRunGenerator
    from kiln_ai.adapters.prompt_builders import prompt_builder_from_id
    from kiln_ai.tools.retrieval_guard import rag_search_guard

    from app.desktop.desktop_server import make_app

    item = _make_split_item(split_eval, "train_set")
    _make_split_item(split_eval, "eval_set")
    task = split_eval.parent_task()
    config = TaskRunConfig.from_id_and_parent_path("rc_split", task.path)
    config.run_config_properties.tools_config = ToolsRunConfig(
        tools=["kiln_tool::add_numbers"]
    )
    config.save_to_file()

    async def generate(self, eval_job_item, run_config_id):
        assert rag_search_guard.get() is not None
        prompt_builder_from_id("simple_prompt_builder", task, for_subject=True)
        return TaskRun(
            parent=task,
            input=eval_job_item.data.user_message.text
            if isinstance(eval_job_item, EvalInput)
            else eval_job_item.input,
            output=TaskOutput(
                output="42",
                source=DataSource(
                    type=DataSourceType.synthetic,
                    run_config_id=run_config_id,
                    properties={
                        "model_name": "test",
                        "model_provider": "test",
                        "adapter_name": "test",
                    },
                ),
            ),
            trace=[
                {"role": "user", "content": "Add the numbers."},
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "type": "function",
                            "id": "sum",
                            "function": {"name": "add_numbers", "arguments": "{}"},
                        }
                    ],
                },
                {"role": "tool", "tool_call_id": "sum", "content": "42"},
                {"role": "assistant", "content": "42"},
            ],
        )

    from kiln_server.access.drive_attribution import (
        PROBE_SESSION_HEADER,
        probe_session_fingerprint,
    )

    session_token = "f" * 32
    headers = {"X-Kiln-Role": "tuner_build", PROBE_SESSION_HEADER: session_token}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=make_app()), base_url="http://test"
    ) as api:
        with patch.object(TaskRunGenerator, "run_task", new=generate):
            started = await api.post(
                _EVAL_RUN_PATH,
                json=_eval_params(split="train", judge=False, item_ids=[item.id]),
                headers=headers,
            )
            assert started.status_code == 201, started.text
            job_id = started.json()["job_id"]
            waited = await api.post(
                "/api/jobs/wait", json={"ids": [job_id], "timeout": 10}, headers=headers
            )
        assert waited.status_code == 200, waited.text
        [job] = waited.json()
        assert job["status"] == "succeeded", job
        run_id = job["result"]["driven_runs"][0]["task_run_id"]
        base = f"/api/projects/p_split/tasks/t_split/runs/{run_id}"
        own_trace = (await api.get(base)).json()["eval_source"]
        assert own_trace["drive_job_id"] == job_id
        assert own_trace["probe_session"] == probe_session_fingerprint(session_token)
        for role, suffix in (("tuner_build", ""), ("tuner_review", "/trace_text")):
            read = await api.get(base + suffix, headers={"X-Kiln-Role": role})
            assert read.status_code == 200 and "42" in read.text, read.text
        from kiln_server.access import ROLES

        recorded = TaskRun.from_id_and_parent_path(run_id, task.path)
        assert recorded and recorded.eval_source
        for missing_job in (None, "unknown"):
            recorded.eval_source.drive_job_id = missing_job
            assert not registry.verified_eval_drive(
                task, recorded, ROLES["tuner_build"]
            )
        from kiln_ai.adapters.eval.v2_eval_code_eval import add_code_trust
        from kiln_ai.datamodel.eval import CodeEvalProperties, EvalConfigType

        add_code_trust(str(task.parent_project().path))
        scorer = EvalConfig(
            parent=split_eval,
            name="Saved Python scorer",
            config_type=EvalConfigType.v2,
            properties=CodeEvalProperties(
                code="def score(output=None, trace=None, reference_data=None, task_input=None):\n    return {'accuracy': 1.0 if output == '42' else 0.0}"
            ),
        )
        scorer.save_to_file()
        scored = await api.post(
            _EVAL_RUN_PATH,
            json=_eval_params(
                split="train", judge=True, item_ids=[item.id], eval_config_id=scorer.id
            ),
            headers=headers,
        )
        assert scored.status_code == 201, scored.text
        finished = await api.post(
            "/api/jobs/wait",
            json={"ids": [scored.json()["job_id"]], "timeout": 30},
            headers=headers,
        )
        assert (
            finished.status_code == 200 and finished.json()[0]["result"]["success"] == 1
        ), finished.text
        results_path = f"/api/projects/p_split/tasks/t_split/evals/e_split/eval_config/{scorer.id}/run_config/rc_split/results"
        visible = await api.get(
            results_path,
            params={"split": "train"},
            headers={"X-Kiln-Role": "tuner_plan"},
        )
        assert (
            visible.status_code == 200
            and visible.json()["results"][0]["output"] == "42"
        ), visible.text
        await registry.delete(job_id)
        assert (await api.get(base + "/trace_text", headers=headers)).status_code == 403

        partial = await api.get(
            results_path,
            params={"split": "train"},
            headers={"X-Kiln-Role": "tuner_plan"},
        )
        assert partial.status_code == 200, partial.text
        [row] = partial.json()["results"]
        assert row["eval_run"]["scores"] == {"accuracy": 1}
        assert (
            row["input"] == item.input
            and row["output"] is None
            and row["task_run_trace"] is None
        )
        assert (
            row["eval_run"]["output"] is None
            and row["eval_run"]["task_run_trace"] is None
        )

        # The deterministic probe uses this same guarded job and trace path.
        split_eval.splits = {
            "train": EvalInputSplit(filter_id="tag::probe_train"),
            "test": EvalInputSplit(filter_id="tag::probe_test"),
        }
        split_eval.current_config_id = scorer.id
        split_eval.save_to_file()
        probe_input = EvalInput(
            parent=task,
            tags=["probe_train"],
            data=SingleTurnEvalInputData(
                user_message=UserMessage(text="Add the numbers.")
            ),
        )
        probe_input.save_to_file()
        from types import SimpleNamespace

        from kiln_harness_tuner.analysis import Analyzer
        from kiln_harness_tuner.job_drives import probe_driver
        from kiln_harness_tuner.kiln import KilnClient
        from kiln_harness_tuner.probes import TrainInput, drive_set

        kiln = KilnClient("http://test", client=api)
        ctx = SimpleNamespace(
            kiln=kiln,
            analyzer=Analyzer(kiln, project_id="p_split", task_id="t_split"),
            target=SimpleNamespace(project_id="p_split", task_id="t_split"),
        )
        selected = TrainInput(
            id=probe_input.id,
            structured=None,
            plaintext=None,
            size=0,
            eval_id=split_eval.id,
        )
        with patch.object(TaskRunGenerator, "run_task", new=generate):
            counted = await drive_set(
                ctx, probe_driver(ctx), config.id, [selected], "tool_calls"
            )
        assert counted.errors == [] and counted.values == [1.0]


# -- eval batches --------------------------------------------------------------


def _batch_params(*eval_ids: str, **overrides) -> dict:
    return {
        "project_id": "p_split",
        "task_id": "t_split",
        "run_config_id": "rc_split",
        "eval_ids": list(eval_ids),
        "split": "test",
        **overrides,
    }


@pytest.fixture
def add_eval(split_eval):
    """Add an eval to split_eval's task, with one judge and one test item."""

    def add(eval_id: str, n_items: int = 1, **fields) -> Eval:
        eval = Eval(
            id=eval_id,
            eval_set_filter_id=f"tag::{eval_id}",
            output_scores=split_eval.output_scores,
            parent=split_eval.parent_task(),
            **{"name": eval_id, **fields},
        )
        eval.save_to_file()
        _add_judge(eval, f"{eval_id}_judge")
        for _ in range(n_items):
            _make_split_item(eval, eval_id)
        return eval

    return add


def _add_judge(eval: Eval, judge_id: str) -> EvalConfig:
    judge = EvalConfig(
        id=judge_id,
        name="Judge",
        model_name="gpt-4",
        model_provider="openai",
        properties={"eval_steps": ["step1"]},
        parent=eval,
    )
    judge.save_to_file()
    return judge


def _save_run(judge: EvalConfig, item: TaskRun, **fields) -> None:
    EvalRun(
        **{
            "parent": judge,
            "dataset_id": item.id,
            "task_run_config_id": "rc_split",
            "input": "test",
            "output": "test",
            "scores": {"accuracy": 1.0},
            **fields,
        }
    ).save_to_file()


@pytest.fixture
def held_eval_worker(stub_eval_worker, monkeypatch):
    """Every eval job runs until the test ends."""
    release = asyncio.Event()

    async def held_run(self, params, ctx):
        await release.wait()
        return EvalJobResult(total=0, success=0, error=0)

    monkeypatch.setattr(EvalJobWorker, "run", held_run)
    yield
    release.set()


async def test_run_eval_batch_starts_a_job_for_each_eval_in_name_order(
    client, registry, stub_eval_worker, add_eval
):
    add_eval("e1", name="beta")
    add_eval("e2", name="Gamma")
    add_eval("e3", name="Alpha")

    resp = await client.post(
        _EVAL_BATCH_PATH, json=_batch_params("e1", "e2", "e3", "e1", concurrency=3)
    )

    assert resp.status_code == 201, resp.text
    assert resp.json().keys() == {"items"}
    items = resp.json()["items"]
    assert [(item["eval_id"], item["eval_name"]) for item in items] == [
        ("e3", "Alpha"),
        ("e1", "beta"),
        ("e2", "Gamma"),
    ]
    assert len(registry._jobs) == 3
    for item in items:
        job = registry._jobs[item["job_id"]]
        assert item == {
            "eval_id": item["eval_id"],
            "eval_name": item["eval_name"],
            "job_id": job.id,
            "job_status": item["job_status"],
            "not_started": None,
            "detail": None,
        }
        assert item["job_status"] in ("pending", "running")
        assert (job.type, job.project_id) == ("eval", "p_split")
        assert job.params == _eval_params(
            eval_id=item["eval_id"],
            eval_config_id=f"{item['eval_id']}_judge",
            concurrency=3,
        )


@pytest.mark.parametrize(
    "overrides",
    [
        {"eval_ids": []},
        {"split": None},
        {"split": "holdout"},
        {"concurrency": 0},
        {"concurrency": JOB_MAX_CONCURRENCY + 1},
    ],
)
async def test_run_eval_batch_with_invalid_params_422(
    client, registry, stub_eval_worker, add_eval, overrides
):
    add_eval("e1")

    resp = await client.post(_EVAL_BATCH_PATH, json=_batch_params("e1", **overrides))

    assert resp.status_code == 422, resp.text
    assert next(iter(overrides)) in resp.text
    assert registry._jobs == {}


async def test_run_eval_batch_requires_a_split(client, registry, add_eval):
    add_eval("e1")
    params = _batch_params("e1")
    del params["split"]

    resp = await client.post(_EVAL_BATCH_PATH, json=params)

    assert resp.status_code == 422, resp.text
    assert registry._jobs == {}


@pytest.mark.parametrize(
    ("eval_ids", "overrides", "detail"),
    [
        (
            ("e1", "gone_b", "gone_a", "gone_b"),
            {},
            "Eval not found. ID: gone_b, gone_a.",
        ),
        (("e1",), {"run_config_id": "gone"}, "Task run config not found. ID: gone."),
    ],
)
async def test_run_eval_batch_with_a_missing_record_starts_nothing(
    client, registry, stub_eval_worker, add_eval, eval_ids, overrides, detail
):
    add_eval("e1")

    resp = await client.post(
        _EVAL_BATCH_PATH, json=_batch_params(*eval_ids, **overrides)
    )

    assert resp.status_code == 404, resp.text
    assert resp.json()["detail"].startswith(detail)
    assert registry._jobs == {}


async def test_run_eval_batch_gives_the_first_reason_an_eval_has_no_job(
    client, registry, stub_eval_worker, split_eval
):
    # The eval starts with several problems. Fixing the reported one shows the next, so
    # each step also checks that a reason comes before the later ones.
    eval = Eval(
        id="e1",
        name="Refunds",
        eval_set_filter_id="tag::other",
        output_scores=split_eval.output_scores,
        status=EvalStatus.deprecated,
        parent=split_eval.parent_task(),
    )
    eval.save_to_file()

    async def run() -> dict:
        resp = await client.post(
            _EVAL_BATCH_PATH, json=_batch_params("e1", split="val")
        )
        (item,) = resp.json()["items"]
        assert resp.status_code == (201 if item["job_id"] else 200), resp.text
        assert (item["job_id"] is None) == (item["job_status"] is None)
        return item

    async def reason() -> tuple[str, str | None]:
        item = await run()
        assert item["job_id"] is None
        return item["not_started"], item["detail"]

    with patch.object(
        EvalRunner,
        "validate_multi_turn_drive_readiness",
        side_effect=ValueError("not a Kiln agent config"),
    ):
        assert await reason() == ("not_active", "deprecated")

        eval.status = EvalStatus.active
        eval.save_to_file()
        assert await reason() == ("no_default_judge", None)

        _add_judge(eval, "other_judge")
        judge = _add_judge(eval, "default_judge")
        assert await reason() == ("no_default_judge", None)

        eval.current_config_id = judge.id
        eval.save_to_file()
        assert await reason() == ("no_split", None)

        eval.set_split("val", TaskRunSplit(filter_id="tag::val"))
        eval.save_to_file()
        assert await reason() == ("empty_split", None)

        _save_run(judge, _make_split_item(eval, "val"))
        assert await reason() == ("cannot_run", "not a Kiln agent config")

    assert await reason() == ("nothing_to_run", None)
    assert registry._jobs == {}

    _make_split_item(eval, "val")
    item = await run()
    assert (item["not_started"], item["detail"]) == (None, None)
    assert registry._jobs[item["job_id"]].params == _eval_params(
        eval_id="e1", eval_config_id="default_judge", split="val"
    )


@pytest.mark.parametrize(
    ("judge_id", "run_fields", "not_started"),
    [
        ("e1_judge", {}, "nothing_to_run"),
        (
            "e1_judge",
            {"scores": {}, "skipped_reason": SkippedReason.missing_trace},
            "nothing_to_run",
        ),
        ("e1_judge", {"task_run_config_id": "rc_other"}, None),
        ("e1_other_judge", {}, None),
    ],
)
async def test_run_eval_batch_runs_an_eval_only_if_an_item_has_no_stored_run(
    client, stub_eval_worker, add_eval, judge_id, run_fields, not_started
):
    eval = add_eval("e1", n_items=0)
    eval.current_config_id = "e1_judge"
    eval.save_to_file()
    _add_judge(eval, "e1_other_judge")
    judges = {judge.id: judge for judge in eval.configs()}
    _save_run(judges["e1_judge"], _make_split_item(eval, "e1"))
    _save_run(judges[judge_id], _make_split_item(eval, "e1"), **run_fields)

    resp = await client.post(_EVAL_BATCH_PATH, json=_batch_params("e1"))

    (item,) = resp.json()["items"]
    assert item["not_started"] == not_started


async def test_run_eval_batch_agrees_with_the_runner_on_what_is_left_to_run(
    client, add_eval, scripted_run_job
):
    eval = add_eval("e1", n_items=0)
    items = [str(_make_split_item(eval, "e1").id) for _ in range(2)]

    async def run_to_the_end() -> dict:
        resp = await client.post(_EVAL_BATCH_PATH, json=_batch_params("e1"))
        (item,) = resp.json()["items"]
        if item["job_id"]:
            await client.post(
                "/api/jobs/wait", json={"ids": [item["job_id"]], "timeout": 10.0}
            )
        return item

    scripted_run_job.failing = {items[1]}
    await run_to_the_end()
    assert sorted(scripted_run_job.seen) == sorted(items)

    scripted_run_job.failing = set()
    scripted_run_job.seen.clear()
    await run_to_the_end()
    assert scripted_run_job.seen == [items[1]]

    assert (await run_to_the_end())["not_started"] == "nothing_to_run"


async def test_run_eval_batch_returns_unfinished_identical_jobs(
    client, registry, held_eval_worker, add_eval
):
    for eval_id in ("e1", "e2", "e3"):
        add_eval(eval_id)

    async def run(*eval_ids: str) -> tuple[int, dict[str, tuple[str, str]]]:
        resp = await client.post(_EVAL_BATCH_PATH, json=_batch_params(*eval_ids))
        return resp.status_code, {
            item["eval_id"]: (item["job_id"], item["job_status"])
            for item in resp.json()["items"]
        }

    status, first = await run("e1", "e2")
    assert status == 201
    for job_id, _ in first.values():
        await _wait_for_status(registry, job_id, BackgroundJobStatus.RUNNING)
    await registry.pause(first["e1"][0])

    status, again = await run("e1", "e2")
    assert status == 200
    assert again == {
        "e1": (first["e1"][0], "paused"),
        "e2": (first["e2"][0], "running"),
    }

    status, more = await run("e1", "e2", "e3")
    assert status == 201
    assert more.items() >= again.items()
    assert len(registry._jobs) == 3


async def test_run_eval_batch_goes_on_when_a_job_cannot_be_created(
    client, registry, stub_eval_worker, add_eval, monkeypatch
):
    for eval_id in ("e1", "e2", "e3"):
        add_eval(eval_id)
    create = registry.create

    async def create_unless_e2(type_name, params, **kwargs):
        if params.eval_id == "e2":
            raise RuntimeError("no more jobs")
        return await create(type_name, params, **kwargs)

    monkeypatch.setattr(registry, "create", create_unless_e2)

    resp = await client.post(_EVAL_BATCH_PATH, json=_batch_params("e1", "e2", "e3"))

    assert resp.status_code == 201, resp.text
    items = resp.json()["items"]
    assert [(item["not_started"], item["detail"]) for item in items] == [
        (None, None),
        ("cannot_run", "no more jobs"),
        (None, None),
    ]
    assert {item["job_id"] for item in items} == {None, *registry._jobs}


@pytest.mark.parametrize(
    ("file", "changes", "detail"),
    [
        ("judge", {"v": 999}, "Cannot load from file because the schema version is"),
        (
            "judge",
            {"config_type": "newer_type"},
            "A saved file could not be read. You may need to update Kiln. "
            "Config_type: Input should be 'g_eval', ",
        ),
        (
            "judge",
            {"config_type": "v2", "properties": {"type": "newer_type"}},
            "A saved file could not be read. You may need to update Kiln. "
            "EvalConfig: Input tag 'newer_type' found ",
        ),
        ("run", {"v": 999}, "Cannot load from file because the schema version is"),
    ],
)
async def test_run_eval_batch_goes_on_when_an_evals_file_cannot_be_read(
    client, registry, stub_eval_worker, add_eval, file, changes, detail
):
    for eval_id in ("e1", "e3"):
        add_eval(eval_id)
    unreadable = add_eval("e2", n_items=0)
    (judge,) = unreadable.configs()
    _save_run(judge, _make_split_item(unreadable, "e2"))
    path = judge.path if file == "judge" else judge.runs()[0].path
    data = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(
        json.dumps({**data, **changes}, ensure_ascii=False), encoding="utf-8"
    )

    resp = await client.post(_EVAL_BATCH_PATH, json=_batch_params("e1", "e2", "e3"))

    assert resp.status_code == 201, resp.text
    items = resp.json()["items"]
    assert [item["not_started"] for item in items] == [None, "cannot_run", None]
    assert items[1]["detail"].startswith(detail)
    assert "\n" not in items[1]["detail"]
    assert "pydantic" not in items[1]["detail"]
    assert {item["job_id"] for item in items} == {None, *registry._jobs}


@pytest.mark.parametrize("role", ["chat", "tuner_build", "open"])
async def test_run_eval_batch_hides_check_messages_from_roles_without_item_data(
    registry, openenv_eval, role
):
    from app.desktop.desktop_server import make_app

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=make_app()), base_url="http://test"
    ) as api:
        resp = await api.post(
            _EVAL_BATCH_PATH,
            json=_batch_params("e_openenv", run_config_id="rc_openenv"),
            headers={"X-Kiln-Role": role},
        )

    assert resp.status_code == 200, resp.text
    (item,) = resp.json()["items"]
    assert item["not_started"] == "cannot_run"
    if role == "open":
        assert "have no openenv_reset: ei_no_openenv_server" in item["detail"]
    else:
        assert item["detail"] == (
            "Kiln could not start this eval with the supplied configuration and item IDs."
        )


@pytest.mark.parametrize("n_torn_reads, status_code", [(1, 201), (2, 503)])
async def test_run_eval_batch_reads_again_once_after_a_torn_read(
    client,
    registry,
    stub_eval_worker,
    add_eval,
    monkeypatch,
    n_torn_reads,
    status_code,
):
    monkeypatch.setattr("kiln_ai.utils.torn_read.TORN_READ_RETRY_DELAY_SECONDS", 0)
    add_eval("e1")
    add_eval("e2")
    reads = [_torn_read()] * n_torn_reads + [None] * 2
    with patch.object(
        EvalRunner, "validate_multi_turn_drive_readiness", side_effect=reads
    ):
        resp = await client.post(_EVAL_BATCH_PATH, json=_batch_params("e1", "e2"))

    assert resp.status_code == status_code, resp.text
    assert len(registry._jobs) == (2 if status_code == 201 else 0)
    if status_code == 503:
        assert "try again" in resp.json()["detail"]
        assert resp.headers["retry-after"] == "1"


async def test_run_eval_batch_of_a_tag_with_older_eval_files(
    app, client, registry, stub_eval_worker, add_eval
):
    # Older eval files have no tags, status or priority. Those are on the spec.
    connect_evals_api(app, app_origin="http://test")
    for eval_id, tags, status in [
        ("e_active", ["core"], EvalStatus.active),
        ("e_deprecated", ["core", "daily"], EvalStatus.deprecated),
        ("e_other_tag", ["daily"], EvalStatus.active),
    ]:
        eval = add_eval(eval_id)
        Spec(
            name=eval_id,
            definition="definition",
            properties=DesiredBehaviourProperties(
                spec_type=SpecType.desired_behaviour,
                core_requirement="requirement",
                desired_behaviour_description="behaviour",
            ),
            tags=tags,
            status=status,
            eval_id=eval_id,
            parent=eval.parent_task(),
        ).save_to_file()
        data = json.loads(eval.path.read_text(encoding="utf-8"))
        for key in ("tags", "status", "priority"):
            del data[key]
        eval.path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    listed = await client.get("/api/projects/p_split/tasks/t_split/evals")
    core_ids = [eval["id"] for eval in listed.json()["evals"] if "core" in eval["tags"]]
    resp = await client.post(_EVAL_BATCH_PATH, json=_batch_params(*core_ids))

    assert resp.status_code == 201, resp.text
    active, deprecated = resp.json()["items"]
    assert (active["eval_id"], active["not_started"]) == ("e_active", None)
    assert deprecated["eval_id"] == "e_deprecated"
    assert (deprecated["not_started"], deprecated["detail"]) == (
        "not_active",
        "deprecated",
    )
    assert list(registry._jobs) == [active["job_id"]]
