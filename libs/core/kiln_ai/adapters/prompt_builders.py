from __future__ import annotations

from abc import ABCMeta, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING, Iterable, Protocol, runtime_checkable

from kiln_ai.datamodel import PromptGenerators, PromptId, Task, TaskRun
from kiln_ai.tools.retrieval_guard import (
    RagSearchGuard,
    RagSearchGuardFactory,
    rag_search_guard,
)
from kiln_ai.utils.exhaustive_error import raise_exhaustive_enum_error

if TYPE_CHECKING:
    from kiln_ai.datamodel.skill import Skill


@dataclass
class PromptExample:
    """A simple input/output example for use in prompt building."""

    input: str
    output: str


def build_skills_prompt_section(skills: list[Skill] | None) -> str | None:
    """Build a system prompt section listing available skills.

    This is a standalone function so both the inference adapter and the
    fine-tune pipeline can include the same skills instructions in the
    system prompt.
    """
    if not skills:
        return None

    skill_lines = "\n".join(f"- `{s.name}`\n  {s.description}" for s in skills)

    return (
        "# Skills\n\n"
        "When a Skill is relevant, load it with `skill(name)` and follow its instructions.\n"
        "Load additional Skill resources only if needed with `skill(name, resource)`.\n"
        "## Available Skills\n\n"
        f"{skill_lines}"
    )


class BasePromptBuilder(metaclass=ABCMeta):
    """Base class for building prompts from tasks.

    Provides the core interface and basic functionality for prompt builders.
    """

    def __init__(self, task: Task):
        """Initialize the prompt builder with a task.

        Args:
            task (Task): The task containing instructions and requirements.
        """
        self.task = task

    def prompt_id(self) -> str | None:
        """Returns the ID of the prompt, scoped to this builder.

        Returns:
            str | None: The ID of the prompt, or None if not set.
        """
        return None

    def build_prompt(
        self,
        include_json_instructions: bool,
        skills: list[Skill] | None = None,
    ) -> str:
        """Build and return the complete prompt string.

        Args:
            include_json_instructions: Whether to include JSON schema formatting instructions.
            skills: Optional list of skills to include in the prompt. When provided,
                a skills instruction section is appended so the model knows which
                skills are available.

        Returns:
            str: The constructed prompt.
        """
        prompt = self.build_base_prompt()

        if include_json_instructions and self.task.output_schema():
            prompt = (
                prompt
                + f"\n\n# Format Instructions\n\nReturn a JSON object conforming to the following schema:\n```\n{self.task.output_schema()}\n```"
            )

        skills_section = build_skills_prompt_section(skills)
        if skills_section:
            prompt = prompt + "\n\n" + skills_section

        return prompt

    @abstractmethod
    def build_base_prompt(self) -> str:
        """Build and return the complete prompt string.

        Returns:
            str: The constructed prompt.
        """
        pass

    def chain_of_thought_prompt(self) -> str | None:
        """Build and return the chain of thought prompt string.

        Returns:
            str: The constructed chain of thought prompt.
        """
        return None

    def build_prompt_for_ui(self, skills: list[Skill] | None = None) -> str:
        """Build a prompt for the UI. It includes additional instructions (like chain of thought), even if they are passed to the model in stages.

        Designed for end-user consumption, not for model consumption.

        Args:
            skills: Optional list of skills to include in the prompt display.

        Returns:
            str: The constructed prompt string.
        """
        base_prompt = self.build_prompt(include_json_instructions=False, skills=skills)
        cot_prompt = self.chain_of_thought_prompt()
        if cot_prompt:
            base_prompt += "\n\n# Thinking Instructions\n\n" + cot_prompt
        return base_prompt


