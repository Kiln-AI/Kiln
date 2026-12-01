import json

import pytest
from fastapi.testclient import TestClient
from kiln_ai.datamodel import Project, Task, TaskOutput, TaskRun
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
    TaskRunSplit,
    UserMessage,
)
from kiln_ai.datamodel.task_run import EvalItemSource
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
            output=TaskOutput(output=text),
            trace=[{"role": "user", "content": text}],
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
