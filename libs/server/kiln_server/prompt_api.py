import logging
from datetime import datetime
from typing import Annotated

from fastapi import FastAPI, HTTPException, Path
from kiln_ai.adapters.prompt_builders import (
    CustomExamplePromptBuilder,
    PromptExample,
    prompt_builder_from_id,
)
from kiln_ai.datamodel import BasePrompt, Prompt, PromptId, Task
from kiln_ai.datamodel.prompt_type import prompt_type_label
from kiln_ai.datamodel.provenance import KilnArtifactProvenance
from pydantic import BaseModel, Field, field_validator

from kiln_server.access.eval_access import EvalAccessDep
from kiln_server.custom_errors import not_found_error
from kiln_server.git_sync_decorators import config_reference_write
from kiln_server.provenance_api import validate_provenance_or_400
from kiln_server.task_api import task_from_id
from kiln_server.utils.agent_checks import (
    ALLOW_AGENT,
    CHAT,
    DENY_AGENT,
    TUNER_BUILD,
    TUNER_TRAIN,
    agent_policy_require_approval,
    roles,
)

logger = logging.getLogger(__name__)


def default_run_config_prompt(task: Task) -> str | None:
    """Resolve the prompt text from the task's default run config.

    Returns None when the task has no default run config, the config can't be found,
    it has no prompt_id (e.g. an MCP run config), or the prompt can't be resolved. In
    those cases callers should fall back to the task instruction.
    """
    if not task.default_run_config_id:
        return None

    run_config = next(
        (
            rc
            for rc in task.run_configs(readonly=True)
            if rc.id == task.default_run_config_id
        ),
        None,
    )
    if run_config is None:
        return None

    prompt_id = getattr(run_config.run_config_properties, "prompt_id", None)
    if not prompt_id:
        return None

    try:
        builder = prompt_builder_from_id(prompt_id, task)
        return builder.build_prompt(include_json_instructions=False)
    except Exception:
        # A misconfigured run config (e.g. a frozen prompt that no longer resolves)
        # should not break the builder - fall back to the task instruction.
        logger.warning(
            "Failed to resolve default run config prompt %s for task %s; "
            "falling back to task instruction.",
            prompt_id,
            task.id,
            exc_info=True,
        )
        return None


def editable_prompt_from_id(project_id: str, task_id: str, prompt_id: str) -> Prompt:
    """
    Only custom prompts can be updated. Automatically frozen prompts can not be edited/deleted as they are required to be static by evals and other parts of the system.
    """
    parent_task = task_from_id(project_id, task_id)
    if not prompt_id.startswith("id::"):
        raise HTTPException(
            status_code=400,
            detail=(
                f"Prompt {prompt_id} can't be edited or deleted. Only custom prompts, "
                "whose IDs start with id::, can be. Prompt generators are built in, "
                "and frozen prompts are fixed because evals depend on them."
            ),
        )
    id = prompt_id[4:]
    prompt = next((p for p in parent_task.prompts() if p.id == id), None)
    if not prompt:
        raise not_found_error("Prompt", prompt_id, "task's prompts")
    return prompt


# This is a wrapper around the Prompt datamodel that adds an id field which represents the PromptID and not the data model ID.
class ApiPrompt(BasePrompt):
    """A prompt with its PromptId and metadata."""

    id: PromptId = Field(description="The prompt ID used to reference this prompt.")
    type: str = Field(
        description="The type label for this prompt (e.g. 'Custom', 'Fine-Tune', 'Frozen', 'Few-Shot')."
    )
    created_at: datetime | None = Field(
        default=None, description="When the prompt was created."
    )
    created_by: str | None = Field(
        default=None, description="The user who created the prompt."
    )
    provenance: KilnArtifactProvenance | None = Field(
        default=None,
        description="Why this prompt exists and what it was derived from, if recorded.",
    )


def api_prompt_from_prompt(prompt: Prompt) -> ApiPrompt:
    """Build an ApiPrompt response from a stored Prompt.

    Passes `provenance` as the already-validated instance (never a dict) so a
    forward/back-compat provenance loaded from disk (unknown origin, over-length
    notes) is not re-validated in create mode on read — it round-trips as-is.
    """
    api_prompt_id = f"id::{prompt.id}"
    return ApiPrompt(
        id=api_prompt_id,
        type=prompt_type_label(api_prompt_id, prompt.generator_id),
        provenance=prompt.provenance,
        **prompt.model_dump(exclude={"id", "provenance"}),
    )


