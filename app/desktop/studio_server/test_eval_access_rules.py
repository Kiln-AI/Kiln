import json
import re
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient
from kiln_ai.datamodel import Project, Task, TaskOutput, TaskRun
from kiln_ai.datamodel.eval import (
    Eval,
    EvalConfig,
    EvalConfigType,
    EvalDataType,
    EvalInput,
    EvalInputSplit,
    EvalOutputScore,
    EvalRun,
    ExactMatchProperties,
    SingleTurnEvalInputData,
    TaskRunSplit,
    UserMessage,
)
from kiln_ai.datamodel.task_output import DataSource, DataSourceType
from kiln_ai.datamodel.task_run import EvalItemSource
from kiln_ai.datamodel.usage import MessageUsage
from kiln_server.access.roles import NO_ROLE, ROLES

from app.desktop.desktop_server import make_app


@pytest.fixture
def corpus(tmp_path, monkeypatch, set_default_run_config, agent_run_config_properties):
    project = Project(name="Project", path=tmp_path / "project.kiln")
    project.save_to_file()
    task = Task(
        name="Task", instruction="Respond", parent=project, turn_mode="multiturn"
    )
    task.save_to_file()
    monkeypatch.setattr(
        "kiln_server.project_api.project_from_id_core", lambda _: project
    )
    config = set_default_run_config(task, agent_run_config_properties())
    evaluation = Eval(
        name="Eval",
        parent=task,
        output_scores=[EvalOutputScore(name="Accuracy", type="pass_fail")],
        splits={
            split: EvalInputSplit(filter_id=f"tag::{split}_items")
            for split in ("train", "val", "test")
        },
    )
    evaluation.save_to_file()
    judge = EvalConfig(
        name="Judge",
        config_type=EvalConfigType.v2,
        properties=ExactMatchProperties(expected_value="correct"),
        parent=evaluation,
    )
    judge.save_to_file()
    evaluation.current_config_id = judge.id
    evaluation.save_to_file()
    run_eval = Eval(
        name="Legacy eval",
        parent=task,
        output_scores=evaluation.output_scores,
        splits={
            "val": TaskRunSplit(filter_id="tag::legacy"),
            "test": TaskRunSplit(filter_id="tag::unused"),
        },
    )
    run_eval.save_to_file()
    legacy_run = TaskRun(
        input="held-out input",
        output=TaskOutput(output="held-out answer"),
        tags=["legacy"],
        parent=task,
    )
    legacy_run.save_to_file()
    legacy_score = EvalRun(
        dataset_id=legacy_run.id,
        task_run_config_id=config.id,
        input=legacy_run.input,
        output="held-out answer",
        scores={"accuracy": 1},
        judge_trace=[{"role": "user", "content": "held-out judge trace"}],
        parent=judge,
    )
    legacy_score.save_to_file()
    keys = {}
    for split in ("train", "val", "test"):
        text = "public" if split == "train" else "held-out " + split
        item = EvalInput(
            data=SingleTurnEvalInputData(user_message=UserMessage(text=text)),
            tags=[f"{split}_items"],
            reference={"answer": text},
            parent=task,
        )
        item.save_to_file()
        trace = TaskRun(
            input=text,
            output=TaskOutput(
                output=text,
                source=DataSource(
                    type=DataSourceType.synthetic,
                    run_config_id=config.id,
                    properties={
                        "model_name": "test",
                        "model_provider": "test",
                        "adapter_name": "test",
                    },
                ),
            ),
            trace=[
                {"role": "user", "content": text},
                {
                    "role": "assistant",
                    "content": text,
                    "usage": MessageUsage(input_tokens=4, output_tokens=1),
                },
            ],
            parent=task,
            eval_source=EvalItemSource(source_type="eval_input", source_id=item.id),
        )
        trace.save_to_file()
        score = EvalRun(
            eval_input_id=item.id,
            scored_run_id=trace.id,
            task_run_config_id=config.id,
            scores={"accuracy": 1},
            judge_trace=[{"role": "user", "content": text}],
            parent=judge,
        )
        score.save_to_file()
        keys[split] = (item, trace, score)
    base = f"/api/projects/{project.id}/tasks/{task.id}"
    return (
        TestClient(make_app()),
        base,
        keys,
        f"{base}/evals/{evaluation.id}/eval_config/{judge.id}",
        config,
        legacy_run,
        legacy_score,
    )


