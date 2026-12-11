from types import SimpleNamespace

import pytest
from kiln_ai.datamodel.eval import SingleTurnEvalInputData, UserMessage

from kiln_server.access.retrieval import CheckedCorpus, Needle, _input_parts


def _eval_input(text: str) -> SimpleNamespace:
    return SimpleNamespace(
        data=SingleTurnEvalInputData(user_message=UserMessage(text=text))
    )


@pytest.mark.parametrize("text", ["", "   ", "\n\t"])
def test_an_input_of_whitespace_only_gives_no_parts(text):
    assert _input_parts(_eval_input(text)) is None


@pytest.mark.parametrize(
    ("text", "raw"), [("🤡🤡", "🤡🤡"), ("!!!", "!!!"), (" ?  ! ", "? !")]
)
def test_an_input_without_words_gives_its_raw_text(text, raw):
    assert _input_parts(_eval_input(text)) == frozenset({Needle(raw, raw=True)})


def test_an_input_with_words_gives_its_parts():
    assert _input_parts(_eval_input("Lawn seed, cheap!")) == frozenset(
        {Needle(" lawn seed cheap ")}
    )


def test_an_empty_part_set_overlaps_no_document():
    corpus = CheckedCorpus({}, {frozenset(), frozenset({Needle(" lawn seed ")})})
    assert not corpus.overlaps_input("Remove posts about mowing.")
    assert corpus.overlaps_input("Buy lawn seed here.")


def test_an_input_without_words_overlaps_only_a_text_that_has_it():
    # The demo project holds a held-out post of two emoji. Before, such an
    # input matched every document, and every search was refused.
    corpus = CheckedCorpus({}, {frozenset({Needle("🤡🤡", raw=True)})})
    assert not corpus.overlaps_input("Remove posts about mowing.")
    assert not corpus.overlaps_input("One clown: 🤡 here.")
    assert corpus.overlaps_input("A post of 🤡🤡 is spam.")
    assert corpus.overlaps_input("A post of 🤡🤡 is spam.".upper())
