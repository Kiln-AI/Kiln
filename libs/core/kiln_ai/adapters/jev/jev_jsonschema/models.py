"""Wire models for the System One API: TypeSafe AI's `POST /v1/systemone`, also served
by OpenRouter's `POST /api/v1/decisions` for every decision model it hosts.

Pydantic mirrors of the API's own models, so a consumer of this module needs nothing
else to build a request body or parse a response. Questions forbid extra fields to
catch typos at construction time; everything the API sends back ignores unknown
fields so a server-side addition does not break parsing.
"""

import math
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

JsonContent = str | dict[str, Any] | list[Any]
"""Anything the API accepts where free-form content is allowed: a string, an object, or a list."""

FiniteFloat = Annotated[float, Field(allow_inf_nan=False)]
"""A number from the wire, rejecting `NaN` and `Infinity`.

`json.loads` accepts those tokens and a plain Pydantic float would keep them, but a
non-finite answer is not a probability or a score. Rejecting it here turns it into the
module's usual "unexpected response" error instead of a value that slips through a
JSON Schema range check and is persisted."""

Probability = Annotated[float, Field(ge=0.0, le=1.0, allow_inf_nan=False)]
"""A probability or confidence from the wire, which the API documents as 0 to 1.

Out-of-range values are rejected rather than carried: a `noul` of 1.2 would otherwise
decode to a "false" probability of -0.2, and every probability and confidence is
persisted in a run's intermediate outputs."""

TokenCount = Annotated[int, Field(ge=0)]
"""A token count from the wire. A negative count would make `total_tokens` wrong."""


def _price_or_none(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or value < 0:
        return None
    return float(value)


ReportedCost = Annotated[float | None, BeforeValidator(_price_or_none)]
"""The call's price in US dollars (OpenRouter reports it in credits, which are dollars).

Anything but a finite nonnegative number reads as unreported rather than failing the
parse: a malformed price must not throw away answers that are otherwise valid."""

MAX_CHOICE_OPTIONS = 255
MIN_SCORE_LEVELS = 2
MAX_SCORE_LEVELS = 10


class NoulCriteria(BaseModel):
    """Optional descriptions of what the true and false ends of a noul mean."""

    model_config = ConfigDict(extra="forbid")

    true: JsonContent | None = None
    false: JsonContent | None = None


class NoulQuestion(BaseModel):
    """A yes/no judgement. The answer is the probability of true."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["noul"] = "noul"
    instructions: JsonContent
    criteria: NoulCriteria | None = None


class ChoiceQuestion(BaseModel):
    """Pick one of the labelled options. A `None` description means "interpret by name"."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["choice"] = "choice"
    instructions: JsonContent | None = None
    criteria: dict[str, JsonContent | None] = Field(
        min_length=1, max_length=MAX_CHOICE_OPTIONS
    )


class ScoreQuestion(BaseModel):
    """An ordered rubric. A criteria entry's position is its level, starting at 0."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["score"] = "score"
    instructions: JsonContent | None = None
    criteria: list[JsonContent] = Field(
        min_length=MIN_SCORE_LEVELS, max_length=MAX_SCORE_LEVELS
    )


JevQuestion = Annotated[
    NoulQuestion | ChoiceQuestion | ScoreQuestion, Field(discriminator="type")
]


class NoulAnswer(BaseModel):
    """The probability that the noul is true. Carries no confidence."""

    model_config = ConfigDict(extra="ignore")

    type: Literal["noul"]
    noul: Probability


class ChoiceAnswer(BaseModel):
    """The highest-probability label, with a probability per label.

    OpenRouter returns `confidence` and `probabilities` only when the upstream provider
    does, so both are optional."""

    model_config = ConfigDict(extra="ignore")

    type: Literal["choice"]
    choice: str
    confidence: Probability | None = None
    probabilities: dict[str, Probability] | None = None


class ScoreAnswer(BaseModel):
    """The probability-weighted expected level, with a probability per level.

    `probabilities` and `legend` are keyed by 0-based level index as a string. As with
    `ChoiceAnswer`, OpenRouter makes everything but `score` optional.
    """

    model_config = ConfigDict(extra="ignore")

    type: Literal["score"]
    score: FiniteFloat
    confidence: Probability | None = None
    legend: dict[str, JsonContent] | None = None
    probabilities: dict[str, Probability] | None = None


class RefusalAnswer(BaseModel):
    """The model declined to answer this question. Carries no value."""

    model_config = ConfigDict(extra="ignore")

    type: Literal["refusal"]


JevAnswer = Annotated[
    NoulAnswer | ChoiceAnswer | ScoreAnswer | RefusalAnswer,
    Field(discriminator="type"),
]


class SystemOneRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    state: JsonContent
    model: str
    questions: dict[str, JevQuestion] = Field(min_length=1)

    def to_body(self) -> dict[str, Any]:
        """The JSON body to POST. Unset optional fields are omitted, matching the API's
        own client; `None` choice-criteria descriptions are dict values, so they survive."""
        return self.model_dump(exclude_none=True)


class SystemOneUsage(BaseModel):
    model_config = ConfigDict(extra="ignore")

    input_tokens: TokenCount | None = None
    output_tokens: TokenCount | None = None
    cost: ReportedCost = None


class SystemOneResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    model: str
    answers: dict[str, JevAnswer]
    usage: SystemOneUsage = SystemOneUsage()