@pytest.mark.parametrize(
    "role", [NO_ROLE, *ROLES.values()], ids=lambda role: role.name or "raw"
)
def test_role_reads_match_raw_or_refuse_before_content(corpus, role):
    client, base, keys, judge, config, legacy_run, legacy_score = corpus
    headers = {"X-Kiln-Role": role.name} if role.name else {}
    chat = role.name in ("", "chat", "open")
    train = chat or role.name in ("tuner_build", "tuner_plan", "tuner_review")
    numbers = chat or role.name == "tuner_val"

    def check(path, allowed, denied_by_data, **params):
        response = client.get(path, params=params, headers=headers)
        if allowed and not denied_by_data:
            assert response.status_code == 200, (path, response.text)
            assert response.content == client.get(path, params=params).content, path
        else:
            assert response.status_code == 403, (path, response.text)
            assert (
                "held-out " not in response.text and "judge trace" not in response.text
            )
            if allowed:
                assert "train_val_test.md" in response.text

    for split, (item, trace, score) in keys.items():
        hidden = split in role.withheld_item_splits
        hide_numbers = split in role.withheld_number_splits
        check(f"{base}/eval_inputs/{item.id}", train, hidden)
        check(f"{base}/eval_inputs", train, hidden, filter_id=f"tag::{split}_items")
        check(
            f"{base}/runs/{trace.id}",
            chat or role.name in ("tuner_build", "tuner_plan"),
            hidden,
        )
        check(f"{base}/runs/{trace.id}/trace_text", train, hidden)
        check(f"{base}/runs/{trace.id}/openenv_session", chat, hidden)
        check(f"{judge}/eval_run/{score.id}/judge_trace", chat, hidden)
        check(f"{judge}/run_config/{config.id}/results", train, hidden, split=split)
        check(f"{judge}/score_summary", numbers, hide_numbers, split=split)
        check(f"{base}/eval_results_summary", numbers, hide_numbers, split=split)
        check(
            f"{base}/run_configs/{config.id}/eval_scores",
            numbers,
            hide_numbers,
            split=split,
        )
        check(f"{base}/run_configs/eval_scores", numbers, hide_numbers, split=split)
        check(
            f"{judge}/run_config/{config.id}/paired_comparison",
            numbers,
            hide_numbers,
            split=split,
            baseline_run_config_id=config.id,
        )
    check(f"{judge}/score_summary", numbers, "test" in role.withheld_number_splits)
    check(f"{base}/eval_inputs", train, bool(role.withheld_item_splits))
    check(
        f"{judge}/eval_run/{legacy_score.id}/judge_trace",
        chat,
        "val" in role.withheld_item_splits,
    )
    check(
        f"{base}/runs/{legacy_run.id}/feedback",
        chat,
        "val" in role.withheld_item_splits,
    )
    check(
        f"{base}/runs/{legacy_run.id}/chain", chat, "val" in role.withheld_item_splits
    )
    for suffix in ("runs", "runs_summaries"):
        path = f"{base}/{suffix}"
        for excluded in ([], ["val"], ["val", "test"]):
            params = {"exclude_eval_sets": excluded}
            response = client.get(path, params=params, headers=headers)
            if chat and role.withheld_item_splits.issubset(excluded):
                assert (
                    response.status_code == 200
                    and response.content == client.get(path, params=params).content
                )
                if excluded:
                    assert legacy_run.id not in response.text
            else:
                assert response.status_code == 403
                if chat:
                    assert "exclude_eval_sets=test" in response.text