class SimplePromptBuilder(BasePromptBuilder):
    """A basic prompt builder that combines task instruction with requirements."""

    def build_base_prompt(self) -> str:
        """Build a simple prompt with instruction and requirements.

        Returns:
            str: The constructed prompt string.
        """
        base_prompt = self.task.instruction

        if len(self.task.requirements) > 0:
            base_prompt += (
                "\n\nYour response should respect the following requirements:\n"
            )
            # iterate requirements, formatting them in numbered list like 1) task.instruction\n2)...
            for i, requirement in enumerate(self.task.requirements):
                base_prompt += f"{i + 1}) {requirement.instruction}\n"

        return base_prompt


class MultiShotPromptBuilder(BasePromptBuilder):
    """A prompt builder that includes multiple examples in the prompt."""

    example_runs: list[TaskRun] | None = None

    @classmethod
    def example_count(cls) -> int:
        """Get the maximum number of examples to include in the prompt.

        Returns:
            int: The maximum number of examples (default 25).
        """
        return 25

    def build_instruction_and_requirements(self) -> str:
        """Build the instruction and requirements section of the prompt.

        Returns:
            str: The instruction and requirements sections.
        """
        base_prompt = f"# Instruction\n\n{self.task.instruction}\n\n"

        if len(self.task.requirements) > 0:
            base_prompt += "# Requirements\n\nYour response should respect the following requirements:\n"
            for i, requirement in enumerate(self.task.requirements):
                base_prompt += f"{i + 1}) {requirement.instruction}\n"
            base_prompt += "\n"

        return base_prompt

    def build_base_prompt(self) -> str:
        """Build a prompt with instruction, requirements, and multiple examples.

        Returns:
            str: The constructed prompt string with examples.
        """
        base_prompt = self.build_instruction_and_requirements()

        valid_examples = self.collect_examples()

        if len(valid_examples) == 0:
            return base_prompt

        base_prompt += "# Example Outputs\n\n"
        for i, example in enumerate(valid_examples):
            base_prompt += self.prompt_section_for_example(i, example)

        return base_prompt

    def prompt_section_for_example(self, index: int, example: TaskRun) -> str:
        # Prefer repaired output if it exists, otherwise use the regular output
        output = example.repaired_output or example.output
        return f"## Example {index + 1}\n\nInput: {example.input}\nOutput: {output.output}\n\n"

    def collect_examples(self) -> list[TaskRun]:
        valid_examples: list[TaskRun] = []
        runs = (
            self.task.runs(readonly=True)
            if self.example_runs is None
            else self.example_runs
        )

        # first pass, we look for repaired outputs. These are the best examples.
        for run in runs:
            if len(valid_examples) >= self.__class__.example_count():
                break
            if run.repaired_output is not None:
                valid_examples.append(run)

        # second pass, we look for high quality outputs (rating based)
        # Minimum is "high_quality" (4 star in star rating scale), then sort by rating
        # exclude repaired outputs as they were used above
        runs_with_rating = [
            run
            for run in runs
            if run.output.rating is not None
            and run.output.rating.value is not None
            and run.output.rating.is_high_quality()
            and run.repaired_output is None
        ]
        runs_with_rating.sort(
            key=lambda x: (x.output.rating and x.output.rating.value) or 0, reverse=True
        )
        for run in runs_with_rating:
            if len(valid_examples) >= self.__class__.example_count():
                break
            valid_examples.append(run)
        return valid_examples


class FewShotPromptBuilder(MultiShotPromptBuilder):
    """A prompt builder that includes a small number of examples in the prompt."""

    @classmethod
    def example_count(cls) -> int:
        """Get the maximum number of examples to include in the prompt.

        Returns:
            int: The maximum number of examples (4).
        """
        return 4


