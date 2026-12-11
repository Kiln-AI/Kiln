from dataclasses import dataclass

from kiln_ai.datamodel.eval import Eval, ScoreDirection

from kiln_server.statistics_lib import PairedTest

BINARY_SCORE_TYPES = frozenset({"pass_fail", "pass_fail_critical"})
RATING_SCORE_TYPES = frozenset({"five_star"})


@dataclass(frozen=True)
class ScoreSpec:
    key: str
    type: str
    direction: str


def paired_test(score_type: str) -> PairedTest:
    return "mcnemar_paired" if score_type in BINARY_SCORE_TYPES else "compare_paired"


def comparable_scores(eval: Eval) -> list[ScoreSpec]:
    return [
        ScoreSpec(score.json_key(), score.type.value, score.direction.value)
        for score in eval.output_scores
        if score.direction != ScoreDirection.informational
    ]
