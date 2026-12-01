import asyncio
import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Annotated, Any, Literal

from fastapi import FastAPI, HTTPException, Path, Query
from kiln_ai.adapters.adapter_registry import adapter_for_task, load_skills_for_task
from kiln_ai.adapters.data_gen.data_gen_prompts import (
    RatedSample,
    generate_guidance_refinement_prompt,
)
from kiln_ai.adapters.data_gen.data_gen_task import (
    DataGenCategoriesTask,
    DataGenCategoriesTaskInput,
    DataGenSampleTask,
    DataGenSampleTaskInput,
    DataGenSingleInputTask,
    DataGenSingleInputTaskInput,
    wrap_task_with_guidance,
)
from kiln_ai.adapters.data_gen.qna_gen_task import DataGenQnaTask, DataGenQnaTaskInput
from kiln_ai.adapters.model_adapters.base_adapter import AdapterConfig
from kiln_ai.adapters.prompt_builders import prompt_builder_from_id
from kiln_ai.datamodel import DataSource, DataSourceType, TaskRun, generate_model_id
from kiln_ai.datamodel.data_guide import DataGuide, DataGuideSource
from kiln_ai.datamodel.extraction import Document
from kiln_ai.datamodel.prompt_id import PromptGenerators
from kiln_ai.datamodel.run_config import KilnAgentRunConfigProperties
from kiln_ai.datamodel.task import RunConfigProperties, Task
from kiln_ai.datamodel.task_output import TaskOutput
from kiln_ai.utils.async_job_runner import AsyncJobRunner
from kiln_ai.utils.open_ai_types import (
    ChatCompletionAssistantMessageParamWrapper,
    ChatCompletionMessageParam,
)
from kiln_server.custom_errors import not_found_error
from kiln_server.project_api import project_from_id
from kiln_server.task_api import task_from_id
from kiln_server.utils.agent_checks import (
    ALLOW_AGENT,
    CHAT,
    agent_policy_require_approval,
    roles,
)
from openai.types.chat import (
    ChatCompletionSystemMessageParam,
    ChatCompletionUserMessageParam,
)
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class DataGenCategoriesApiInput(BaseModel):
    node_path: list[str] = Field(
        description="Path to the node in the category tree", default=[]
    )
    num_subtopics: int = Field(description="Number of subtopics to generate", default=6)
    gen_type: Literal["eval", "training"] = Field(
        description="The type of task to generate topics for"
    )
    guidance: str | None = Field(
        description="Optional human guidance for generation",
        default=None,
    )
    data_guide: str | None = Field(
        description="Optional per-run data guide override. Sent in addition to any human guidance.",
        default=None,
    )
    existing_topics: list[str] | None = Field(
        description="Optional list of existing topics to avoid",
        default=None,
    )
    run_config_properties: KilnAgentRunConfigProperties = Field(
        description="The run config properties to use for topic generation"
    )


class DataGenSampleApiInput(BaseModel):
    topic: list[str] = Field(description="Topic path for sample generation", default=[])
    num_samples: int = Field(description="Number of samples to generate", default=8)
    gen_type: Literal["training", "eval"] = Field(
        description="The type of data generation: eval or training."
    )
    guidance: str | None = Field(
        description="Optional custom guidance for generation",
        default=None,
    )
    data_guide: str | None = Field(
        description="Optional per-run input data guide override. Replaces the task's persisted input data guide for this run.",
        default=None,
    )
    run_config_properties: KilnAgentRunConfigProperties = Field(
        description="The run config properties to use for input generation"
    )


class SaveTaskDataGuideInput(BaseModel):
    guide: str = Field(
        default="",
        description="Markdown body of the input data guide.",
    )
    source: DataGuideSource | None = Field(
        default=None,
        description="Which flow created this guide. Determines which refine metaprompter branch runs on subsequent edits. On edit, omit to preserve the existing source; on first save, send the originating flow.",
    )


class GuidePreviewSample(BaseModel):
    input: str = Field(description="Generated sample input")


class GuidePreviewInput(BaseModel):
    guide: str = Field(
        default="",
        description="Markdown body of the input data guide being previewed.",
    )
    run_config_properties: KilnAgentRunConfigProperties = Field(
        description="The model config to use for preview input generation"
    )
    num_samples: int = Field(
        description="Number of preview samples to generate",
        default=5,
        ge=1,
        le=20,
    )


class GuideRefineInput(BaseModel):
    current_guide: str = Field(
        default="",
        description="Markdown body of the current input data guide — the metaprompter rewrites it wholesale.",
    )
    source: DataGuideSource | None = Field(
        default=None,
        description=(
            "Which flow owns the in-memory guide, so the metaprompter branches "
            "correctly during the pre-save refine loop. When omitted, falls back "
            "to the persisted guide's source (correct only once the guide is saved)."
        ),
    )
    feedback: str = Field(
        description="User feedback on what's wrong with the previewed inputs"
    )
    preview_samples: list[RatedSample] = Field(
        description="The previewed inputs the user is giving feedback on, each rated by the user as realistic (true) or needs work (false)"
    )
    run_config_properties: KilnAgentRunConfigProperties = Field(
        description="The model config to use for the metaprompter call itself."
    )


class GuideRefineOutput(BaseModel):
    """Structured output schema for the LLM refinement task — the full
    refined input data guide markdown."""

    guide: str = Field(
        description=(
            "Full refined input data guide markdown. Manual-flow guides include "
            "`# Reference Inputs` plus `# Semantics`, `# Style`, "
            "`# Presentation Defaults`. Kiln Pro / Copilot-flow guides include "
            "only `# Semantics`, `# Style`, `# Presentation Defaults`."
        ),
    )


class GuideRefineResponse(BaseModel):
    refined_guide: str = Field(
        description="The refined input data guide markdown returned by the metaprompter."
    )


