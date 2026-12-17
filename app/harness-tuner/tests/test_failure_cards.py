"""Failure cards: what the planner is given for each failed train item.

Code makes the input, the output, the expected output and a matching
success. A reader's note gives the step that lost the item and the kind of
the failure. Every id is invented."""

from __future__ import annotations

import json

import pytest

from kiln_harness_tuner.failure_notes import (
    FILE_NAME,
    LOST_AT_MAX_CHARS,
    append_notes,
    load_notes,
    note_for,
)
from kiln_harness_tuner.schemas import FailureNote

RC = "424242100003"
NOTE = FailureNote(
    eval_id="e1",
    item_id="f1",
    kind="config",
    lost_at="at the final reply, after lookup_order returned the order",
    pattern="requirement-missing-from-the-prompt",
)


class TestTheNotesFile:
    def test_round_trip_and_the_newest_note_of_a_run_config(self, tmp_path):
        note = NOTE
        assert append_notes(None, [note], run_config_id=RC, by="x", source="y") == 0
        assert load_notes(tmp_path) == []
        append_notes(tmp_path, [note], run_config_id=RC, by="a", source="w1-1")
        later = note.model_copy(update={"kind": "noise"})
        append_notes(tmp_path, [later], run_config_id=RC, by="b", source="w2-1")
        notes = load_notes(tmp_path)
        assert [n.kind for n in notes] == ["config", "noise"]
        assert note_for(notes, "e1", "f1", RC).by == "b"
        assert note_for(notes, "e1", "f2", RC) is None
        assert note_for(notes, "e2", "f1", RC) is None

    def test_a_long_step_is_cut_to_one_line(self, tmp_path):
        note = FailureNote(
            eval_id="e1", item_id="f1", kind="config", lost_at="a\nb " + "c" * 900
        )
        append_notes(tmp_path, [note], run_config_id=RC, by="a", source="s")
        (stored,) = load_notes(tmp_path)
        assert "\n" not in stored.lost_at
        assert len(stored.lost_at) == LOST_AT_MAX_CHARS

    def test_a_line_that_is_not_a_note_is_skipped(self, tmp_path):
        good = {
            "eval_id": "e1",
            "item_id": "f1",
            "run_config_id": RC,
            "kind": "config",
            "lost_at": "x",
        }
        lines = [
            "not json",
            json.dumps([1, 2]),
            json.dumps({**good, "kind": "a kind code does not know"}),
            json.dumps({**good, "lost_at": ""}),
            json.dumps(good),
        ]
        (tmp_path / FILE_NAME).write_text("\n".join(lines) + "\n")
        assert [n.item_id for n in load_notes(tmp_path)] == ["f1"]

    def test_the_kind_is_one_of_the_five_failure_classes(self):
        with pytest.raises(ValueError):
            FailureNote(eval_id="e1", item_id="f1", kind="other", lost_at="x")
