from typing import Any

import jsonschema
import pytest

from .from_jev import MAX_ECHOED_VALUE_CHARS, JevResult2JsonSchema
from .models import ChoiceAnswer, NoulAnswer, NoulQuestion, RefusalAnswer, ScoreAnswer
from .to_jev import (
    DeclinedToAnswerError,
    JSONSchema2Jev,
    MappedKind,
    MappedQuestion,
    MappingOptions,
    QuestionSet,
    ScoreDecode,
    UnexpectedAnswerError,
)

ALL_KINDS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "verdict": {"enum": ["pass", "fail"], "description": "The verdict"},
        "attempts": {"type": "integer", "enum": [1, 2, 3]},
        "is_spam": {"type": "boolean"},
        "correctness": {"type": "number", "minimum": 0, "maximum": 1},
        "stars": {"type": "integer", "minimum": 1, "maximum": 5},
    },
}


def question_set_for(prop: dict[str, Any]) -> QuestionSet:
    return JSONSchema2Jev().convert({"type": "object", "properties": {"field": prop}})


def decode_one(
    prop: dict[str, Any],
    answer: Any,
    options: MappingOptions | None = None,
):
    decoder = JevResult2JsonSchema(options) if options else JevResult2JsonSchema()
    return decoder.convert(question_set_for(prop), {"field": answer})


def choice_answer(choice: str, probabilities: dict[str, float], confidence=0.8):
    return ChoiceAnswer(
        type="choice",
        choice=choice,
        confidence=confidence,
        probabilities=probabilities,
    )


def score_answer(score: float, probabilities: dict[str, float], confidence=0.7):
    return ScoreAnswer(
        type="score",
        score=score,
        confidence=confidence,
        legend={key: key for key in probabilities},
        probabilities=probabilities,
    )


def test_string_choice():
    decoded = decode_one(
        {"enum": ["pass", "fail"]},
        choice_answer("fail", {"pass": 0.3, "fail": 0.7}, confidence=0.66),
    )

    assert decoded.output == {"field": "fail"}
    assert decoded.probabilities == {"field": {"pass": 0.3, "fail": 0.7}}
    assert decoded.confidence == {"field": 0.66}


def test_integer_choice_casts_to_int():
    decoded = decode_one(
        {"type": "integer", "enum": [1, 2, 3]},
        choice_answer("2", {"1": 0.2, "2": 0.6, "3": 0.2}),
    )

    assert decoded.output == {"field": 2}
    assert isinstance(decoded.output["field"], int)
    assert decoded.probabilities == {"field": {"1": 0.2, "2": 0.6, "3": 0.2}}


@pytest.mark.parametrize(
    "noul,threshold,expected",
    [
        (0.5, None, True),
        (0.49999, None, False),
        (0.0, None, False),
        (1.0, None, True),
        (0.8, 0.9, False),
        (0.9, 0.9, True),
    ],
)
def test_boolean_noul_threshold(noul: float, threshold: float | None, expected: bool):
    options = MappingOptions(noul_threshold=threshold) if threshold else None
    decoded = decode_one(
        {"type": "boolean"}, NoulAnswer(type="noul", noul=noul), options
    )

    assert decoded.output == {"field": expected}
    assert decoded.probabilities == {"field": {"true": noul, "false": 1 - noul}}
    assert decoded.confidence == {"field": None}


def test_number_noul_returns_the_probability():
    decoded = decode_one(
        {"type": "number", "minimum": 0, "maximum": 1},
        NoulAnswer(type="noul", noul=0.25),
    )

    assert decoded.output == {"field": 0.25}
    assert decoded.probabilities == {"field": {"true": 0.25, "false": 0.75}}
    assert decoded.confidence == {"field": None}


def test_score_argmax_with_minimum_offset():
    decoded = decode_one(
        {"type": "integer", "minimum": 1, "maximum": 5},
        score_answer(3.4, {"0": 0.1, "1": 0.1, "2": 0.5, "3": 0.2, "4": 0.1}),
    )

    # Level 2 is the argmax, and the schema's minimum is 1, so the value is 3.
    assert decoded.output == {"field": 3}
    assert decoded.probabilities == {
        "field": {"1": 0.1, "2": 0.1, "3": 0.5, "4": 0.2, "5": 0.1}
    }
    assert decoded.confidence == {"field": 0.7}