class PromptCreateRequest(BaseModel):
    """Request to create a new prompt."""

    generator_id: str | None = Field(
        default=None, description="The generator ID if this prompt was auto-generated."
    )
    name: str = Field(description="The name of the prompt.")
    description: str | None = Field(
        default=None, description="A description of the prompt."
    )
    prompt: str = Field(description="The prompt text.")
    chain_of_thought_instructions: str | None = Field(
        default=None,
        description="Chain of thought instructions to include in the prompt.",
    )
    provenance: KilnArtifactProvenance | None = Field(
        default=None,
        description=(
            "Provenance: why this prompt exists and what it was derived from. "
            "derived_from_ids accepts a saved prompt's id with or without the "
            "'id::' prefix; it is stored without the prefix."
        ),
    )

    @field_validator("provenance")
    @classmethod
    def _store_raw_prompt_ids(
        cls, provenance: KilnArtifactProvenance | None
    ) -> KilnArtifactProvenance | None:
        if provenance is None or not provenance.derived_from_ids:
            return provenance
        return KilnArtifactProvenance.model_validate(
            {
                **provenance.model_dump(),
                "derived_from_ids": [
                    pid.removeprefix("id::")
                    for pid in provenance.derived_from_ids
                    if pid is not None
                ],
            }
        )


class PromptGenerator(BaseModel):
    """A built-in prompt generator that can construct prompts from a task."""

    id: str = Field(description="The unique identifier of the generator.")
    short_description: str = Field(description="A brief description of the generator.")
    description: str = Field(description="A detailed description of the generator.")
    name: str = Field(description="The display name of the generator.")
    chain_of_thought: bool = Field(
        description="Whether the generator includes chain of thought instructions."
    )


class PromptResponse(BaseModel):
    """The available prompt generators and saved prompts for a task."""

    generators: list[PromptGenerator] = Field(
        description="The available prompt generators."
    )
    prompts: list[ApiPrompt] = Field(description="The saved prompts for the task.")


class PromptUpdateRequest(BaseModel):
    """Request to update a prompt."""

    name: str = Field(description="The updated name.")
    description: str | None = Field(
        default=None, description="The updated description."
    )


class FewShotExample(BaseModel):
    """An input/output example for few-shot prompting."""

    input: str = Field(description="The example input.")
    output: str = Field(description="The example output.")


class BuildPromptRequest(BaseModel):
    """Request to build a prompt from examples."""

    examples: list[FewShotExample] = Field(
        default=[], description="Few-shot examples to include in the prompt."
    )


class BuildPromptResponse(BaseModel):
    """Response containing a fully constructed prompt with examples."""

    prompt: str = Field(description="The generated prompt text.")


def connect_prompt_api(app: FastAPI):
    @app.post(
        "/api/projects/{project_id}/tasks/{task_id}/prompts",
        summary="Create Prompt",
        tags=["Prompts"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_BUILD),
    )
    @config_reference_write
    async def create_prompt(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        prompt_data: PromptCreateRequest,
    ) -> ApiPrompt:
        """Save a custom prompt for the task. Its ID, id::<prompt_id>, can be used in
        run configs."""
        parent_task = task_from_id(project_id, task_id)
        prompt = Prompt(
            parent=parent_task,
            generator_id=prompt_data.generator_id,
            name=prompt_data.name,
            description=prompt_data.description,
            prompt=prompt_data.prompt,
            chain_of_thought_instructions=prompt_data.chain_of_thought_instructions,
            provenance=prompt_data.provenance,
        )
        validate_provenance_or_400(
            prompt.provenance,
            prompt.id,
            Prompt,
            parent_task.path,
        )
        prompt.save_to_file()
        return api_prompt_from_prompt(prompt)

    @app.get(
        "/api/projects/{project_id}/tasks/{task_id}/prompts",
        summary="List Prompts",
        tags=["Prompts"],
        openapi_extra=roles(ALLOW_AGENT, CHAT, TUNER_TRAIN),
    )
    def get_prompts(
        access: EvalAccessDep,
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
    ) -> PromptResponse:
        """List the task's prompts and prompt generators, with the ID to use for each.

        Includes saved prompts and the prompts of fine-tunes and run configs."""
        parent_task = task_from_id(project_id, task_id)

        prompts: list[ApiPrompt] = []
        for prompt in parent_task.prompts():
            if access.stored_prompt_visible(parent_task, prompt, frozen=False):
                prompts.append(api_prompt_from_prompt(prompt))

        # Add any task run config prompts to the list
        task_run_configs = parent_task.run_configs()
        for task_run_config in task_run_configs:
            if task_run_config.prompt and access.stored_prompt_visible(
                parent_task, task_run_config.prompt, frozen=True
            ):
                prompt_id = (
                    f"task_run_config::{project_id}::{task_id}::{task_run_config.id}"
                )
                properties = task_run_config.prompt.model_dump(exclude={"id"})
                prompts.append(
                    ApiPrompt(
                        id=prompt_id,
                        type=prompt_type_label(
                            prompt_id, task_run_config.prompt.generator_id
                        ),
                        created_at=task_run_config.created_at,
                        **properties,
                    )
                )

        return PromptResponse(
            generators=prompt_generators,
            prompts=prompts,
        )

    @app.patch(
        "/api/projects/{project_id}/tasks/{task_id}/prompts/{prompt_id}",
        summary="Update Prompt",
        tags=["Prompts"],
        openapi_extra=roles(
            agent_policy_require_approval(
                "Allow agent to edit prompt? Ensure you backup your project before allowing agentic edits."
            ),
            CHAT,
        ),
    )
    @config_reference_write
    async def update_prompt(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        prompt_id: Annotated[
            str, Path(description="The unique identifier of the prompt.")
        ],
        prompt_data: PromptUpdateRequest,
    ) -> ApiPrompt:
        """Change a custom prompt's name or description. Its text can't change: save a
        new prompt."""
        prompt = editable_prompt_from_id(project_id, task_id, prompt_id)
        prompt.name = prompt_data.name
        prompt.description = prompt_data.description
        prompt.save_to_file()
        return api_prompt_from_prompt(prompt)

    @app.delete(
        "/api/projects/{project_id}/tasks/{task_id}/prompts/{prompt_id}",
        summary="Delete Prompt",
        tags=["Prompts"],
        openapi_extra=roles(DENY_AGENT, CHAT),
    )
    @config_reference_write
    async def delete_prompt(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        prompt_id: Annotated[
            str, Path(description="The unique identifier of the prompt.")
        ],
    ) -> None:
        """Delete a custom prompt."""
        prompt = editable_prompt_from_id(project_id, task_id, prompt_id)
        prompt.delete()

    @app.post(
        "/api/projects/{project_id}/tasks/{task_id}/build_prompt_with_examples",
        summary="Build Prompt With Examples",
        tags=["Prompts"],
        openapi_extra=roles(ALLOW_AGENT, CHAT),
    )
    async def build_prompt_with_examples(
        project_id: Annotated[
            str, Path(description="The unique identifier of the project.")
        ],
        task_id: Annotated[
            str,
            Path(description="The unique identifier of the task within the project."),
        ],
        request: BuildPromptRequest,
    ) -> BuildPromptResponse:
        """Build a prompt with the task's prompt, requirements, and optional custom examples.

        Uses the same formatting as the FewShotPromptBuilder but with user-provided examples.
        When the task has a default run config, that run config's prompt is used as the base
        (so synthetic data reflects the production prompt) instead of the task instruction.
        """
        task = task_from_id(project_id, task_id)
        examples = [
            PromptExample(input=e.input, output=e.output) for e in request.examples
        ]
        base_prompt_override = default_run_config_prompt(task)
        builder = CustomExamplePromptBuilder(
            task, examples, base_prompt_override=base_prompt_override
        )
        prompt = builder.build_prompt(include_json_instructions=False)
        return BuildPromptResponse(prompt=prompt)