class DataGenSaveSamplesApiInput(BaseModel):
    input: str | dict = Field(description="Input for this sample")
    topic_path: list[str] = Field(
        description="The path to the topic for this sample. Empty is the root topic."
    )
    input_model_name: str = Field(
        description="The name of the model used to generate the input"
    )
    input_provider: str = Field(
        description="The provider of the model used to generate the input"
    )
    run_config_properties: RunConfigProperties = Field(
        description="The run config properties to use for output generation"
    )
    guidance: str | None = Field(
        description="Optional custom guidance for generation",
        default=None,
    )
    tags: list[str] | None = Field(
        description="Tags to add to the sample",
        default=None,
    )


class DataGenQnaApiInput(BaseModel):
    document_id: str = Field(description="Document ID for Q&A generation")
    part_text: list[str] = Field(description="Part text for Q&A generation", default=[])
    num_samples: int = Field(
        description="Number of Q&A pairs to generate for this part", default=10
    )
    run_config_properties: KilnAgentRunConfigProperties = Field(
        description="The run config properties to use for the output"
    )
    guidance: str | None = Field(
        description="Optional custom guidance for generation",
        default=None,
    )
    tags: list[str] | None = Field(
        description="Tags to add to the sample",
        default=None,
    )


class SaveQnaPairInput(BaseModel):
    query: str = Field(description="The synthetic user query")
    answer: str = Field(
        description="The synthetic assistant answer/response for the given user query"
    )
    model_name: str = Field(description="Model name used to generate the Q&A pair")
    model_provider: str = Field(
        description="Model provider used to generate the Q&A pair"
    )
    tags: list[str] | None = Field(default=None, description="Optional tags")


# --- Kiln Pro batch generation ----------------------------------------------
# Generate inputs/outputs for N plan prompts in parallel as an in-process job on
# the local server. The browser starts a job and polls its status, sidestepping
# the browser's per-host connection limit — the concurrency lives here.

# Cap simultaneous in-flight LLM calls per batch job so we don't overwhelm
# provider rate limits.
BATCH_CONCURRENCY = 20


class GenerateInputsBatchInput(BaseModel):
    prompts: list[str] = Field(
        description="One tailored prompt per input. Each is used as the guidance for a single input-generation call."
    )
    data_guide: str | None = Field(
        description="The input data guide to include in every input-generation call. Send it when the user has 'Use Data Guide' on, and null when off — null means 'do not use a guide', not 'fall back to the task's saved guide'.",
        default=None,
    )
    run_config_properties: KilnAgentRunConfigProperties = Field(
        description="The run config properties (model, provider, tools, skills) to use for input generation."
    )


class GenerateOutputsBatchItem(BaseModel):
    index: int = Field(description="Stable index of this item within the batch.")
    input: str | dict = Field(description="The generated input to run the task on.")


class GenerateOutputsBatchInput(BaseModel):
    items: list[GenerateOutputsBatchItem] = Field(
        description="The inputs to generate outputs for."
    )
    input_model_name: str = Field(
        description="The model used to generate the inputs (recorded on each run)."
    )
    input_provider: str = Field(
        description="The provider used to generate the inputs (recorded on each run)."
    )
    run_config_properties: RunConfigProperties = Field(
        description="The run config properties to use for output generation."
    )
    guidance: str | None = Field(
        description="Optional custom guidance for output generation.",
        default=None,
    )
    session_id: str | None = Field(
        description="Optional session ID to group generated samples.",
        default=None,
    )
    tags: list[str] | None = Field(
        description="Tags to add to each generated sample.",
        default=None,
    )


class StartBatchJobOutput(BaseModel):
    job_id: str = Field(description="Identifier for the started batch job.")


class InputsBatchResultItem(BaseModel):
    index: int
    input: str | dict | None = None
    error: str | None = None


class InputsBatchStatusOutput(BaseModel):
    status: Literal["running", "complete", "error"]
    total: int
    completed: int
    errors: int
    model_name: str
    model_provider: str
    results: list[InputsBatchResultItem]
    error_message: str | None = None


class OutputsBatchResultItem(BaseModel):
    index: int
    task_run: TaskRun | None = None
    error: str | None = None


class OutputsBatchStatusOutput(BaseModel):
    status: Literal["running", "complete", "error"]
    total: int
    completed: int
    errors: int
    results: list[OutputsBatchResultItem]
    error_message: str | None = None


@dataclass
class _BatchJob:
    job_id: str
    project_id: str
    task_id: str
    kind: Literal["inputs", "outputs"]
    total: int
    status: Literal["running", "complete", "error"] = "running"
    completed: int = 0
    errors: int = 0
    error_message: str | None = None
    model_name: str | None = None
    model_provider: str | None = None
    # For inputs jobs: {index, input, error}. For outputs jobs: {index, task_run, error}.
    results: list[dict[str, Any]] = field(default_factory=list)


# In-memory registry of batch jobs, keyed by job_id. Lives for the process
# lifetime (matches the desktop server's single-process model).
_batch_jobs: dict[str, _BatchJob] = {}
# Cap the registry so the long-lived desktop process doesn't accumulate finished
# jobs forever. Well above any realistic number of concurrent batches.
_MAX_BATCH_JOBS = 100
# Hold references to background tasks so they aren't garbage-collected mid-run.
_batch_background_tasks: set[asyncio.Task] = set()


def _register_batch_job(job: _BatchJob) -> None:
    """Register a batch job, evicting old finished jobs to bound memory.

    Only terminal (complete/error) jobs are evicted, oldest first, so a job
    that's still running or hasn't been polled to completion is never dropped.
    """
    _batch_jobs[job.job_id] = job
    if len(_batch_jobs) <= _MAX_BATCH_JOBS:
        return
    for job_id, existing in list(_batch_jobs.items()):
        if len(_batch_jobs) <= _MAX_BATCH_JOBS:
            break
        if existing.status in ("complete", "error"):
            del _batch_jobs[job_id]


