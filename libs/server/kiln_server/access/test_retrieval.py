from types import SimpleNamespace

import pytest
from kiln_ai.datamodel.eval import SingleTurnEvalInputData, UserMessage

from kiln_server.access.retrieval import CheckedCorpus, _input_parts


def _eval_input(text: str) -> SimpleNamespace:
    return SimpleNamespace(
        data=SingleTurnEvalInputData(user_message=UserMessage(text=text))
    )


@pytest.mark.parametrize("text", ["🤡🤡", "!!!", "   "])
def test_an_input_without_words_gives_no_parts(text):
    assert _input_parts(_eval_input(text)) is None


def test_an_input_with_words_gives_its_parts():
    assert _input_parts(_eval_input("Lawn seed, cheap!")) == frozenset(
        {" lawn seed cheap "}
    )


def test_an_empty_part_set_overlaps_no_document():
    corpus = CheckedCorpus({}, {frozenset(), frozenset({" lawn seed "})})
    assert not corpus.overlaps_input("Remove posts about mowing.")
    assert corpus.overlaps_input("Buy lawn seed here.")
