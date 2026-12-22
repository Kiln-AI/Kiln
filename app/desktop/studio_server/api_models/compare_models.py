from kiln_server.eval_measure import ScoreChange, ScoreLevel
from pydantic import BaseModel, Field


class ComparisonCell(BaseModel):
    """One run config's result on one output score of an eval."""

    level: ScoreLevel | None = Field(
        description="The score and its likely range. Null when the run config has no scores."
    )
    percent_complete: float = Field(
        description="Share of the eval's test cases that were run, from 0 to 1. Skipped cases count as run."
    )
    n_excluded: int = Field(
        description="Number of test cases skipped, which have no score."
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
    score_type: str
    direction: str = Field(description="Which way the score improves.")
    priority: int = Field(description="The eval's priority. 0 is the highest.")
    tags: list[str] = Field(
        description="The tags of the eval's spec. Empty without a spec."
    )
    dataset_size: int = Field(description="Number of cases in the eval's test set.")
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