def test_hidden_writes_and_bulk_streams_refused_before_action(corpus):
    client, base, keys, judge, config, run, _ = corpus
    item, _, _ = keys["val"]
    headers = {"X-Kiln-Role": "chat"}
    calls = [
        ("patch", f"{base}/runs/{run.id}", {"tags": []}),
        ("patch", f"{base}/eval_inputs/{item.id}", {"tags": []}),
        (
            "post",
            f"{base}/runs/{run.id}/feedback",
            {"feedback": "probe", "source": "run-page"},
        ),
        (
            "post",
            f"{base}/runs/{run.id}/generate_repair",
            {"evaluator_feedback": "probe"},
        ),
        (
            "post",
            f"{base}/runs/{run.id}/save_repair",
            {"repair_run": run.model_dump(mode="json"), "evaluator_feedback": "probe"},
        ),
        (
            "post",
            f"{base}/run",
            {
                "run_config_properties": config.run_config_properties.model_dump(
                    mode="json"
                ),
                "plaintext_input": "probe",
                "parent_task_run_id": run.id,
            },
        ),
        (
            "post",
            f"{base}/eval_builder/judge_traces",
            {
                "leaf_run_ids": [run.id],
                "judge": {
                    "prompt": "Judge",
                    "model_name": "sample",
                    "model_provider": "openai",
                },
            },
        ),
    ]
    before = [p.read_bytes() for p in (item.path, run.path)]
    for method, path, body in calls:
        response = client.request(method, path, json=body, headers=headers)
        assert response.status_code == 403, (path, response.text)
        assert "train_val_test.md" in response.text and "held-out " not in response.text
    assert [p.read_bytes() for p in (item.path, run.path)] == before
    assert run.feedback() == []
    response = client.get(f"{judge}/run_comparison", headers=headers)
    assert response.status_code == 403 and "test numbers" in response.text
    response = client.get(
        "/api/download_dataset_jsonl",
        params=dict(
            project_id="p",
            task_id="t",
            dataset_id="d",
            split_name="train",
            format_type="sample",
            data_strategy="sample",
        ),
        headers=headers,
    )
    assert response.status_code == 403 and "dataset download" in response.text


@pytest.fixture
def mcp_call(monkeypatch):
    import json

    import httpx
    from kiln_mcp_server import build_kiln_mcp_server

    from app.desktop.studio_server import kiln_mcp_mount

    def build_in_process(*, api_app, **options):
        return build_kiln_mcp_server(
            api_app=api_app, api_transport=httpx.ASGITransport(app=api_app), **options
        )

    monkeypatch.setattr(kiln_mcp_mount, "build_kiln_mcp_server", build_in_process)
    with TestClient(make_app(), base_url="http://localhost:8757") as client:

        def call(url, method, path, **args):
            response = client.post(
                url,
                headers={"Accept": "application/json, text/event-stream"},
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {
                        "name": "call_kiln_api",
                        "arguments": {"method": method, "url_path": path, **args},
                    },
                },
            )
            assert response.status_code == 200, response.text
            data = next(
                line.removeprefix("data: ")
                for line in response.text.splitlines()
                if line.startswith("data: ")
            )
            result = json.loads(data)["result"]
            assert not result["isError"], result
            return json.loads(result["content"][0]["text"])

        yield call


def test_mcp_default_and_opt_out_read_the_same_project(corpus, mcp_call):
    from kiln_ai.datamodel.dataset_split import AllSplitDefinition, DatasetSplit

    _, base, items, judge, config, legacy_run, _ = corpus
    project = legacy_run.parent_task().parent_project()
    export_task = Task(name="Export Task", instruction="Respond", parent=project)
    export_task.save_to_file()
    source = {"type": "human", "properties": {"created_by": "tester"}}
    sample = TaskRun(
        input="example",
        input_source=source,
        output=TaskOutput(output="reply", source=source),
        parent=export_task,
    )
    sample.save_to_file()
    dataset = DatasetSplit(
        parent=export_task,
        name="Sample",
        splits=AllSplitDefinition,
        split_contents={"all": [sample.id]},
    )
    dataset.save_to_file()
    cases = [
        (f"{judge}/run_config/{config.id}/results", {"split": "val"}),
        (f"{base}/eval_inputs/{items['val'][0].id}", {}),
        (f"{base}/eval_inputs", {}),
        (f"{base}/runs", {}),
        (f"{judge}/score_summary", {}),
        (
            "/api/download_dataset_jsonl",
            {
                "project_id": project.id,
                "task_id": export_task.id,
                "dataset_id": dataset.id,
                "split_name": "all",
                "data_strategy": "final_only",
                "format_type": "openai_chat_jsonl",
                "custom_system_message": "Respond",
            },
        ),
    ]
    for path, params in cases:
        denied = mcp_call("/mcp", "GET", path, query_params=params)
        assert denied["status_code"] == 403, (path, denied)
        assert "held-out " not in denied["body"]["message"]
        assert (
            mcp_call("/mcp/open", "GET", path, query_params=params)["status_code"]
            == 200
        ), path
    visible = mcp_call(
        "/mcp",
        "GET",
        f"{base}/runs",
        query_params={"exclude_eval_sets": ["val", "test"]},
    )
    assert visible["status_code"] == 200
    assert legacy_run.id not in {r["id"] for r in visible["body"]}


