from datetime import datetime
from typing import Any

from kiln_ai.datamodel import TaskRun
from kiln_ai.datamodel.eval import EvalRun
from kiln_ai.datamodel.usage import Usage
from kiln_ai.utils.open_ai_types import serialize_trace
from pydantic import BaseModel, Field

from app.desktop.studio_server.api_models.eval_measurement_models import (
    EvalRun as PublicEvalRun,
)


def _split_judge_trace(eval_run: EvalRun) -> dict[str, Any]:
    """`eval_run` with its judge_trace dropped, and whether it had a non-empty one."""
    return {
        "eval_run": eval_run.model_copy(update={"judge_trace": None}),
        "has_judge_trace": eval_run.judge_trace_length > 0,
    }


class EvalRunWithTrace(BaseModel):
    """An eval's scores for one item, plus the trace those scores were computed over.

    Where the trace lives depends on the record: on a TaskRun named by `scored_run_id`,
    inline on the EvalRun for records written before the trace/score split, or nowhere at
    all for a run that was skipped before anything was generated. This resolves whichever
    applies - falling back to the dataset item for the input whenever the record
    itself has none - so callers see one shape regardless of which it is.
    """

    eval_run: PublicEvalRun = Field(
        description="The score record itself, without its judge_trace, which can be "
        "large. Fetch it from the eval run's judge_trace endpoint when has_judge_trace "
        "is true."
    )
    subject_evidence_withheld: bool = Field(
        default=False,
        description="Whether subject evidence was withheld from this response. The scores and skip status reflect the stored outcome.",
    )
    has_judge_trace: bool = Field(
        description="Whether the score record saved a non-empty judge_trace."
    )
    input: str | None = Field(
        description="The input the task was run on. From the scored TaskRun, from the "
        "EvalRun itself for legacy records, or from the dataset item whenever neither "
        "of those has it (pre-generation skips, and pointer records whose trace is "
        "missing)."
    )
    output: str | None = Field(
        description="What the task produced. Always the original output, never a "
        "repaired one: a repair can happen after scoring, so it is not what was scored. "
        "None when nothing was generated, or when the scored TaskRun is missing."
    )
    task_run_trace: str | None = Field(
        description="The JSON formatted trace of the task run that produced the output, "
        "if it recorded one."
    )
    task_run_created_at: datetime | None = Field(
        default=None,
        description="When the scored TaskRun was generated. A new judgment can reuse an older TaskRun.",
    )
    task_run_usage: Usage | None = Field(
        description="The usage of the task run that produced the output. Not the "
        "judge's own usage, which is on the EvalRun as eval_usage."
    )

    @classmethod
    def from_own_fields(cls, eval_run: EvalRun) -> "EvalRunWithTrace":
        """A record with no `scored_run_id`, which has only its own fields to offer.

        Two kinds land here: legacy inline records, which carry a full copy of the trace,
        and pre-generation skips, which carry none of it - nothing was generated, so
        there is nothing to point at and nothing to copy. The latter get their input from
        the dataset item afterwards.
        """
        return cls(
            **_split_judge_trace(eval_run),
            input=eval_run.input,
            output=eval_run.output,
            task_run_trace=eval_run.task_run_trace,
            task_run_usage=eval_run.task_run_usage,
        )

    @classmethod
    def from_scored_run(
        cls, eval_run: EvalRun, trace: TaskRun | None
    ) -> "EvalRunWithTrace":
        """A record that points at its trace, with `trace` None if it no longer exists.

        A dangling pointer degrades to nulls rather than raising: the score still renders
        and still aggregates, only the drill-through is unavailable.
        """
        return cls(
            **_split_judge_trace(eval_run),
            input=trace.input if trace is not None else None,
            # Never repaired_output: a repair can happen after scoring, so it is not
            # what the score was computed over.
            output=trace.output.output if trace is not None else None,
            task_run_trace=serialize_trace(trace.trace)
            if trace is not None and trace.trace
            else None,
            # Raw per-record usage, not the summary's blended figure: it omits
            # synthetic_user_usage. No UI renders it today; a surface that
            # reports cost should use the summary's blend, not this field.
            task_run_usage=trace.usage if trace is not None else None,
            task_run_created_at=trace.created_at if trace is not None else None,
        )