class CustomExamplePromptBuilder(FewShotPromptBuilder):
    """A prompt builder that uses custom examples instead of collecting from the dataset.

    The base prompt is normally built from the task's instruction and requirements. A
    base_prompt_override can be supplied (e.g. the task's default run config prompt) to
    use the real production prompt as the base instead, with the custom examples appended.
    """

    def __init__(
        self,
        task: Task,
        examples: list[PromptExample] | None = None,
        base_prompt_override: str | None = None,
    ):
        super().__init__(task)
        self._custom_examples = examples or []
        self._base_prompt_override = base_prompt_override

    def collect_examples(self) -> list[TaskRun]:
        """Override to return an empty list - we handle examples separately."""
        return []

    def build_base_prompt(self) -> str:
        """Build a prompt with instruction (or override), requirements, and custom examples."""
        if self._base_prompt_override is not None:
            base_prompt = self._base_prompt_override
        else:
            base_prompt = self.build_instruction_and_requirements()

        if self._custom_examples:
            if not base_prompt.endswith("\n\n"):
                base_prompt = base_prompt.rstrip("\n") + "\n\n"
            base_prompt += "# Example Outputs\n\n"
            for i, example in enumerate(self._custom_examples):
                base_prompt += f"## Example {i + 1}\n\nInput: {example.input}\nOutput: {example.output}\n\n"

        return base_prompt


class RepairsPromptBuilder(MultiShotPromptBuilder):
    """A prompt builder that includes multiple examples in the prompt, including repaired instructions describing what was wrong, and how it was fixed."""

    def prompt_section_for_example(self, index: int, example: TaskRun) -> str:
        if (
            not example.repaired_output
            or not example.repair_instructions
            or not example.repaired_output.output
        ):
            return super().prompt_section_for_example(index, example)

        prompt_section = f"## Example {index + 1}\n\nInput: {example.input}\n\n"
        prompt_section += (
            f"Initial Output Which Was Insufficient: {example.output.output}\n\n"
        )
        prompt_section += f"Instructions On How to Improve the Initial Output: {example.repair_instructions}\n\n"
        prompt_section += (
            f"Repaired Output Which is Sufficient: {example.repaired_output.output}\n\n"
        )
        return prompt_section


def chain_of_thought_prompt(task: Task) -> str:
    """Standard implementation to build and return the chain of thought prompt string.

    Returns:
        str: The constructed chain of thought prompt.
    """

    cot_instruction = task.thinking_instruction
    if not cot_instruction:
        cot_instruction = "Think step by step, explaining your reasoning."

    return cot_instruction


class SimpleChainOfThoughtPromptBuilder(SimplePromptBuilder):
    """A prompt builder that includes a chain of thought prompt on top of the simple prompt."""

    def chain_of_thought_prompt(self) -> str | None:
        return chain_of_thought_prompt(self.task)


class FewShotChainOfThoughtPromptBuilder(FewShotPromptBuilder):
    """A prompt builder that includes a chain of thought prompt on top of the few shot prompt."""

    def chain_of_thought_prompt(self) -> str | None:
        return chain_of_thought_prompt(self.task)


class MultiShotChainOfThoughtPromptBuilder(MultiShotPromptBuilder):
    """A prompt builder that includes a chain of thought prompt on top of the multi shot prompt."""

    def chain_of_thought_prompt(self) -> str | None:
        return chain_of_thought_prompt(self.task)


class SavedPromptBuilder(BasePromptBuilder):
    """A prompt builder that looks up a static prompt."""

    def __init__(self, task: Task, prompt_id: str):
        super().__init__(task)
        prompt_model = next(
            (
                prompt
                for prompt in task.prompts(readonly=True)
                if prompt.id == prompt_id
            ),
            None,
        )
        if not prompt_model:
            raise ValueError(f"Prompt ID not found: {prompt_id}")
        self.prompt_model = prompt_model

    def prompt_id(self) -> str | None:
        return self.prompt_model.id

    def build_base_prompt(self) -> str:
        """Returns a saved prompt.

        Returns:
            str: The prompt string.
        """
        return self.prompt_model.prompt

    def chain_of_thought_prompt(self) -> str | None:
        return self.prompt_model.chain_of_thought_instructions


