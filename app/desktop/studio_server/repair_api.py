from typing import Annotated

from fastapi import FastAPI, HTTPException, Path
from kiln_ai.adapters.adapter_registry import adapter_for_task, load_skills_for_task
from kiln_ai.adapters.ml_model_list import (
    default_structured_output_mode_for_model_provider,
)
from kiln_ai.adapters.model_adapters.base_adapter import AdapterConfig
from kiln_ai.adapters.repair.repair_task import RepairTaskRun
from kiln_ai.datamodel import TaskRun
from kiln_ai.datamodel.datamodel_enums import StructuredOutputMode
from kiln_ai.datamodel.prompt_id import PromptGenerators
from kiln_ai.datamodel.run_config import KilnAgentRunConfigProperties
from kiln_ai.datamodel.task_output import DataSource, DataSourceType
from kiln_ai.utils.config import Config
from kiln_server.access.eval_access import EvalAccessDep
from kiln_server.run_api import model_provider_from_string, task_and_run_from_id
from kiln_server.utils.agent_checks import (
    ALLOW_AGENT,
    CHAT,
    EvalData,
    agent_policy_require_approval,
    roles,
)
from pydantic import BaseModel, ConfigDict, Field, ValidationError


class RepairTaskApiInput(BaseModel):
    evaluator_feedback: str = Field(
        description="Feedback from an evaluator on how to repair the task run."
    )
    model_name: str | None = Field(
        default=None,
        description="Optional override for the model used to generate the repair. When omitted, the model from the original run's source properties is used.",
    )
    provider: str | None = Field(
        default=None,
        description="Optional override for the model provider used to generate the repair. Must be set together with model_name.",
    )

    # Allows use of the model_name field (usually pydantic will reserve model_*)
    model_config = ConfigDict(protected_namespaces=())


class RepairRunPost(BaseModel):
    """Request to save a repair for a task run."""

    repair_run: TaskRun = Field(description="The repaired task run.")
    evaluator_feedback: str = Field(description="The feedback that guided the repair.")


def connect_repair_api(app: FastAPI):
    @app.post(
        "/api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/generate_repair",
        summary="Generate Repair",
        tags=["Runs"],
        openapi_extra=roles(
            agent_policy_require_approval("Generate a repair using LLM?"),
            CHAT,
            eval_data=EvalData.ITEM,
        ),
    )
    async def run_repair(
        access: EvalAccessDep,
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        run_id: Annotated[
            str, Path(description="The unique identifier of the task run.")
        ],
        input: RepairTaskApiInput,
    ) -> TaskRun:
        """Invoke an AI model to generate a repaired output for a task run based on evaluator feedback. Returns the repair as a new TaskRun without persisting it."""
        task, run = task_and_run_from_id(project_id, task_id, run_id)
        access.require_item(task, run)
        repair_task = RepairTaskRun(task)
        repair_task_input = RepairTaskRun.build_repair_task_input(
            original_task=task,
            task_run=run,
            evaluator_feedback=input.evaluator_feedback,
        )

        # Build run config properties for the repair. Caller can override the model
        # via the request body; otherwise we read the original run's persisted source
        # properties. The persisted data has changed over time, so lots of error checks.
        source_properties = (
            run.output.source.properties
            if run.output.source and run.output.source.properties
            else {}
        )
        override_model_name = input.model_name
        override_provider = input.provider
        if (override_model_name is None) != (override_provider is None):
            raise HTTPException(
                status_code=422,
                detail="model_name and provider must be set together.",
            )
        try:
            if override_model_name and override_provider:
                model_name = override_model_name
                provider = model_provider_from_string(override_provider)
                # Don't reuse the original run's structured_output_mode: it may not be
                # supported on the chosen model. Re-derive from the model's defaults.
                sdm = default_structured_output_mode_for_model_provider(
                    model_name,
                    provider,
                )
            else:
                model_name = source_properties.get("model_name", None)
                provider = source_properties.get("model_provider", None)
                if (
                    not model_name
                    or not provider
                    or not isinstance(model_name, str)
                    or not isinstance(provider, str)
                ):
                    raise HTTPException(
                        status_code=422,
                        detail="Model name and provider must be specified.",
                    )
                model_name = str(model_name)
                provider = model_provider_from_string(provider)

                sdm = source_properties.get("structured_output_mode", None)
                if sdm is None or not isinstance(sdm, str):
                    sdm = default_structured_output_mode_for_model_provider(
                        model_name,
                        provider,
                    )
                else:
                    sdm = StructuredOutputMode(sdm)

            run_config_properties = KilnAgentRunConfigProperties(
                model_name=model_name,
                model_provider_name=provider,
                prompt_id=PromptGenerators.SIMPLE,
                structured_output_mode=sdm,
            )

            # Temperature/top_p from the original run still apply; the user is only
            # overriding the model, not the sampling knobs.
            temperature = source_properties.get("temperature", None)
            if temperature is not None and isinstance(temperature, float):
                run_config_properties.temperature = temperature

            top_p = source_properties.get("top_p", None)
            if top_p is not None and isinstance(top_p, float):
                run_config_properties.top_p = top_p

        except (ValidationError, ValueError) as e:
            raise HTTPException(
                status_code=422,
                detail=f"Invalid run config properties: {e}",
            )

        skills = load_skills_for_task(repair_task, run_config_properties)
        adapter = adapter_for_task(
            repair_task,
            run_config_properties=run_config_properties,
            base_adapter_config=AdapterConfig(skills=skills),
        )

        repair_run = await adapter.invoke(repair_task_input.model_dump())
        return repair_run

    @app.post(
        "/api/projects/{project_id}/tasks/{task_id}/runs/{run_id}/save_repair",
        summary="Save Repair",
        tags=["Runs"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, eval_data=EvalData.ITEM),
    )
    async def post_repair_run(
        access: EvalAccessDep,
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        run_id: Annotated[
            str, Path(description="The unique identifier of the task run.")
        ],
        input: RepairRunPost,
    ) -> TaskRun:
        """Persist a repaired output for a task run. Use after reviewing the result from Generate Repair or creating a manual repair."""
        task, run = task_and_run_from_id(project_id, task_id, run_id)
        access.require_item(task, run)

        # manually edited runs are human but the user id is not set
        source = input.repair_run.output.source
        if not source or source.type == DataSourceType.human:
            input.repair_run.output.source = DataSource(
                type=DataSourceType.human,
                properties={"created_by": Config.shared().user_id},
            )

        # Update the run object atomically, as validation will fail setting one at a time.
        updated_data = run.model_dump()
        updated_data.update(
            {
                "repair_instructions": input.evaluator_feedback,
                "repaired_output": input.repair_run.output,
            }
        )
        updated_run = TaskRun.model_validate(updated_data)
        updated_run.path = run.path

        updated_run.save_to_file()
        return updated_run