def _spawn_batch_task(coro) -> None:
    task = asyncio.create_task(coro)
    _batch_background_tasks.add(task)

    def _on_done(finished: asyncio.Task) -> None:
        _batch_background_tasks.discard(finished)
        # The job runners record their own errors on the job object, so a task
        # raising here is unexpected — surface it instead of letting it vanish.
        if not finished.cancelled() and finished.exception() is not None:
            logger.error(
                "Batch background task failed",
                exc_info=finished.exception(),
            )

    task.add_done_callback(_on_done)


async def _generate_one_input(
    project,
    task: Task,
    run_config_properties: KilnAgentRunConfigProperties,
    data_guide: str | None,
    prompt: str,
) -> str | dict:
    """Generate a single synthetic input using one batch-plan prompt as its guidance.

    The data guide and the prompt go to the model as separate blocks: the guide
    constrains every input, the prompt only this one.
    """
    # None means the "Use Data Guide" toggle is off, so unlike `_resolve_data_guide`
    # this must not fall back to the task's saved guide.
    data_guide_section = (
        _data_guide_guidance(task, "inputs", data_guide) if data_guide else None
    )
    sample_task = DataGenSingleInputTask(
        target_task=task,
        parent_project=project,
        data_guide=data_guide_section,
    )
    # The guidance goes in the user message, not the system instruction — it
    # varies per call and is LLM-generated, so it's data, not an instruction.
    task_input = DataGenSingleInputTaskInput.from_task(task=task, input_guidance=prompt)

    rcp = run_config_properties.model_copy()
    rcp.prompt_id = PromptGenerators.SIMPLE
    skills = load_skills_for_task(sample_task, rcp)
    adapter = adapter_for_task(
        sample_task,
        run_config_properties=rcp,
        base_adapter_config=AdapterConfig(skills=skills),
    )

    samples_run = await adapter.invoke(task_input.model_dump())
    if samples_run.output is None or samples_run.output.output is None:
        raise ValueError("No output returned from input generation")
    parsed = json.loads(samples_run.output.output)
    if "generated_input" not in parsed:
        raise ValueError("No input generated")
    return parsed["generated_input"]


async def _generate_one_output(
    project_id: str,
    task_id: str,
    item_input: str | dict,
    input_model_name: str,
    input_provider: str,
    run_config_properties: RunConfigProperties,
    guidance: str | None,
    session_id: str | None,
    tags: list[str] | None,
) -> TaskRun:
    """Run the task on a single input to produce an (unsaved) output run."""
    # Reload the task per call: generate_sample mutates task.instruction, so a
    # shared instance would race across concurrent jobs.
    task = task_from_id(project_id, task_id)

    g = guidance or ""
    if g.strip() != "":
        task.instruction = wrap_task_with_guidance(task.instruction, g)

    skills = load_skills_for_task(task, run_config_properties)
    adapter = adapter_for_task(
        task,
        run_config_properties=run_config_properties,
        base_adapter_config=AdapterConfig(allow_saving=False, skills=skills),
    )

    properties: dict[str, str | int | float] = {
        "model_name": input_model_name,
        "model_provider": input_provider,
        "adapter_name": "kiln_data_gen",
    }
    run = await adapter.invoke(
        input=item_input,
        input_source=DataSource(
            type=DataSourceType.synthetic,
            properties=properties,
        ),
    )

    run_tags = ["synthetic"]
    if session_id:
        run_tags.append(f"synthetic_session_{session_id}")
    if tags:
        run_tags.extend(tags)
    run.tags = run_tags
    # Not saved to disk yet; the frontend needs an ID to track it before saving.
    run.id = generate_model_id()
    return run


async def _run_inputs_batch_job(
    job: _BatchJob,
    project,
    task: Task,
    run_config_properties: KilnAgentRunConfigProperties,
    data_guide: str | None,
    prompts: list[str],
) -> None:
    job.results = [
        {"index": i, "input": None, "error": None} for i in range(len(prompts))
    ]

    async def run_one(item: tuple[int, str]) -> bool:
        idx, prompt = item
        try:
            value = await _generate_one_input(
                project, task, run_config_properties, data_guide, prompt
            )
            job.results[idx]["input"] = value
            return True
        except Exception as e:
            job.results[idx]["error"] = str(e)
            return False

    runner = AsyncJobRunner(
        jobs=list(enumerate(prompts)),
        run_job_fn=run_one,
        concurrency=BATCH_CONCURRENCY,
        max_retries=1,
    )
    try:
        async for progress in runner.run():
            job.completed = progress.complete
            job.errors = progress.errors
    except Exception as e:
        job.status = "error"
        job.error_message = str(e)
        return
    job.status = (
        "error" if (len(prompts) > 0 and job.errors >= len(prompts)) else "complete"
    )


async def _run_outputs_batch_job(
    job: _BatchJob,
    project_id: str,
    task_id: str,
    items: list[GenerateOutputsBatchItem],
    input_model_name: str,
    input_provider: str,
    run_config_properties: RunConfigProperties,
    guidance: str | None,
    session_id: str | None,
    tags: list[str] | None,
) -> None:
    job.results = [{"index": it.index, "task_run": None, "error": None} for it in items]

    async def run_one(pos_item: tuple[int, GenerateOutputsBatchItem]) -> bool:
        pos, it = pos_item
        try:
            run = await _generate_one_output(
                project_id,
                task_id,
                it.input,
                input_model_name,
                input_provider,
                run_config_properties,
                guidance,
                session_id,
                tags,
            )
            job.results[pos]["task_run"] = run
            return True
        except Exception as e:
            job.results[pos]["error"] = str(e)
            return False

    runner = AsyncJobRunner(
        jobs=list(enumerate(items)),
        run_job_fn=run_one,
        concurrency=BATCH_CONCURRENCY,
        max_retries=1,
    )
    try:
        async for progress in runner.run():
            job.completed = progress.complete
            job.errors = progress.errors
    except Exception as e:
        job.status = "error"
        job.error_message = str(e)
        return
    job.status = (
        "error" if (len(items) > 0 and job.errors >= len(items)) else "complete"
    )