def test_mcp_memory_tag_visibility_and_writes(corpus, mcp_call):
    _, base, *_ = corpus
    path = base.split("/tasks/")[0] + "/memories"
    record = {"overview": "Baseline", "scope": "project", "tags": ["baseline"]}
    for url, expected in (("/mcp/tuner_plan", 403), ("/mcp", 200)):
        assert mcp_call(url, "POST", path, body=record)["status_code"] == expected
        assert (
            mcp_call(url, "GET", path, query_params={"tags": ["val"]})["status_code"]
            == expected
        )


@pytest.mark.parametrize("role", [None, "open", "chat", "tuner_build"])
def test_corrupt_stored_record_does_not_disclose_unchecked_fields(corpus, role):
    client, base, _, _, _, held_out_run, _ = corpus
    secret = "private contents of a malformed saved run"
    on_disk = json.loads(held_out_run.path.read_text())
    on_disk["tags"] = {"private": secret}
    held_out_run.path.write_text(json.dumps(on_disk))
    headers = {"X-Kiln-Role": role} if role else {}
    reads = [(f"{base}/runs/{held_out_run.id}", {})]
    if role != "tuner_build":
        reads.extend(
            (f"{base}/{suffix}", {"exclude_eval_sets": ["val", "test"]})
            for suffix in ("runs", "runs_summaries")
        )
    for path, params in reads:
        response = client.get(path, headers=headers, params=params)
        assert response.status_code == 422, (path, response.text)
        if role in ("chat", "tuner_build"):
            assert set(response.json()) == {"message"}
            assert secret not in response.text
        else:
            assert secret in response.text
            assert response.json()["source_errors"]

    if role == "chat":
        invalid = client.get(
            f"{base}/runs", headers=headers, params={"limit": "caller-error"}
        )
        assert invalid.status_code == 422
        (error,) = invalid.json()["source_errors"]
        assert error["input"] == "caller-error"
        assert error["loc"] == ["query", "limit"]


def test_shared_tuner_procedure_examples_call_the_documented_roles(
    corpus, mcp_call, monkeypatch
):
    from kiln_mcp_server.skill_files import get_index, read_file

    from app.desktop.studio_server.jobs.registry import job_registry

    _, base, items, judge, config, *_ = corpus
    ids = {
        "project_example": base.split("/")[3],
        "task_example": base.split("/")[5],
        "eval_example": judge.split("/")[-3],
        "judge_example": judge.split("/")[-1],
        "train_example": items["train"][0].id,
        "sample_example": items["train"][0].id,
        **{
            f"{variant}_example": config.id
            for variant in ("probe", "baseline", "parent", "candidate")
        },
    }
    queued = AsyncMock(return_value=Mock(id="smoke-job", status="pending"))
    monkeypatch.setattr(job_registry, "create", queued)
    expected = {
        "preflight": ("review", "pong"),
        "describe_eval": ("review", "config_type"),
        "baseline_review": ("review", "task_run_trace"),
        "batch_plan": ("plan", "scores"),
        "analyze_experiment_results": ("plan", "scores"),
        "create_experiment_rc": ("build", "run_config_properties"),
        "probe": ("build", "smoke-job"),
        "promote_best": ("val", config.id),
        "report_writer": ("val", "listings"),
    }
    for procedure, (role, marker) in expected.items():
        page = read_file(
            f"references/client_guidance/harness_tuner/{procedure}.md", get_index()
        )
        raw = re.search(r"^```json\n(.*?)^```$", page, re.M | re.S)
        assert raw, procedure
        arguments = raw.group(1)
        for placeholder, value in ids.items():
            arguments = arguments.replace(placeholder, value)
        request = json.loads(arguments)
        response = mcp_call(
            f"/mcp/tuner_{role}",
            request.pop("method"),
            request.pop("url_path"),
            **request,
        )
        assert 200 <= response["status_code"] < 300, (procedure, response)
        assert marker in json.dumps(response["body"]), (procedure, response)
    queued.assert_awaited_once()


