from dataclasses import dataclass

from kiln_ai.datamodel.eval import EvalRunFields
from kiln_server.eval_measure import ScoreComparison, TrainFacts, ValFacts
from pydantic import BaseModel, Field
from typing_extensions import TypeAliasType

EvalRun = TypeAliasType("EvalRun", EvalRunFields)


@dataclass(frozen=True)
class EvalDetectabilityRow(TrainFacts):
    eval_id: str
    eval_name: str
    eval_config_id: str
    score_key: str
    score_type: str
    direction: str
    val: ValFacts


class EvalDetectability(BaseModel):
    rows: list[EvalDetectabilityRow] = Field(
        description="Train evidence and validation estimates for each comparable score."
    )


class PairedComparison(BaseModel):
    rows: list[ScoreComparison] = Field(
        description="Aggregate measurements for each comparable score, in eval definition order."
    )
    n_baseline_items: int = Field(
        description="Distinct baseline items with stored, unskipped results on the requested split."
    )
    n_candidate_items: int = Field(
        description="Distinct candidate items with stored, unskipped results on the requested split."
    )