class TaskRunConfigPromptBuilder(BasePromptBuilder):
    """A prompt builder that looks up a static prompt in a task run config."""

    def __init__(self, task: Task, run_config_prompt_id: str):
        parts = run_config_prompt_id.split("::")
        if len(parts) != 4:
            raise ValueError(
                f"Invalid task run config prompt ID: {run_config_prompt_id}. Expected format: 'task_run_config::[project_id]::[task_id]::[run_config_id]'."
            )

        task_id = parts[2]
        if task_id != task.id:
            raise ValueError(
                f"Task run config prompt ID: {run_config_prompt_id}. Task ID mismatch. Expected: {task.id}, got: {task_id}."
            )

        run_config_id = parts[3]
        run_config = next(
            (
                run_config
                for run_config in task.run_configs(readonly=True)
                if run_config.id == run_config_id
            ),
            None,
        )
        if not run_config:
            raise ValueError(
                f"Task run config ID not found: {run_config_id} for prompt id {run_config_prompt_id}"
            )
        if run_config.prompt is None:
            raise ValueError(
                f"Task run config ID {run_config_id} does not have a stored prompt. Used as prompt id {run_config_prompt_id}"
            )

        # Load the prompt from the model
        self.frozen_prompt = run_config.prompt
        self.prompt = run_config.prompt.prompt
        self.cot_prompt = run_config.prompt.chain_of_thought_instructions
        self.id = run_config_prompt_id

        super().__init__(task)

    def prompt_id(self) -> str | None:
        return self.id

    def build_base_prompt(self) -> str:
        return self.prompt

    def chain_of_thought_prompt(self) -> str | None:
        return self.cot_prompt


class FineTunePromptBuilder(BasePromptBuilder):
    """A prompt builder that looks up a fine-tune prompt."""

    def __init__(self, task: Task, nested_fine_tune_id: str):
        super().__init__(task)

        # IDs are in project_id::task_id::fine_tune_id format
        self.full_fine_tune_id = nested_fine_tune_id
        parts = nested_fine_tune_id.split("::")
        if len(parts) != 3:
            raise ValueError(
                f"Invalid fine-tune ID format. Expected 'project_id::task_id::fine_tune_id', got: {nested_fine_tune_id}"
            )
        fine_tune_id = parts[2]

        fine_tune_model = next(
            (
                fine_tune
                for fine_tune in task.finetunes(readonly=True)
                if fine_tune.id == fine_tune_id
            ),
            None,
        )
        if not fine_tune_model:
            raise ValueError(f"Fine-tune ID not found: {fine_tune_id}")
        self.fine_tune_model = fine_tune_model

    def prompt_id(self) -> str | None:
        return self.full_fine_tune_id

    def build_base_prompt(self) -> str:
        return self.fine_tune_model.system_message

    def chain_of_thought_prompt(self) -> str | None:
        return self.fine_tune_model.thinking_instructions


class PromptAccessError(ValueError):
    """The prompt cannot be verified within the subject job's data assignment."""


@runtime_checkable
class SubjectPromptGuard(Protocol):
    def constrain_prompt(
        self, prompt_id: str, builder: BasePromptBuilder, *, for_subject: bool
    ) -> BasePromptBuilder | None: ...


class PreparedPrompt(BasePromptBuilder):
    """The checked text of one subject prompt for the lifetime of an eval job."""

    def __init__(self, builder: BasePromptBuilder):
        super().__init__(builder.task)
        self.base = builder.build_base_prompt()
        self.cot = builder.chain_of_thought_prompt()
        self.id = builder.prompt_id()

    def build_base_prompt(self) -> str:
        return self.base

    def chain_of_thought_prompt(self) -> str | None:
        return self.cot

    def prompt_id(self) -> str | None:
        return self.id