def test_shared_role_render_freeze_and_list_prompt_examples(corpus):
    from kiln_ai.datamodel import PromptGenerators
    from kiln_ai.datamodel.prompt import BasePrompt, Prompt
    from kiln_ai.datamodel.task import TaskRunConfig

    client, base, _, _, config, held, _ = corpus
    task = held.parent_task()
    held = held.model_copy(
        update={
            "repair_instructions": "Fix the answer",
            "repaired_output": TaskOutput(output="held-out repaired answer"),
        }
    )
    held.save_to_file()
    TaskRun(
        parent=task,
        input="public example",
        output=TaskOutput(output="guess"),
        repair_instructions="Fix the answer",
        repaired_output=TaskOutput(output="public correction"),
    ).save_to_file()
    generator = PromptGenerators.FEW_SHOT.value
    path = f"{base}/gen_prompt/{generator}"
    original = client.get(path).json()["prompt"]
    assert "held-out repaired answer" in original
    headers = {"X-Kiln-Role": "tuner_build"}
    rendered = client.get(path, headers=headers)
    assert rendered.status_code == 200 and "public correction" in rendered.text
    assert "held-out" not in rendered.text
    legacy = Prompt(
        parent=task, generator_id=generator, name="Old examples", prompt=original
    )
    legacy.save_to_file()
    frozen = TaskRunConfig(
        parent=task,
        name="Old frozen",
        run_config_properties=config.run_config_properties,
        prompt=BasePrompt(name="Old frozen", generator_id=generator, prompt=original),
    )
    frozen.save_to_file()
    sources = [
        {"provenance": {"origin": "human", "derived_from_ids": [legacy.id]}},
        {
            "generator_id": f"task_run_config::{task.parent_project().id}::{task.id}::{frozen.id}"
        },
        {"generator_id": generator},
    ]
    for source in sources:
        clone = client.post(
            f"{base}/prompts",
            json={"name": "Example clone", "prompt": original, **source},
        )
        assert clone.status_code == 200, clone.text
        assert (
            client.get(
                f"{base}/gen_prompt/{clone.json()['id']}", headers=headers
            ).status_code
            == 403
        )
    for suffix in ("prompts", "run_configs"):
        listing = client.get(f"{base}/{suffix}", headers=headers)
        assert (
            listing.status_code == 200
            and "held-out repaired answer" not in listing.text
        )
    assert (
        client.get(f"{base}/gen_prompt/id::{legacy.id}", headers=headers).status_code
        == 403
    )
    request = {
        "name": "Scoped config",
        "run_config_properties": {
            **config.run_config_properties.model_dump(mode="json"),
            "prompt_id": generator,
        },
    }
    created = client.post(f"{base}/run_configs", headers=headers, json=request)
    assert created.status_code == 200, created.text
    assert "public correction" in created.json()["prompt"]["prompt"]
    assert "held-out repaired answer" not in created.text


@pytest.mark.parametrize("cycle", [False, True])
def test_unverifiable_saved_prompt_lineage_is_private(corpus, cycle):
    from kiln_ai.datamodel.prompt import Prompt
    from kiln_ai.datamodel.provenance import KilnArtifactProvenance

    client, base, _, _, _, held, _ = corpus
    prompt = Prompt(
        parent=held.parent_task(),
        name="Source unavailable",
        prompt="synthetic private example",
    )
    assert prompt.id
    prompt.provenance = KilnArtifactProvenance(
        origin="human", derived_from_ids=[prompt.id if cycle else "missing"]
    )
    prompt.save_to_file()
    headers = {"X-Kiln-Role": "tuner_plan"}
    assert prompt.prompt not in client.get(f"{base}/prompts", headers=headers).text
    assert (
        client.get(
            f"{base}/gen_prompt/id::{prompt.id}", headers={"X-Kiln-Role": "tuner_build"}
        ).status_code
        == 403
    )


def test_shared_build_cannot_submit_new_python_on_a_trusted_project(corpus):
    from kiln_ai.adapters.eval.v2_eval_code_eval import add_code_trust

    client, base, _, _, _, held, _ = corpus
    task = held.parent_task()
    project = task.parent_project()
    add_code_trust(str(project.path))
    project_base = base.split("/tasks/")[0]
    headers = {"X-Kiln-Role": "tuner_build"}
    for method, path in (
        ("POST", project_base + "/test_code_tool"),
        ("POST", project_base + "/code_tools"),
        ("POST", project_base + "/add_code_trust"),
        ("POST", base + "/evals/fixture/create_eval_config"),
    ):
        assert client.request(method, path, headers=headers, json={}).status_code == 403
    assert project.code_tools() == []