def test_score_argmax_tie_picks_the_lowest_level():
    decoded = decode_one(
        {"type": "integer", "minimum": 1, "maximum": 5},
        score_answer(3.0, {"0": 0.1, "1": 0.4, "2": 0.1, "3": 0.4, "4": 0.0}),
    )
    assert decoded.output == {"field": 2}


@pytest.mark.parametrize(
    "score,expected",
    # round() is half-to-even, so 1.5 and 2.5 both land on level index 2, which is
    # the value 3 at minimum=1.
    [(0.4, 1), (1.6, 3), (-5.0, 1), (99.0, 5), (1.5, 3), (2.5, 3)],
)
def test_score_decode_expected_rounds_and_clamps(score: float, expected: int):
    decoded = decode_one(
        {"type": "integer", "minimum": 1, "maximum": 5},
        score_answer(score, {"0": 0.2, "1": 0.2, "2": 0.2, "3": 0.2, "4": 0.2}),
        MappingOptions(score_decode=ScoreDecode.expected),
    )
    assert decoded.output == {"field": expected}


def test_score_empty_probabilities_falls_back_to_expected():
    decoded = decode_one(
        {"type": "integer", "minimum": 1, "maximum": 5},
        score_answer(2.6, {}),
    )

    assert decoded.output == {"field": 4}
    assert decoded.probabilities == {"field": {}}


def test_raw_dict_answers_accepted():
    decoded = JevResult2JsonSchema().convert(
        question_set_for({"enum": ["pass", "fail"]}),
        {
            "field": {
                "type": "choice",
                "choice": "pass",
                "confidence": 0.9,
                "probabilities": {"pass": 0.9, "fail": 0.1},
            }
        },
    )
    assert decoded.output == {"field": "pass"}


@pytest.mark.parametrize(
    "raw",
    [
        {"type": "vibes", "vibes": 1},
        {"type": "choice", "probabilities": {"pass": 1.0}},
        "not-a-dict",
    ],
)
def test_invalid_raw_dict_answer_raises(raw: Any):
    with pytest.raises(UnexpectedAnswerError, match="is not a valid Jev answer"):
        decode_one({"enum": ["pass", "fail"]}, raw)


def test_missing_answer_is_declined():
    with pytest.raises(DeclinedToAnswerError) as err:
        JevResult2JsonSchema().convert(question_set_for({"type": "boolean"}), {})
    assert err.value.keys == ("field",)
    assert str(err.value) == "the model declined to answer 'field'"


@pytest.mark.parametrize(
    "refusal", [RefusalAnswer(type="refusal"), {"type": "refusal", "reason": "policy"}]
)
def test_refusals_and_missing_answers_are_all_reported(refusal: Any):
    """A refusal is "not answered", never a negative verdict: decoding stops before any
    value is produced, and every unanswered question is named, in schema order."""
    answers = {
        "verdict": choice_answer("pass", {"pass": 1.0}),
        "attempts": refusal,
        "correctness": NoulAnswer(type="noul", noul=0.0),
        "stars": score_answer(1.0, {"1": 1.0}),
    }
    with pytest.raises(DeclinedToAnswerError) as err:
        JevResult2JsonSchema().convert(
            JSONSchema2Jev().convert(ALL_KINDS_SCHEMA), answers
        )
    assert err.value.keys == ("attempts", "is_spam")


def test_choice_without_probabilities_or_confidence():
    decoded = decode_one(
        {"enum": ["pass", "fail"]}, ChoiceAnswer(type="choice", choice="fail")
    )

    assert decoded.output == {"field": "fail"}
    assert decoded.probabilities == {"field": {}}
    assert decoded.confidence == {"field": None}


