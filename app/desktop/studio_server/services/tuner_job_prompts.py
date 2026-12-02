"""Apply the tuner's frozen training assignment to stored-example prompt generators."""

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from kiln_ai.adapters.prompt_builders import (
    BasePromptBuilder,
    FineTunePromptBuilder,
    MultiShotPromptBuilder,
    PromptAccessError,
    SavedPromptBuilder,
    TaskRunConfigPromptBuilder,
    prompt_builder_from_id,
)
from kiln_ai.datamodel import Project, PromptGenerators, Task, TaskRun

from kiln_harness_tuner.gateway.ops import ROLE_OPS
from kiln_harness_tuner.gateway.trainset import TrainSet, compute
from kiln_harness_tuner.job_connection import JobRegistration

DATASET_PROMPTS = frozenset(
    {
        PromptGenerators.FEW_SHOT,
        PromptGenerators.MULTI_SHOT,
        PromptGenerators.REPAIRS,
        PromptGenerators.FEW_SHOT_CHAIN_OF_THOUGHT,
        PromptGenerators.MULTI_SHOT_CHAIN_OF_THOUGHT,
    }
)


@dataclass(frozen=True)
class JobPromptExamples:
    registration: JobRegistration
    frozen: TrainSet
    observed: set[tuple[str, str]] = field(default_factory=set, compare=False)

    def allowed_runs(self, task: Task) -> list[TaskRun]:
        reg = self.registration
        if task.id != reg.task_id or "get_train_expected" not in ROLE_OPS[reg.job]:
            raise PromptAccessError(
                "Dataset examples are outside this job's assignment."
            )
        try:
            project = task.parent_project()
            if (
                project is None
                or project.id != reg.project_id
                or project.path is None
                or project.path.resolve().parent != reg.project_path
            ):
                raise PromptAccessError("The task is outside the job project.")
            current = compute(reg.project_path, reg.task_id)
            eligible = self.frozen.task_runs & current.task_runs
            if reg.scope.evals is not None:
                eligible = eligible.intersection(
                    item
                    for evaluation in reg.scope.evals
                    for item in self.frozen.per_eval.get(evaluation, frozenset())
                    & current.per_eval.get(evaluation, frozenset())
                )
            if reg.scope.items is not None:
                eligible = eligible.intersection(reg.scope.items)
            return [
                run
                for run in task.runs(readonly=True)
                if run.id in eligible
                and run.eval_source is None
                and not current.heldout_tags.intersection(run.tags)
            ]
        except Exception:
            # Pydantic validation failures can contain a held-out record's text.
            raise PromptAccessError(
                "Cannot verify the training examples assigned to this job."
            ) from None

    @staticmethod
    def fingerprint(builder: BasePromptBuilder) -> str:
        value = json.dumps(
            [builder.build_base_prompt(), builder.chain_of_thought_prompt()],
            ensure_ascii=False,
        )
        return hashlib.sha256(value.encode("utf-8")).hexdigest()

    def require_recorded(self, evidence: list[tuple[str, str]]) -> None:
        if not evidence:
            return
        task = self.task()
        for generator, fingerprint in evidence:
            if (
                generator not in DATASET_PROMPTS
                or self.fingerprint(prompt_builder_from_id(generator, task))
                != fingerprint
            ):
                raise PromptAccessError(
                    "The subject used examples outside this job's current assignment."
                )

    def constrain_prompt(
        self, prompt_id: str, builder: BasePromptBuilder, *, for_subject: bool
    ) -> None:
        task = builder.task
        if isinstance(builder, MultiShotPromptBuilder):
            builder.example_runs = self.allowed_runs(task)
            if for_subject:
                self.observed.add((prompt_id, self.fingerprint(builder)))
            return
        if isinstance(builder, FineTunePromptBuilder):
            raise PromptAccessError(
                "The original examples in this fine-tune prompt cannot be verified."
            )
        if isinstance(builder, SavedPromptBuilder):
            prompt = builder.prompt_model
        elif isinstance(builder, TaskRunConfigPromptBuilder):
            prompt = builder.frozen_prompt
        else:
            return
        if isinstance(builder, TaskRunConfigPromptBuilder) and not prompt.generator_id:
            if not self.matches_simple(
                task, prompt.prompt, prompt.chain_of_thought_instructions
            ):
                raise PromptAccessError(
                    "The source of this frozen prompt cannot be verified."
                )
        if (prompt.generator_id or "").startswith("fine_tune_prompt::"):
            raise PromptAccessError(
                "The source of this frozen fine-tune prompt cannot be verified."
            )
        if prompt.generator_id in DATASET_PROMPTS and not self.matches(
            prompt_builder_from_id(prompt.generator_id, task, for_subject=for_subject),
            prompt.prompt,
            prompt.chain_of_thought_instructions,
        ):
            raise PromptAccessError(
                "This frozen prompt contains examples outside the job assignment."
            )

    @staticmethod
    def matches(
        builder: BasePromptBuilder, text: str | None, thinking: str | None
    ) -> bool:
        return (
            builder.build_base_prompt() == text
            and builder.chain_of_thought_prompt() == thinking
        )

    def matches_simple(
        self, task: Task, text: str | None, thinking: str | None
    ) -> bool:
        generator = (
            PromptGenerators.SIMPLE
            if thinking is None
            else PromptGenerators.SIMPLE_CHAIN_OF_THOUGHT
        )
        return self.matches(prompt_builder_from_id(generator, task), text, thinking)

    def require_historical_prompt(self, prompt_id: str) -> None:
        if prompt_id in DATASET_PROMPTS or prompt_id.startswith("fine_tune_prompt::"):
            raise PromptAccessError(
                "The original examples in this subject result cannot be verified."
            )
        if not prompt_id.startswith(("id::", "task_run_config::")):
            return
        task = self.task()
        prompt_builder_from_id(prompt_id, task)

    def task(self) -> Task:
        project = Project.load_from_file(
            self.registration.project_path / "project.kiln", readonly=True
        )
        task = Task.from_id_and_parent_path(
            self.registration.task_id, project.path, readonly=True
        )
        if project.id != self.registration.project_id or task is None:
            raise PromptAccessError("The prompt task is outside the job assignment.")
        return task

    def filter_stored(
        self, rows: list[dict[str, Any]], task_id: str, *, configs: bool
    ) -> None:
        """Keep metadata visible when the original frozen examples cannot be verified."""
        checked: dict[str, tuple[str, str | None] | None] = {}
        for row in rows:
            generator = row.get("generator_id")
            if generator is None and (
                configs or str(row.get("id")).startswith("task_run_config::")
            ):
                try:
                    safe = task_id == self.registration.task_id and self.matches_simple(
                        self.task(),
                        row.get("prompt"),
                        row.get("chain_of_thought_instructions"),
                    )
                except Exception:
                    safe = False
                if not safe:
                    row["prompt"] = None
                    row["chain_of_thought_instructions"] = None
                continue
            if isinstance(generator, str) and generator.startswith(
                "fine_tune_prompt::"
            ):
                row["prompt"] = None
                row["chain_of_thought_instructions"] = None
                continue
            if generator not in DATASET_PROMPTS:
                continue
            if generator not in checked:
                checked[generator] = None
                if task_id == self.registration.task_id:
                    try:
                        builder = prompt_builder_from_id(generator, self.task())
                        checked[generator] = (
                            builder.build_base_prompt(),
                            builder.chain_of_thought_prompt(),
                        )
                    except Exception:
                        pass
            if checked[generator] != (
                row.get("prompt"),
                row.get("chain_of_thought_instructions"),
            ):
                row["prompt"] = None
                row["chain_of_thought_instructions"] = None
