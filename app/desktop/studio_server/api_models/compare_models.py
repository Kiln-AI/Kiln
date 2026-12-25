from typing import Literal

from kiln_ai.datamodel.datamodel_enums import TaskOutputRatingType
from kiln_ai.datamodel.eval import EvalSplitName, ScoreDirection
from kiln_ai.datamodel.eval_splits import ItemSource
from kiln_server.eval_measure import ScoreChange, ScoreLevel
from pydantic import BaseModel, Field

from app.desktop.studio_server.api_models.score_target_models import EvalScoreTarget


class ComparisonCell(BaseModel):
    """One run config's result on one output score of an eval."""

    level: ScoreLevel | None = Field(
        description="The score and its likely range. Null when the run config has no scores."
    )
    percent_complete: float = Field(
        description="Share of the eval's test cases that are complete, from 0 to 1. A case is complete when it was skipped, or has every output score of the eval."
    )
    n_excluded: int = Field(
        description="Number of test cases skipped, which have no score."
    )
    under_target: bool | None = Field(
        description="Whether the score is below the row's target. A plain comparison, not a statistical test. Null when the row has no target, or the run config's result is incomplete or has no scores."
    )


class ComparisonRow(BaseModel):
    """One output score of one eval, for every run config compared."""

    eval_id: str
    eval_name: str
    spec_id: str | None = Field(description="The eval's spec, if it has one.")
    eval_config_id: str | None = Field(
        description="The judge the scores come from. Null when the eval has none, or has several and no default."
    )
    score_key: str = Field(description="The score's key in stored eval runs.")
    score_name: str = Field(description="The score's name to show in the UI.")
    score_type: TaskOutputRatingType
    direction: ScoreDirection = Field(description="Which way the score improves.")
    priority: int = Field(description="The eval's priority. 0 is the highest.")
    tags: list[str] = Field(
        description="The tags of the eval's spec. Empty without a spec."
    )
    dataset_size: int = Field(description="Number of cases in the eval's test set.")
    target: EvalScoreTarget | None = Field(
        description="The lowest value of the score that counts as good enough. Null when none is set, or when this version of Kiln can't read the one that is."
    )
    cells: dict[str, ComparisonCell] = Field(
        description="A result for every run config in the request, keyed by its ID."
    )
    changes: dict[str, ScoreChange] = Field(
        description="Each candidate's change from the baseline, keyed by run config ID. Leaves out a candidate when either side is incomplete or the two have no scored case in common, and all of them for an informational score."
    )


class RunConfigComparison(BaseModel):
    """Run configs side by side on every eval of a task, and what changed from the baseline."""

    baseline_run_config_id: str | None
    rows: list[ComparisonRow]


class ChangedCaseCounts(BaseModel):
    """How many cases of one of an eval's sets changed between two run configs.

    Covers one output score. A case with repeated runs counts once, by its average.
    """

    split: EvalSplitName
    dataset_size: int = Field(
        description="Number of cases in the set. 0 when the eval has no such set."
    )
    n_baseline: int = Field(
        description="Number of cases the baseline has a score for. A skipped case has none."
    )
    n_candidate: int = Field(
        description="Number of cases the candidate has a score for. A skipped case has none."
    )
    n_baseline_to_run: int = Field(
        description="Number of cases with no stored eval run for the baseline, which running the eval would add. A skipped case has one."
    )
    n_candidate_to_run: int = Field(
        description="Number of cases with no stored eval run for the candidate, which running the eval would add. A skipped case has one."
    )
    n_paired: int = Field(description="Number of cases both have a score for.")
    n_better: int
    n_worse: int
    baseline: ScoreLevel | None = Field(
        description="The baseline's score over the paired cases. Null without any."
    )
    candidate: ScoreLevel | None = Field(
        description="The candidate's score over the paired cases. Null without any."
    )


class ChangedCase(BaseModel):
    """A case whose score got better or worse from the baseline to the candidate."""

    item_source: ItemSource = Field(description="Which store the case is from.")
    item_id: str
    input: str | None = Field(
        description="The case's input, or the first user message of the candidate's conversation when the case has none. Cut to 500 characters."
    )
    baseline_score: float = Field(description="The average over repeated runs.")
    candidate_score: float = Field(description="The average over repeated runs.")
    direction: Literal["better", "worse"]
    snippet: str | None = Field(
        description="What to show about the candidate's run: the judge's reasoning, or the output when no case in the list has reasoning. Cut to 500 characters."
    )
    snippet_source: Literal["judge_reasoning", "output"] | None = Field(
        description="What the snippet is. Null without a snippet."
    )
    baseline_eval_run_id: str = Field(
        description="The baseline's eval run to show. With repeated runs, the latest pair of runs that agrees with direction."
    )
    candidate_eval_run_id: str = Field(
        description="The candidate's eval run to show, from the same pair as the baseline's."
    )