def _get_batch_job(
    job_id: str,
    project_id: str,
    task_id: str,
    kind: Literal["inputs", "outputs"],
) -> _BatchJob:
    job = _batch_jobs.get(job_id)
    if (
        job is None
        or job.project_id != project_id
        or job.task_id != task_id
        or job.kind != kind
    ):
        raise HTTPException(
            status_code=404,
            detail=(
                f"Batch job not found. ID: {job_id}. Batch jobs are kept only "
                "while Kiln runs and are not listed in /api/jobs; start the batch "
                "again."
            ),
        )
    return job


def connect_data_gen_api(app: FastAPI):
    @app.post(
        "/api/projects/{project_id}/tasks/{task_id}/generate_categories",
        summary="Generate Categories",
        tags=["Synthetic Data"],
        openapi_extra=roles(
            agent_policy_require_approval("Generate categories using LLM?"), CHAT
        ),
    )
    async def generate_categories(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        input: DataGenCategoriesApiInput,
    ) -> TaskRun:
        """Generate topics, or subtopics under a node of the topic tree, for synthetic
        data on the task. Calls a model; saves nothing. The task's saved data guide
        is used unless data_guide is set. Built for the app's Synthetic Data flow."""
        project = project_from_id(project_id)
        task = task_from_id(project_id, task_id)

        combined_guidance = _combine_guidance(
            task,
            input.guidance,
            "topics",
            input.data_guide,
        )
        categories_task = DataGenCategoriesTask(
            gen_type=input.gen_type,
            parent_project=project,
            guidance=combined_guidance,
        )

        task_input = DataGenCategoriesTaskInput.from_task(
            task=task,
            node_path=input.node_path,
            num_subtopics=input.num_subtopics,
            existing_topics=input.existing_topics,
        )

        run_config_properties = input.run_config_properties.model_copy()
        # Override prompt id to simple just in case we change the default in the UI in the future.
        run_config_properties.prompt_id = PromptGenerators.SIMPLE
        skills = load_skills_for_task(categories_task, run_config_properties)
        adapter = adapter_for_task(
            categories_task,
            run_config_properties=run_config_properties,
            base_adapter_config=AdapterConfig(skills=skills),
        )

        categories_run = await adapter.invoke(task_input.model_dump())
        return categories_run

    @app.post(
        "/api/projects/{project_id}/tasks/{task_id}/generate_inputs",
        summary="Generate Inputs",
        tags=["Synthetic Data"],
        openapi_extra=roles(
            agent_policy_require_approval("Generate inputs using LLM?"), CHAT
        ),
    )
    async def generate_samples(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        input: DataGenSampleApiInput,
    ) -> TaskRun:
        """Generate synthetic inputs for the task, under one topic. Calls a model; saves
        nothing. The task's saved data guide is used unless data_guide is set. Built
        for the app's Synthetic Data flow."""
        project = project_from_id(project_id)
        task = task_from_id(project_id, task_id)

        combined_guidance = _combine_guidance(
            task,
            input.guidance,
            "inputs",
            input.data_guide,
        )
        sample_task = DataGenSampleTask(
            target_task=task,
            gen_type=input.gen_type,
            parent_project=project,
            guidance=combined_guidance,
        )

        task_input = DataGenSampleTaskInput.from_task(
            task=task,
            topic=input.topic,
            num_samples=input.num_samples,
        )

        run_config_properties = input.run_config_properties.model_copy()
        # Override prompt id to simple just in case we change the default in the UI in the future.
        run_config_properties.prompt_id = PromptGenerators.SIMPLE
        skills = load_skills_for_task(sample_task, run_config_properties)
        adapter = adapter_for_task(
            sample_task,
            run_config_properties=run_config_properties,
            base_adapter_config=AdapterConfig(skills=skills),
        )

        samples_run = await adapter.invoke(task_input.model_dump())
        return samples_run

    @app.post(
        "/api/projects/{project_id}/tasks/{task_id}/save_sample",
        summary="Save Sample",
        tags=["Synthetic Data"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def save_sample(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        task_run: TaskRun,
    ) -> TaskRun:
        """
        Save a sample generated by the generate_sample endpoint. Built for the app's
        Synthetic Data flow.
        """
        task = task_from_id(project_id, task_id)
        # Set parent to task to ensure the correct path is used
        task_run.parent = task
        task_run.save_to_file()
        return task_run

    @app.post(
        "/api/projects/{project_id}/tasks/{task_id}/generate_sample",
        summary="Generate Sample",
        tags=["Synthetic Data"],
        openapi_extra=roles(
            agent_policy_require_approval("Generate a sample using LLM?"), CHAT
        ),
    )
    async def generate_sample(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        sample: DataGenSaveSamplesApiInput,
        session_id: Annotated[
            str | None,
            Query(description="Optional session ID to group generated samples."),
        ] = None,
    ) -> TaskRun:
        """Run the task on one synthetic input and return the run, tagged synthetic,
        without saving it. Save it with Save Sample. Built for the app's Synthetic
        Data flow."""
        task = task_from_id(project_id, task_id)

        # The Data Guide is intentionally NOT injected at the output generation
        # stage — it describes inputs only, and output behavior is owned by the
        # task's system prompt + output schema. Only the template guidance for
        # the output stage flows here, plus the topic path.
        guidance = sample.guidance or ""
        if len(sample.topic_path) > 0:
            guidance += f"""\n## Topic Path
The topic path for this sample is:
[{", ".join(f'"{topic}"' for topic in sample.topic_path)}]"""

        if guidance.strip() != "":
            task.instruction = wrap_task_with_guidance(task.instruction, guidance)

        skills = load_skills_for_task(task, sample.run_config_properties)
        adapter = adapter_for_task(
            task,
            run_config_properties=sample.run_config_properties,
            base_adapter_config=AdapterConfig(allow_saving=False, skills=skills),
        )

        properties: dict[str, str | int | float] = {
            "model_name": sample.input_model_name,
            "model_provider": sample.input_provider,
            "adapter_name": "kiln_data_gen",
        }
        topic_path = topic_path_to_string(sample.topic_path)
        if topic_path:
            properties["topic_path"] = topic_path

        run = await adapter.invoke(
            input=sample.input,
            input_source=DataSource(
                type=DataSourceType.synthetic,
                properties=properties,
            ),
        )

        tags = ["synthetic"]
        if session_id:
            tags.append(f"synthetic_session_{session_id}")

        if sample.tags:
            tags.extend(sample.tags)
        run.tags = tags

        # we do not save the TaskRun to disk, so the ID is null, but we need
        # an ID in the frontend to identify the sample before / after saving it
        run.id = generate_model_id()

        return run

    @app.post(
        "/api/projects/{project_id}/tasks/{task_id}/generate_inputs_batch",
        summary="Generate Inputs Batch",
        tags=["Synthetic Data"],
        openapi_extra=roles(
            agent_policy_require_approval("Generate a batch of inputs using LLM?"), CHAT
        ),
    )
    async def start_generate_inputs_batch(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        input: GenerateInputsBatchInput,
    ) -> StartBatchJobOutput:
        """Start an in-process job that generates one input per prompt in
        parallel. Poll the status endpoint for progress and results. Built for the
        app's Synthetic Data flow."""
        project = project_from_id(project_id)
        task = task_from_id(project_id, task_id)

        job = _BatchJob(
            job_id=generate_model_id(),
            project_id=project_id,
            task_id=task_id,
            kind="inputs",
            total=len(input.prompts),
            model_name=input.run_config_properties.model_name,
            model_provider=input.run_config_properties.model_provider_name,
        )
        _register_batch_job(job)
        _spawn_batch_task(
            _run_inputs_batch_job(
                job,
                project,
                task,
                input.run_config_properties,
                input.data_guide,
                input.prompts,
            )
        )
        return StartBatchJobOutput(job_id=job.job_id)

    @app.get(
        "/api/projects/{project_id}/tasks/{task_id}/generate_inputs_batch/{job_id}",
        summary="Generate Inputs Batch Status",
        tags=["Synthetic Data"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def generate_inputs_batch_status(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        job_id: Annotated[str, Path(description="The batch job identifier.")],
    ) -> InputsBatchStatusOutput:
        """Get the progress and the results so far of a Generate Inputs Batch job."""
        # Validate the route scope before serving by job_id.
        task_from_id(project_id, task_id)
        job = _get_batch_job(job_id, project_id, task_id, "inputs")
        return InputsBatchStatusOutput(
            status=job.status,
            total=job.total,
            completed=job.completed,
            errors=job.errors,
            model_name=job.model_name or "",
            model_provider=job.model_provider or "",
            results=[InputsBatchResultItem(**r) for r in job.results],
            error_message=job.error_message,
        )

    @app.post(
        "/api/projects/{project_id}/tasks/{task_id}/generate_outputs_batch",
        summary="Generate Outputs Batch",
        tags=["Synthetic Data"],
        openapi_extra=roles(
            agent_policy_require_approval("Generate a batch of outputs using LLM?"),
            CHAT,
        ),
    )
    async def start_generate_outputs_batch(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        input: GenerateOutputsBatchInput,
    ) -> StartBatchJobOutput:
        """Start an in-process job that runs the task on each input in parallel.
        Poll the status endpoint for progress and the resulting (unsaved) runs. Built
        for the app's Synthetic Data flow."""
        task_from_id(project_id, task_id)

        job = _BatchJob(
            job_id=generate_model_id(),
            project_id=project_id,
            task_id=task_id,
            kind="outputs",
            total=len(input.items),
        )
        _register_batch_job(job)
        _spawn_batch_task(
            _run_outputs_batch_job(
                job,
                project_id,
                task_id,
                input.items,
                input.input_model_name,
                input.input_provider,
                input.run_config_properties,
                input.guidance,
                input.session_id,
                input.tags,
            )
        )
        return StartBatchJobOutput(job_id=job.job_id)

    @app.get(
        "/api/projects/{project_id}/tasks/{task_id}/generate_outputs_batch/{job_id}",
        summary="Generate Outputs Batch Status",
        tags=["Synthetic Data"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def generate_outputs_batch_status(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        job_id: Annotated[str, Path(description="The batch job identifier.")],
    ) -> OutputsBatchStatusOutput:
        """Get the progress and the saved runs so far of a Generate Outputs Batch job."""
        task_from_id(project_id, task_id)
        job = _get_batch_job(job_id, project_id, task_id, "outputs")
        return OutputsBatchStatusOutput(
            status=job.status,
            total=job.total,
            completed=job.completed,
            errors=job.errors,
            results=[OutputsBatchResultItem(**r) for r in job.results],
            error_message=job.error_message,
        )

    @app.post(
        "/api/projects/{project_id}/tasks/{task_id}/generate_qna",
        summary="Generate Q&A Pairs",
        tags=["Synthetic Data"],
        openapi_extra=roles(
            agent_policy_require_approval("Generate Q&A pairs using LLM?"), CHAT
        ),
    )
    async def generate_qna_pairs(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        input: DataGenQnaApiInput,
        session_id: Annotated[
            str | None,
            Query(description="Optional session ID to group generated Q&A pairs."),
        ] = None,
    ) -> TaskRun:
        """Generate question and answer pairs from the text of one document, for a RAG
        task. Calls a model; saves nothing."""
        project = project_from_id(project_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")

        task = task_from_id(project_id, task_id)
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")

        doc = Document.from_id_and_parent_path(input.document_id, project.path)
        if not doc:
            raise not_found_error("Document", input.document_id, "project's documents")

        qna_task = DataGenQnaTask(target_task=task, guidance=input.guidance)
        task_input = DataGenQnaTaskInput(
            kiln_data_gen_document_name=doc.friendly_name,
            kiln_data_gen_part_text=input.part_text,
            kiln_data_gen_num_samples=input.num_samples,
        )
        skills = load_skills_for_task(qna_task, input.run_config_properties)
        adapter = adapter_for_task(
            qna_task,
            run_config_properties=input.run_config_properties,
            base_adapter_config=AdapterConfig(skills=skills),
        )
        qna_run = await adapter.invoke(task_input.model_dump())

        tags = ["synthetic", "qna"]
        if session_id:
            tags.append(f"synthetic_qna_session_{session_id}")

        if input.tags:
            tags.extend(input.tags)
        qna_run.tags = tags

        return qna_run

    @app.post(
        "/api/projects/{project_id}/tasks/{task_id}/save_qna_pair",
        summary="Save Q&A Pair",
        tags=["Synthetic Data"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def save_qna_pair(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        input: SaveQnaPairInput,
        session_id: Annotated[
            str, Query(description="Session ID to group saved Q&A pairs.")
        ],
    ) -> TaskRun:
        """
        Save a single QnA pair as a TaskRun. We store the task's system prompt
        as the system message, the query as the user message, and the answer
        as the assistant message in the trace. The output is the answer.
        """
        task = task_from_id(project_id, task_id)

        # Build trace in OpenAI message format using the task instruction as system prompt
        system_msg: ChatCompletionSystemMessageParam = {
            "role": "system",
            "content": task.instruction,
        }
        user_msg: ChatCompletionUserMessageParam = {
            "role": "user",
            "content": input.query,
        }
        assistant_msg: ChatCompletionAssistantMessageParamWrapper = {
            "role": "assistant",
            "content": input.answer,
        }
        trace: list[ChatCompletionMessageParam] = [
            system_msg,
            user_msg,
            assistant_msg,
        ]

        task_run = TaskRun(
            input=input.query,
            input_source=DataSource(
                type=DataSourceType.synthetic,
                properties=(
                    {
                        "model_name": input.model_name,
                        "model_provider": input.model_provider,
                        "adapter_name": "kiln_qna_manual_save",
                    }
                ),
            ),
            output=TaskOutput(
                output=input.answer,
                source=DataSource(
                    type=DataSourceType.synthetic,
                    properties=(
                        {
                            "model_name": input.model_name,
                            "model_provider": input.model_provider,
                            "adapter_name": "kiln_qna_manual_save",
                        }
                    ),
                ),
            ),
            tags=[
                "synthetic",
                "qna",
                f"synthetic_qna_session_{session_id}",
                *(input.tags or []),
            ],
            trace=trace,
        )

        task_run.parent = task
        task_run.save_to_file()
        return task_run

    @app.get(
        "/api/projects/{project_id}/tasks/{task_id}/data_gen_guide",
        summary="Get Task Data Guide",
        tags=["Synthetic Data"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def get_data_gen_guide(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
    ) -> DataGuide | None:
        """Get the task's saved data guide: what realistic inputs look like, used by
        synthetic data generation. Null when there is none."""
        task = task_from_id(project_id, task_id)
        return task.current_data_guide()

    @app.post(
        "/api/projects/{project_id}/tasks/{task_id}/data_gen_guide",
        summary="Save Task Data Guide",
        tags=["Synthetic Data"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def save_data_gen_guide(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        input: SaveTaskDataGuideInput,
    ) -> DataGuide:
        """Save the task's data guide, replacing the current one. A task has at most
        one."""
        task = task_from_id(project_id, task_id)

        if not input.guide.strip():
            raise HTTPException(
                status_code=400,
                detail="Data guide cannot be empty. Use DELETE to remove it.",
            )

        # By design there is at most one DataGuide per task. Reuse the existing
        # file if present (so git history of the guide stays in one place);
        # otherwise create the first one.
        existing = task.current_data_guide()
        if existing is not None:
            existing.guide = input.guide
            if input.source is not None:
                existing.source = input.source
            existing.save_to_file()
            return existing
        guide = DataGuide(
            parent=task,
            guide=input.guide,
            source=input.source or "manual",
        )
        guide.save_to_file()
        return guide

    @app.delete(
        "/api/projects/{project_id}/tasks/{task_id}/data_gen_guide",
        summary="Delete Task Data Guide",
        tags=["Synthetic Data"],
        openapi_extra=roles(
            agent_policy_require_approval("Delete saved Data Guide?"), CHAT
        ),
    )
    async def delete_data_gen_guide(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
    ) -> None:
        """Delete the task's saved data guide. Does nothing when there is none."""
        task = task_from_id(project_id, task_id)
        existing = task.current_data_guide()
        if existing is not None:
            existing.delete()

    @app.post(
        "/api/projects/{project_id}/tasks/{task_id}/data_gen_guide_preview",
        summary="Preview Task Data Guide",
        tags=["Synthetic Data"],
        openapi_extra=roles(
            agent_policy_require_approval("Generate preview samples using LLM?"), CHAT
        ),
    )
    async def preview_data_gen_guide(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        input: GuidePreviewInput,
    ) -> list[GuidePreviewSample]:
        """Generate a few sample inputs from a draft data guide, to check it before
        saving. Calls a model; saves nothing."""
        return await generate_input_preview_samples(
            task=task_from_id(project_id, task_id),
            guide=input.guide,
            run_config_properties=input.run_config_properties,
            num_samples=input.num_samples,
        )

    @app.post(
        "/api/projects/{project_id}/tasks/{task_id}/data_gen_guide_refine",
        summary="Refine Task Data Guide",
        tags=["Synthetic Data"],
        openapi_extra=roles(
            agent_policy_require_approval("Refine guidance using LLM?"), CHAT
        ),
    )
    async def refine_data_gen_guide(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        input: GuideRefineInput,
    ) -> GuideRefineResponse:
        """Rewrite a draft data guide from feedback on its preview samples. Calls a
        model; saves nothing: save the result with Save Task Data Guide."""
        task = task_from_id(project_id, task_id)

        if input.source is not None:
            guide_source: DataGuideSource = input.source
        else:
            saved_guide = task.current_data_guide(readonly=True)
            guide_source = saved_guide.source if saved_guide is not None else "manual"

        system_prompt = generate_guidance_refinement_prompt(
            task_instruction=_resolve_task_runtime_prompt(task),
            current_guide=input.current_guide,
            preview_samples=input.preview_samples,
            feedback=input.feedback,
            source=guide_source,
            task_input_json_schema=task.input_json_schema,
        )

        run_config = input.run_config_properties.model_copy()
        run_config.prompt_id = PromptGenerators.SIMPLE

        refine_task = Task(
            name="guidance_refinement",
            instruction=system_prompt,
            output_json_schema=json.dumps(GuideRefineOutput.model_json_schema()),
        )

        adapter = adapter_for_task(
            refine_task,
            run_config_properties=run_config,
            base_adapter_config=AdapterConfig(allow_saving=False),
        )

        refine_run = await adapter.invoke(
            input="Please refine the input guidance based on the feedback provided in your instructions."
        )

        if not refine_run.output or not refine_run.output.output:
            raise HTTPException(status_code=500, detail="Failed to refine guidance")

        try:
            parsed = json.loads(refine_run.output.output)
        except json.JSONDecodeError:
            raise HTTPException(
                status_code=500, detail="Failed to parse refined guidance"
            )
        if not isinstance(parsed, dict):
            raise HTTPException(
                status_code=500, detail="Failed to parse refined guidance"
            )

        new_guide = (parsed.get("guide") or "").strip()

        if not new_guide:
            return GuideRefineResponse(refined_guide=input.current_guide)

        return GuideRefineResponse(refined_guide=new_guide)


_DATA_GUIDE_STAGE_HINTS: dict[Literal["topics", "inputs"], str] = {
    "topics": (
        "You're generating short topic labels for this stage, not data. Use "
        "the `# Semantics` section of the Data Guide to inform what scenarios "
        "the inputs cover. Ignore `# Style` and `# Presentation Defaults` — "
        "those apply at input generation time, not to topic strings. Don't "
        "reproduce input format or length rules in the topic labels."
    ),
    "inputs": (
        "You're generating task **inputs** for this stage. Apply the entire "
        "Data Guide: `# Semantics` for what fields/values/relationships "
        "appear; `# Style` for how inputs read and look (length, formatting, "
        "tone); `# Presentation Defaults` for default conventions. If a "
        "`# Reference Inputs` section is present (manual-flow guides), use "
        "those examples as canonical templates and mirror their structure and "
        "value patterns. Quantitative constraints in `# Style` are CEILINGS; "
        "never exceed them."
    ),
}


async def generate_input_preview_samples(
    task: Task,
    guide: str,
    run_config_properties: KilnAgentRunConfigProperties,
    num_samples: int,
) -> list[GuidePreviewSample]:
    """Generate preview *inputs* for a draft input data guide.

    Reused by both the manual `/data_gen_guide_preview` endpoint and the
    copilot `/copilot/draft_input_data_guide` proxy so they go through the
    same input-generation framing the runtime SDG uses.
    """
    project = task.parent_project()
    if project is None:
        raise HTTPException(status_code=404, detail="Task has no parent project")

    # Wrap the draft guide through `_combine_guidance` so the preview's
    # input-generation pass receives the same Input Data Guide framing
    # (definition, authority cascade, invariants, stage hint) that real
    # `/generate_inputs` uses at runtime.
    input_combined_guidance = _combine_guidance(task, None, "inputs", guide)

    sample_task = DataGenSampleTask(
        target_task=task,
        gen_type="eval",
        parent_project=project,
        guidance=input_combined_guidance,
    )

    rcp = run_config_properties.model_copy()
    rcp.prompt_id = PromptGenerators.SIMPLE
    skills = load_skills_for_task(sample_task, rcp)
    adapter = adapter_for_task(
        sample_task,
        run_config_properties=rcp,
        base_adapter_config=AdapterConfig(skills=skills),
    )

    # Generate each preview sample with its own single-shot call (num_samples=1)
    # fanned out in parallel, rather than asking one call for all `num_samples`.
    # Independent draws better match how runtime SDG produces a single input per
    # call and avoid the model collapsing a batch toward a single theme.
    single_sample_input = DataGenSampleTaskInput.from_task(
        task=task,
        topic=[],
        num_samples=1,
    ).model_dump()

    results = await asyncio.gather(
        *(adapter.invoke(single_sample_input) for _ in range(num_samples)),
        return_exceptions=True,
    )

    preview_samples: list[GuidePreviewSample] = []
    for result in results:
        if isinstance(result, BaseException):
            continue
        if not result.output or not result.output.output:
            continue
        try:
            parsed = json.loads(result.output.output)
            generated_samples = parsed.get("generated_samples", [])
        except (json.JSONDecodeError, AttributeError):
            continue
        if not isinstance(generated_samples, list) or not generated_samples:
            continue
        sample_input = generated_samples[0]
        sample_input_str = (
            json.dumps(sample_input)
            if isinstance(sample_input, (dict, list))
            else str(sample_input)
        )
        preview_samples.append(GuidePreviewSample(input=sample_input_str))

    if not preview_samples:
        raise HTTPException(status_code=500, detail=_preview_failure_detail(results))

    return preview_samples


def _preview_failure_detail(results: Sequence[object]) -> str:
    """Build the user-facing message for a preview run that produced nothing.

    Every sample call is fanned out with `return_exceptions=True`, so a provider
    failure (an expired key, a rate limit) arrives as an exception object rather
    than propagating. Reporting a flat "failed to generate" for those sends the
    user chasing model quality when the real cause — e.g. OpenRouter's 403 "Key
    limit exceeded" — is sitting right there, so pass the provider's own text
    through. The adapter wraps failures in KilnRunError; `original` holds the
    underlying provider exception with the useful message.
    """
    first_error = next((r for r in results if isinstance(r, BaseException)), None)
    if first_error is None:
        # Calls succeeded but nothing parsed into a usable input.
        return (
            "Failed to generate preview inputs: the model returned no usable "
            "inputs. Try again, or generate with a different model."
        )

    original = getattr(first_error, "original", first_error)
    logger.warning("Data guide preview generation failed", exc_info=original)
    message = str(original).strip() or type(original).__name__
    return f"Failed to generate preview inputs: {message}"


def _resolve_task_runtime_prompt(task: Task) -> str:
    """Return the prompt the synthesis model actually sees at runtime when this
    task runs under its default run config — what the data-guide metaprompter
    should reason about. Falls back to `task.instruction` when there's no
    default run config, the run config can't be loaded, its properties don't
    carry a prompt_id (e.g. MCP run configs), or prompt resolution fails."""
    if not task.default_run_config_id:
        return task.instruction
    default_rc = next(
        (
            rc
            for rc in task.run_configs(readonly=True)
            if rc.id == task.default_run_config_id
        ),
        None,
    )
    if default_rc is None:
        return task.instruction
    prompt_id = getattr(default_rc.run_config_properties, "prompt_id", None)
    if not prompt_id:
        return task.instruction
    try:
        builder = prompt_builder_from_id(prompt_id, task)
        return builder.build_prompt(include_json_instructions=False)
    except Exception:
        return task.instruction


def _resolve_data_guide(task: Task, data_guide_override: str | None) -> str | None:
    """Return the data guide content to use for this call.

    Override semantics: an explicit override (even an empty string) replaces the
    task's persisted guide. `None` means "no override provided" and falls back
    to the task's current DataGuide if one is set.
    """
    if data_guide_override is not None:
        return data_guide_override if data_guide_override.strip() else None
    current = task.current_data_guide()
    if current and current.guide.strip():
        return current.guide
    return None


def _combine_guidance(
    task: Task,
    template_guidance: str | None,
    stage: Literal["topics", "inputs"],
    data_guide_override: str | None = None,
) -> str | None:
    """Combine the task Data Guide with the per-call template guidance.

    Two guidance layers, in increasing authority:

    1. **Data Guide** (lower priority) — the persisted, refined recipe for
       what realistic inputs to this task look like. Stored on the task; same
       across every batch.
    2. **Template guidance** (higher priority) — the per-stage guidance string
       from the eval template the user picked for this synth session
       (e.g. the "Toxicity" template's input-stage prompt). Same across the
       whole synth session, may differ across stages.

    The Data Guide is consumed only at the topic and input generation stages
    — never at output generation. Output behavior is owned by the task's
    system prompt + output schema, not this guide.
    """
    parts: list[str] = []
    data_guide_section = _data_guide_guidance(task, stage, data_guide_override)
    if data_guide_section:
        parts.append(data_guide_section)
    if template_guidance:
        parts.append(
            "# Template Guidance\n\n"
            "Per-stage guidance from the eval template the user picked for "
            "this synth session. Overrides the Data Guide above when in "
            "conflict.\n\n"
            f"{template_guidance}"
        )
    return "\n\n".join(parts) if parts else None


def _data_guide_guidance(
    task: Task,
    stage: Literal["topics", "inputs"],
    data_guide_override: str | None = None,
) -> str | None:
    """Render the Task Data Guide section on its own.

    Split out from `_combine_guidance` so the batch-plan flow can pass the guide
    and the prompt to the model as two separate blocks rather than one fused
    guidance string.
    """
    parts: list[str] = []
    data_guide_content = _resolve_data_guide(task, data_guide_override)
    if data_guide_content:
        stage_hint = _DATA_GUIDE_STAGE_HINTS[stage]
        parts.append(
            "# Task Data Guide\n\n"
            "A Task Data Guide is a recipe for what realistic *inputs* to "
            "this task look like. It is organized into the following "
            "top-level sections:\n\n"
            "- `# Reference Inputs` (optional, manual-flow guides only) — "
            "verbatim example inputs the user has curated.\n"
            "- `# Semantics` — what information exists in inputs and how "
            "fields relate (data patterns, value ranges, relationships, "
            "constraints, domain).\n"
            "- `# Style` — how inputs read and look (length, layout, "
            "formatting conventions, quantitative constraints).\n"
            "- `# Presentation Defaults` — overridable conventions (units, "
            "date formats, terminology, ordering).\n\n"
            "Treat Semantics and Style as hard constraints. Treat "
            "Presentation Defaults as defaults that template guidance is "
            "allowed to override. Older guides may use a different shape "
            "(`# Input Guidelines & Rules` with `<input_structural>` / "
            "`<input_semantic>` blocks) — read the content the same way "
            "regardless of shape.\n\n"
            "**Authority cascade** when sources conflict (highest wins):\n"
            "1. Guidance for this specific generation (a `# Template "
            "Guidance` block below, or the prompt you were given).\n"
            "2. The Data Guide above.\n"
            "3. Defaults you would otherwise pick.\n\n"
            "**Invariants — must always hold regardless of source:** logical "
            "relationships between fields, domain plausibility and accuracy, "
            "and truthfulness to the task's actual purpose.\n\n"
            f"{stage_hint}\n\n"
            "<task_data_guide>\n"
            f"{data_guide_content}\n"
            "</task_data_guide>"
        )
    return "\n\n".join(parts) if parts else None


def topic_path_to_string(topic_path: list[str]) -> str | None:
    if topic_path and len(topic_path) > 0:
        return ">>>>>".join(topic_path)
    return None


def topic_path_from_string(topic_path: str | None) -> list[str]:
    if topic_path:
        return topic_path.split(">>>>>")
    return []
