from kiln_ai.datamodel.score_target import ScoreTarget, ScoreTargetType
from pydantic import BaseModel, Field


class EvalScoreTarget(BaseModel):
    """The lowest value of a score that counts as good enough."""

    type: ScoreTargetType = Field(
        description="What the target is on: the score's pass rate ('min_pass_rate') or its mean ('min_mean_score')."
    )
    value: float = Field(
        description="A share of the scored items, up to 1, for 'min_pass_rate'. A star rating, up to 5, for 'min_mean_score'."
    )

    @classmethod
    def from_target(cls, target: ScoreTarget | None) -> "EvalScoreTarget | None":
        return cls(**target) if target is not None else None