@pytest.mark.parametrize("cross_eval", [False, True], ids=["same-eval", "other-eval"])
def test_train_result_redaction_preserves_legacy_and_skipped_contract(
    corpus, cross_eval
):
    from kiln_ai.datamodel.run_config import ToolsRunConfig

    from app.desktop.studio_server.eval_api import EvalRunResult

    client, _, keys, judge_url, config, _, _ = corpus
    train, _, pointer = keys["train"]
    config.run_config_properties.tools_config = ToolsRunConfig(
        tools=["kiln_tool::add_numbers"]
    )
    config.save_to_file()
    judge = pointer.parent_eval_config()
    evaluation = judge.parent_eval()
    evaluation.evaluation_data_type = EvalDataType.full_trace
    evaluation.save_to_file()
    inline = EvalRun(
        eval_input_id=train.id,
        task_run_config_id=config.id,
        parent=judge,
        input="unknown subject input",
        task_run_trace='[{"role":"tool","content":"unknown subject tool"}]',
        output="unknown subject output",
        scores={"accuracy": 1},
    )
    inline.save_to_file()
    skipped = EvalRun(
        eval_input_id=train.id,
        task_run_config_id=config.id,
        parent=judge,
        skipped_reason="unknown subject error",
        skipped_detail="unknown subject detail",
    )
    skipped.save_to_file()
    # A second item is eligible for this train filter and also held out.
    overlap, _, _ = keys["val"]
    if cross_eval:
        Eval(
            name="Other eval",
            parent=evaluation.parent_task(),
            output_scores=evaluation.output_scores,
            splits={"test": EvalInputSplit(filter_id="tag::other_test")},
        ).save_to_file()
        overlap.tags = ["other_test"]
    overlap.tags.append("train_items")
    overlap.save_to_file()
    response = client.get(
        f"{judge_url}/run_config/{config.id}/results",
        params={"split": "train"},
        headers={"X-Kiln-Role": "tuner_review"},
    )
    assert response.status_code == 200, response.text
    assert "unknown subject" not in response.text and overlap.id not in response.text
    rows = {
        row.eval_run.id: row
        for row in EvalRunResult.model_validate_json(response.content).results
    }
    assert rows[inline.id].eval_run.scores == {"accuracy": 1}
    assert rows[inline.id].eval_run.skipped_reason is None
    assert rows[inline.id].subject_evidence_withheld
    assert rows[inline.id].input == "public" and rows[inline.id].output is None
    assert (
        rows[skipped.id].eval_run.skipped_reason == "skipped"
        and rows[skipped.id].input == "public"
    )


def test_restricted_run_and_eval_input_reads_check_membership_in_worker(
    corpus, monkeypatch
):
    import asyncio

    from kiln_server.access.withheld import WithheldItems

    client, base, keys, _, _, _, _ = corpus
    item, trace, _ = keys["train"]
    original = WithheldItems.contains
    checks = []

    def contains(self, *args):
        with pytest.raises(RuntimeError, match="no running event loop"):
            asyncio.get_running_loop()
        checks.append(1)
        return original(self, *args)

    monkeypatch.setattr(WithheldItems, "contains", contains)
    for path in (
        f"/runs/{trace.id}",
        f"/eval_inputs/{item.id}",
        "/eval_inputs?filter_id=tag::train_items",
    ):
        checks.clear()
        response = client.get(base + path, headers={"X-Kiln-Role": "tuner_build"})
        assert response.status_code == 200, response.text
        assert checks


def test_train_trace_bulk_visibility_uses_actual_source_key(corpus):
    from unittest.mock import patch

    from kiln_server.access.eval_access import EvalAccess

    from app.desktop.studio_server.eval_api import resolve_eval_run_traces

    _, _, keys, _, config, held_run, _ = corpus
    item, good_trace, score = keys["train"]
    task = config.parent_task()
    bad_trace = keys["test"][1]
    bad_trace.eval_source = EvalItemSource(
        source_type="task_run", source_id=held_run.id
    )
    bad_trace.save_to_file()
    wrong = score.model_copy(update={"scored_run_id": bad_trace.id})
    with (
        patch.object(
            TaskRun, "from_ids_and_parent_path", wraps=TaskRun.from_ids_and_parent_path
        ) as bulk_runs,
        patch.object(
            EvalInput,
            "from_ids_and_parent_path",
            wraps=EvalInput.from_ids_and_parent_path,
        ) as bulk_inputs,
        patch.object(EvalInput, "from_id_and_parent_path", side_effect=AssertionError),
        patch.object(TaskRun, "from_id_and_parent_path", side_effect=AssertionError),
    ):
        rows = resolve_eval_run_traces(
            task,
            [score, wrong] * 4,
            access=EvalAccess(ROLES["tuner_review"]),
            config=config,
        )
    assert [call.args[0] for call in bulk_runs.call_args_list] == [
        {good_trace.id, bad_trace.id},
        {held_run.id},
    ]
    assert [call.args[0] for call in bulk_inputs.call_args_list] == [{item.id}]
    assert [row.subject_evidence_withheld for row in rows] == [False, True] * 4
    assert all(row.eval_run.skipped_reason is None for row in rows)
    assert all(
        row.output is None and row.input == item.data.user_message.text
        for row in rows[1::2]
    )


