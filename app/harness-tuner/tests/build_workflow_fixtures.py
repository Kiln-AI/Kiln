import asyncio

from native_helper_fixtures import PROJECT, FakeKiln
from test_quarantine import TASK
from test_trainset import trainset_project

from kiln_harness_tuner.dispatch.build_workflows import apply_workflow
from kiln_harness_tuner.native_lever_models import WorkflowRequest
from kiln_harness_tuner.native_levers import BuildState, BuildWorkflows
from kiln_harness_tuner.restrictions import ToolLock
from kiln_harness_tuner.trainset import compute


class WorkflowFixture(BuildWorkflows):
    test_role: str


def workflows(tmp_path, routes, role="create_experiment_rc", policy=None):
    project = trainset_project(tmp_path)
    run_dir = tmp_path / "run"
    run_dir.mkdir(exist_ok=True)
    state = BuildState(
        PROJECT,
        TASK,
        compute(project.root, TASK),
        run_dir,
        project.root,
        policy,
        ToolLock(),
    )
    kiln = FakeKiln(routes)
    service = WorkflowFixture(kiln, state)
    service.test_role = role
    return service, kiln


def run_workflow(service, workflow, **arguments):
    req = WorkflowRequest(workflow=workflow, arguments=arguments)
    return asyncio.run(apply_workflow(service.test_role, service, req)).model_dump(
        mode="json"
    )