class PreparedSubjectPrompts:
    def __init__(
        self, factory: RagSearchGuardFactory, task: Task, prompt_ids: Iterable[str]
    ):
        self.factory = factory
        self.task = task
        self.prompts: dict[str, PreparedPrompt | PromptAccessError] = {}
        for prompt_id in set(prompt_ids):
            try:
                builder = prompt_builder_from_id(prompt_id, task, for_subject=True)
                self.prompts[prompt_id] = (
                    builder
                    if isinstance(builder, PreparedPrompt)
                    else PreparedPrompt(builder)
                )
            except PromptAccessError as exc:
                self.prompts[prompt_id] = PromptAccessError(str(exc))

    def __call__(self) -> RagSearchGuard:
        return self.factory()

    def lookup(self, task: Task, prompt_id: str) -> PreparedPrompt | None:
        if task is not self.task and (not task.path or task.path != self.task.path):
            return None
        prompt = self.prompts.get(prompt_id)
        if isinstance(prompt, PromptAccessError):
            raise PromptAccessError(str(prompt))
        return prompt


def prompt_builder_from_id(
    prompt_id: PromptId, task: Task, *, for_subject: bool = False
) -> BasePromptBuilder:
    """Resolve a task prompt under the subject job's data assignment, when present."""
    factory = rag_search_guard.get()
    if factory is None:
        return _prompt_builder_from_id(prompt_id, task)
    if for_subject and isinstance(factory, PreparedSubjectPrompts):
        if prepared := factory.lookup(task, prompt_id):
            return prepared
    try:
        builder = _prompt_builder_from_id(prompt_id, task)
        guard = factory()
        if isinstance(guard, SubjectPromptGuard):
            return (
                guard.constrain_prompt(prompt_id, builder, for_subject=for_subject)
                or builder
            )
        return builder
    except PromptAccessError:
        raise
    except Exception:
        # A failed stored-record load can quote protected project data.
        raise PromptAccessError("Cannot verify the prompt for this job.") from None


def _prompt_builder_from_id(prompt_id: PromptId, task: Task) -> BasePromptBuilder:
    """Convert a name used in the UI to the corresponding prompt builder class.

    Args:
        prompt_id (PromptId): The prompt ID.

    Returns:
        type[BasePromptBuilder]: The corresponding prompt builder class.

    Raises:
        ValueError: If the UI name is not recognized.
    """

    # Saved prompts are prefixed with "id::"
    if prompt_id.startswith("id::"):
        prompt_id = prompt_id[4:]
        return SavedPromptBuilder(task, prompt_id)

    # Task run config prompts are prefixed with "task_run_config::"
    # task_run_config::[project_id]::[task_id]::[run_config_id]
    if prompt_id.startswith("task_run_config::"):
        return TaskRunConfigPromptBuilder(task, prompt_id)

    # Fine-tune prompts are prefixed with "fine_tune_prompt::"
    if prompt_id.startswith("fine_tune_prompt::"):
        prompt_id = prompt_id[18:]
        return FineTunePromptBuilder(task, prompt_id)

    # Check if the prompt_id matches any enum value
    if prompt_id not in [member.value for member in PromptGenerators]:
        raise ValueError(f"Unknown prompt generator: {prompt_id}")
    typed_prompt_generator = PromptGenerators(prompt_id)

    match typed_prompt_generator:
        case PromptGenerators.SIMPLE:
            return SimplePromptBuilder(task)
        case PromptGenerators.FEW_SHOT:
            return FewShotPromptBuilder(task)
        case PromptGenerators.MULTI_SHOT:
            return MultiShotPromptBuilder(task)
        case PromptGenerators.REPAIRS:
            return RepairsPromptBuilder(task)
        case PromptGenerators.SIMPLE_CHAIN_OF_THOUGHT:
            return SimpleChainOfThoughtPromptBuilder(task)
        case PromptGenerators.FEW_SHOT_CHAIN_OF_THOUGHT:
            return FewShotChainOfThoughtPromptBuilder(task)
        case PromptGenerators.MULTI_SHOT_CHAIN_OF_THOUGHT:
            return MultiShotChainOfThoughtPromptBuilder(task)
        case _:
            # Type checking will find missing cases
            raise_exhaustive_enum_error(typed_prompt_generator)