@pytest.mark.parametrize(
    "pointer", ["verified", "wrong_item", "unbound", "wrong_config", "missing"]
)
async def test_stored_code_probe_counts_only_verified_train_grades(
    corpus, monkeypatch, pointer
):
    from types import SimpleNamespace

    import httpx

    from kiln_harness_tuner.analysis import Analyzer
    from kiln_harness_tuner.kiln import KilnClient
    from kiln_harness_tuner.probes import run_code_probe
    from kiln_harness_tuner.schemas import BaselineRef, ProbeCheck, ProbeItem

    client, _, keys, _, config, _, _ = corpus
    _, train_trace, grade = keys["train"]
    if pointer == "wrong_item":
        grade.scored_run_id = keys["test"][1].id
    elif pointer == "unbound":
        train_trace.eval_source = None
        train_trace.save_to_file()
    elif pointer == "wrong_config":
        train_trace.output.source.run_config_id = "other"
        train_trace.save_to_file()
    elif pointer == "missing":
        grade.scored_run_id = "missing"
    grade.save_to_file()
    judge = grade.parent_eval_config()
    task = config.parent_task()
    monkeypatch.setattr(
        "kiln_harness_tuner.orchestrator._active_evals",
        AsyncMock(return_value=[({"id": judge.parent_eval().id}, judge.id)]),
    )
    probe = ProbeItem(
        id="w1-1",
        type="probe",
        question="Was a response generated?",
        method="code",
        reason="measure generation",
        for_idea="response",
        check=ProbeCheck(count="output_chars", source="stored"),
    )
    requests = []

    async def record(request):
        requests.append((request.url.path, request.headers.get("X-Kiln-Role")))

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=client.app),
        base_url="http://test",
        event_hooks={"request": [record]},
    ) as api:
        kiln = KilnClient("http://test", client=api)
        analyzer = Analyzer(kiln, project_id=task.parent_project().id, task_id=task.id)
        result, cost = await run_code_probe(
            SimpleNamespace(analyzer=analyzer), probe, BaselineRef(rc_id=config.id)
        )
    assert len(requests) == 1 and requests[0][0].endswith("/results")
    assert requests[0][1] == "tuner_build"
    assert result.answer == ("yes" if pointer == "verified" else "unclear")
    assert cost == 0.0


async def test_concurrent_eval_jobs_prepare_few_shot_once_off_loop(corpus, monkeypatch):
    import asyncio
    import threading

    from kiln_ai.adapters.eval.eval_runner import EvalRunner
    from kiln_ai.adapters.prompt_builders import prompt_builder_from_id
    from kiln_ai.datamodel import PromptGenerators
    from kiln_ai.datamodel.eval_splits import resolve_split
    from kiln_ai.tools.retrieval_guard import rag_search_guard
    from kiln_server.access.eval_access import SubjectAccessFactory

    _, _, keys, _, config, _, _ = corpus
    task = config.parent_task()
    evaluation = keys["train"][2].parent_eval_config().parent_eval()
    judge = keys["train"][2].parent_eval_config()
    prompt_id = PromptGenerators.FEW_SHOT
    config.run_config_properties.prompt_id = prompt_id
    evaluation.splits["train"] = EvalInputSplit(filter_id="all")
    split = resolve_split(task, evaluation, "train")
    sample = TaskRun(
        input="visible example",
        output=TaskOutput(output="draft"),
        repair_instructions="clarify",
        repaired_output=TaskOutput(output="repair"),
        parent=task,
    )
    sample.save_to_file()
    reads = []
    release = threading.Event()
    original = Task.runs

    def blocking_runs(task, *args, **kwargs):
        reads.append(threading.get_ident())
        assert release.wait(timeout=3)
        return original(task, *args, **kwargs)

    monkeypatch.setattr(Task, "runs", blocking_runs)
    texts = []

    async def run():
        runner = EvalRunner(
            eval_configs=[judge],
            run_configs=[config],
            split=split,
            eval_run_type="task_run_eval",
            judge=False,
        )

        async def read_subject(job):
            builder = prompt_builder_from_id(prompt_id, runner.task, for_subject=True)
            texts.append(builder.build_base_prompt())
            return True

        monkeypatch.setattr(runner, "run_job", read_subject)
        factory = SubjectAccessFactory(ROLES["tuner_build"])
        token = rag_search_guard.set(factory)
        try:
            async for _ in runner.run():
                pass
        finally:
            rag_search_guard.reset(token)
        return factory

    async def heartbeat():
        async with asyncio.timeout(3):
            while len(reads) < 2:
                await asyncio.sleep(0.005)
        release.set()

    a, b, _ = await asyncio.gather(run(), run(), heartbeat())
    assert len(texts) == 6 and all("visible example" in text for text in texts)
    assert len(reads) == 2 and threading.get_ident() not in reads
    sample.tags = ["legacy"]
    sample.save_to_file()
    assert not a.sources_still_visible() and not b.sources_still_visible()