# User friendly descriptions of the prompt generators
prompt_generators = [
    PromptGenerator(
        id="simple_prompt_builder",
        name="Basic (Zero Shot)",
        short_description="Just the prompt, no examples.",
        description="A basic prompt generator. It will include the instructions from your task definition. It won't include any examples from your runs (zero-shot).",
        chain_of_thought=False,
    ),
    PromptGenerator(
        id="few_shot_prompt_builder",
        name="Few-Shot",
        short_description="Includes up to 4 examples.",
        description="A multi-shot prompt generator that includes up to 4 examples from your dataset (few-shot). It also includes the instructions and requirements from your task definition.",
        chain_of_thought=False,
    ),
    PromptGenerator(
        id="multi_shot_prompt_builder",
        name="Many-Shot",
        short_description="Includes up to 25 examples.",
        description="A multi-shot prompt generator that includes up to 25 examples from your dataset (many-shot). It also includes the instructions and requirements from your task definition.",
        chain_of_thought=False,
    ),
    PromptGenerator(
        id="repairs_prompt_builder",
        name="Repair Multi-Shot",
        short_description="With examples of human repairs.",
        description="A multi-shot prompt that will include up to 25 examples from your dataset. This prompt will use repaired examples to show 1) the generated content which had issues, 2) the human feedback about what was incorrect, 3) the corrected and approved content. This gives the LLM examples of common errors to avoid. It also includes the instructions and requirements from your task definition.",
        chain_of_thought=False,
    ),
    PromptGenerator(
        id="simple_chain_of_thought_prompt_builder",
        name="Chain of Thought",
        short_description="Give the LLM time to 'think'.",
        description="A chain of thought prompt generator that gives the LLM time to 'think' before replying. It will use the thinking_instruction from your task definition if it exists, or a standard 'step by step' instruction. The result will only include the final answer, not the 'thinking' tokens. The 'thinking' tokens will be available in the data model. It also includes the instructions and requirements from your task definition.",
        chain_of_thought=True,
    ),
    PromptGenerator(
        id="few_shot_chain_of_thought_prompt_builder",
        name="Chain of Thought + Few Shot",
        short_description="Combines CoT and few-shot.",
        description="Combines our 'Chain of Thought' generator with our 'Few-Shot' generator, for both the thinking and the few shot examples.",
        chain_of_thought=True,
    ),
    PromptGenerator(
        id="multi_shot_chain_of_thought_prompt_builder",
        name="Chain of Thought + Many Shot",
        short_description="Combines CoT and many-shot.",
        description="Combines our 'Chain of Thought' generator with our 'Many-Shot' generator, for both the thinking and the many shot examples.",
        chain_of_thought=True,
    ),
]