def test_score_without_probabilities_uses_the_expected_value():
    decoded = decode_one(
        {"type": "integer", "minimum": 1, "maximum": 5},
        ScoreAnswer(type="score", score=2.6),
    )

    assert decoded.output == {"field": 4}
    assert decoded.probabilities == {"field": {}}
    assert decoded.confidence == {"field": None}


@pytest.mark.parametrize(
    "prop,answer,expected_type",
    [
        ({"type": "boolean"}, choice_answer("pass", {"pass": 1.0}), "noul"),
        (
            {"type": "number", "minimum": 0, "maximum": 1},
            score_answer(1.0, {"0": 1.0}),
            "noul",
        ),
        ({"enum": ["pass"]}, NoulAnswer(type="noul", noul=0.5), "choice"),
        (
            {"type": "integer", "minimum": 1, "maximum": 5},
            NoulAnswer(type="noul", noul=0.5),
            "score",
        ),
    ],
)
def test_wrong_answer_type_raises(
    prop: dict[str, Any], answer: Any, expected_type: str
):
    with pytest.raises(UnexpectedAnswerError, match=f"expected '{expected_type}'"):
        decode_one(prop, answer)


def test_choice_outside_the_enum_raises():
    with pytest.raises(UnexpectedAnswerError, match="chose 'maybe'"):
        decode_one({"enum": ["pass", "fail"]}, choice_answer("maybe", {"maybe": 1.0}))


@pytest.mark.parametrize("probabilities", [{"5": 1.0}, {"-1": 1.0}])
def test_score_level_out_of_range_raises(probabilities: dict[str, float]):
    with pytest.raises(
        UnexpectedAnswerError, match="outside the question's 0 to 4 range"
    ):
        decode_one(
            {"type": "integer", "minimum": 1, "maximum": 5},
            score_answer(1.0, probabilities),
        )


@pytest.mark.parametrize(
    "prop,probabilities",
    [
        ({"enum": ["pass", "fail"]}, {"pass": 0.7, "maybe": 0.3}),
        ({"type": "integer", "enum": [1, 2, 3]}, {"1": 0.7, "4": 0.3}),
    ],
)
def test_choice_probability_label_outside_the_schema_raises(
    prop: dict[str, Any], probabilities: dict[str, float]
):
    """The choice mirror of the score level-range check: a label the schema cannot
    produce means the distribution is over something other than this property, so it is
    not persisted as if it were."""
    choice = next(iter(probabilities))
    with pytest.raises(UnexpectedAnswerError, match="has probability key"):
        decode_one(prop, choice_answer(choice, probabilities))


def test_choice_probabilities_may_omit_labels():
    """Only unknown labels are rejected. The API need not send a zero for every option,
    and requiring a complete distribution would fail a run over a rounding decision."""
    decoded = decode_one(
        {"enum": ["pass", "fail"]}, choice_answer("pass", {"pass": 1.0})
    )

    assert decoded.output == {"field": "pass"}
    assert decoded.probabilities == {"field": {"pass": 1.0}}


def test_score_non_numeric_probability_key_raises():
    with pytest.raises(UnexpectedAnswerError, match="expected a level index"):
        decode_one(
            {"type": "integer", "minimum": 1, "maximum": 5},
            score_answer(1.0, {"three": 1.0}),
        )


def test_extra_answers_are_ignored():
    decoded = JevResult2JsonSchema().convert(
        question_set_for({"type": "boolean"}),
        {
            "field": NoulAnswer(type="noul", noul=0.9),
            "not_a_question": NoulAnswer(type="noul", noul=0.1),
        },
    )
    assert decoded.output == {"field": True}