STATE_TOOLS = ["kiln_tool::call_kiln_api", "kiln_tool::memory::save"]


@pytest.mark.parametrize("role", [None, "chat", "open", "tuner_build"])
@pytest.mark.parametrize("tool", STATE_TOOLS)
def test_tuner_cannot_give_a_subject_kiln_state_tools(
    corpus, monkeypatch, role, tool, agent_run_config_properties
):
    from kiln_ai.datamodel.run_config import ToolsRunConfig
    from kiln_ai.datamodel.task import TaskRunConfig

    from app.desktop.studio_server.jobs.registry import job_registry

    client, base, _, judge, config, *_ = corpus
    headers = {"X-Kiln-Role": role} if role else {}
    properties = agent_run_config_properties(ToolsRunConfig(tools=[tool]))
    created = client.post(
        f"{base}/run_configs",
        headers=headers,
        json={"run_config_properties": properties.model_dump(mode="json")},
    )
    owner_config = TaskRunConfig(
        name="owner", run_config_properties=properties, parent=config.parent
    )
    owner_config.save_to_file()
    monkeypatch.setattr(
        job_registry, "create", AsyncMock(return_value=Mock(id="j", status="pending"))
    )
    started = [
        client.post(
            "/api/jobs/evals/run",
            headers=headers,
            json={
                "project_id": base.split("/")[3],
                "task_id": base.split("/")[5],
                "eval_id": judge.split("/")[-3],
                "eval_config_id": judge.split("/")[-1],
                "run_config_id": owner_config.id,
                "split": split,
                "judge": False,
            },
        )
        for split in ("train", "test")
    ]
    if role == "tuner_build":
        for response in [created, *started]:
            assert response.status_code == 403, response.text
            assert "Kiln state tools" in response.text and tool in response.text
        job_registry.create.assert_not_called()
    else:
        assert created.status_code == 200, created.text
        assert [response.status_code for response in started] == [201, 201]


@pytest.mark.parametrize(
    "role", [NO_ROLE, *ROLES.values()], ids=lambda role: role.name or "raw"
)
def test_spec_task_sample_from_held_out_run_is_withheld(corpus, role):
    from kiln_ai.datamodel.spec import Spec, TaskSample
    from kiln_ai.datamodel.spec_properties import SpecType, ToneProperties

    client, base, _, judge, config, legacy_run, _ = corpus
    spec = Spec(
        name="Spec",
        definition="d",
        properties=ToneProperties(
            spec_type=SpecType.tone, core_requirement="c", tone_description="t"
        ),
        eval_id=judge.split("/")[-3],
        task_sample=TaskSample(input=legacy_run.input, output="held-out answer"),
        parent=config.parent,
    )
    spec.save_to_file()
    headers = {"X-Kiln-Role": role.name} if role.name else {}
    listed = client.get(f"{base}/specs", headers=headers)
    one = client.get(f"{base}/specs/{spec.id}", headers=headers)
    if role.name == "tuner_val":
        assert listed.status_code == one.status_code == 403
        return
    assert listed.status_code == one.status_code == 200
    samples = [listed.json()[0]["task_sample"], one.json()["task_sample"]]
    if role.withheld_item_splits:
        assert samples == [None, None]
        assert "held-out" not in listed.text + one.text
    else:
        assert samples == [{"input": "held-out input", "output": "held-out answer"}] * 2