def test_round_trip_validates_against_the_source_schema():
    question_set = JSONSchema2Jev().convert(ALL_KINDS_SCHEMA)

    decoded = JevResult2JsonSchema().convert(
        question_set,
        {
            "verdict": choice_answer("pass", {"pass": 0.7, "fail": 0.3}),
            "attempts": choice_answer("3", {"1": 0.1, "2": 0.2, "3": 0.7}),
            "is_spam": NoulAnswer(type="noul", noul=0.05),
            "correctness": NoulAnswer(type="noul", noul=0.9),
            "stars": score_answer(
                4.2, {"0": 0.0, "1": 0.0, "2": 0.1, "3": 0.6, "4": 0.3}
            ),
        },
    )

    assert decoded.output == {
        "verdict": "pass",
        "attempts": 3,
        "is_spam": False,
        "correctness": 0.9,
        "stars": 4,
    }
    assert decoded.confidence == {
        "verdict": 0.8,
        "attempts": 0.8,
        "is_spam": None,
        "correctness": None,
        "stars": 0.7,
    }
    assert list(decoded.probabilities.keys()) == list(
        ALL_KINDS_SCHEMA["properties"].keys()
    )
    jsonschema.Draft202012Validator(ALL_KINDS_SCHEMA).validate(decoded.output)


def test_probabilities_are_not_rounded():
    decoded = decode_one(
        {"enum": ["pass", "fail"]},
        choice_answer("pass", {"pass": 0.123456789, "fail": 0.876543211}),
    )
    assert decoded.probabilities["field"]["pass"] == 0.123456789


def test_mismatched_hand_built_mapping_raises():
    question_set = QuestionSet(
        {
            "field": MappedQuestion(
                key="field",
                kind=MappedKind.score,
                question=NoulQuestion(instructions="x"),
            )
        }
    )
    with pytest.raises(UnexpectedAnswerError, match="not a score question"):
        JevResult2JsonSchema().convert(question_set, {"field": score_answer(3.0, {})})


LONG_WIRE_VALUE = "z" * 5000


@pytest.mark.parametrize(
    "prop,answer,filler",
    [
        pytest.param(
            {"enum": ["pass", "fail"]},
            choice_answer(LONG_WIRE_VALUE, {LONG_WIRE_VALUE: 1.0}),
            "z",
            id="choice",
        ),
        pytest.param(
            {"type": "integer", "minimum": 1, "maximum": 5},
            score_answer(1.0, {LONG_WIRE_VALUE: 1.0}),
            "z",
            id="probability_key",
        ),
        pytest.param(
            {"enum": ["pass"]}, {"type": LONG_WIRE_VALUE}, "z", id="invalid_answer"
        ),
        # A key of only digits parses, so it reaches the out-of-range branch instead.
        # int() stops at 4,300 digits, which is no bound worth having in a message.
        pytest.param(
            {"type": "integer", "minimum": 1, "maximum": 5},
            score_answer(1.0, {"9" * 4000: 1.0}),
            "9",
            id="out_of_range_level",
        ),
    ],
)
def test_echoed_wire_values_are_bounded(prop: dict[str, Any], answer: Any, filler: str):
    with pytest.raises(UnexpectedAnswerError) as err:
        decode_one(prop, answer)

    message = str(err.value)
    # The offending value is still recognisable, but the message stays short enough to
    # show a user: the prose around one echoed value is well under 120 characters.
    assert filler * 3 in message
    assert filler * (MAX_ECHOED_VALUE_CHARS + 1) not in message
    assert len(message) < MAX_ECHOED_VALUE_CHARS + 120


@pytest.mark.parametrize(
    "prop,raw",
    [
        pytest.param(
            {"type": "number", "minimum": 0, "maximum": 1},
            {"type": "noul", "noul": float("nan")},
            id="noul",
        ),
        pytest.param(
            {"type": "integer", "minimum": 1, "maximum": 5},
            {
                "type": "score",
                "score": float("nan"),
                "confidence": 0.5,
                "legend": {"0": "worst"},
                "probabilities": {"0": 1.0},
            },
            id="score",
        ),
    ],
)
def test_non_finite_answer_is_an_unexpected_answer(prop: dict[str, Any], raw: Any):
    """A NaN never reaches the output, so it cannot slip past the schema's range check
    or reach `round()`, which would raise outside the UnexpectedAnswerError family."""
    with pytest.raises(UnexpectedAnswerError, match="is not a valid Jev answer"):
        decode_one(prop, raw)
