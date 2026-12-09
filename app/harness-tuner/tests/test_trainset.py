"""Train-set computation and persistence for the loop and gateway."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_quarantine import TASK, Project

from kiln_harness_tuner.quarantine import QuarantineError
from kiln_harness_tuner.trainset import TrainSet, TrainSetError, compute


def trainset_project(tmp_path: Path) -> Project:
    p = Project(tmp_path / "proj")
    p.eval("e1", "a")  # train_a / val_a / test_a
    p.eval(
        "e2",
        "b",
        {
            "train": {"source": "eval_input", "filter_id": "tag::train_b"},
            "golden_check": {"source": "eval_input", "filter_id": "tag::kept_b"},
        },
    )
    p.eval_input("tr1", ["train_a"], text="train question one")
    p.eval_input("tr2", ["train_a", "train_b"], text="train question two")
    p.eval_input("va1", ["val_a"], text="SECRET val question")
    p.eval_input("both", ["train_a", "val_a"])  # train and val of one eval
    p.eval_input("cross", ["train_b", "test_a"])  # train for e2, test for e1
    p.eval_input("orphan", ["train_a", "holdout_2023"])  # no eval uses the tag
    p.eval_input("kept", ["train_a", "kept_b"])  # a non-train split of any name
    return p


class TestTheTrainSet:
    def test_only_provable_train_items(self, tmp_path):
        p = trainset_project(tmp_path)
        train = compute(p.root, TASK)
        assert train.eval_inputs == {"tr1", "tr2"}
        assert train.per_eval == {"e1": {"tr1", "tr2"}, "e2": {"tr2"}}
        assert {"val_a", "test_a", "kept_b", "holdout_2023"} <= train.heldout_tags

    @pytest.mark.parametrize("filter_id", ["high_rating", "multi_filter::a&b", "tag::"])
    def test_a_filter_it_cannot_evaluate_refuses_the_start(self, tmp_path, filter_id):
        p = trainset_project(tmp_path)
        p.eval("e3", "c", {"test": {"source": "eval_input", "filter_id": filter_id}})
        with pytest.raises((TrainSetError, QuarantineError), match="fix: "):
            compute(p.root, TASK)

    def test_a_tag_that_is_train_for_one_eval_and_val_for_another_is_out(
        self, tmp_path
    ):
        # The tag is a train tag, so it is not a held-out TAG; the items are
        # still in a non-train split, and that alone takes them out.
        p = trainset_project(tmp_path)
        p.eval(
            "e3", "c", {"val": {"source": "eval_input", "filter_id": "tag::train_b"}}
        )
        train = compute(p.root, TASK)
        assert "train_b" not in train.heldout_tags
        assert train.eval_inputs == {"tr1"}

    def test_the_train_set_refuses_a_filter_on_its_own(self):
        # Not only through the quarantine, which reads the same filters first.
        from kiln_harness_tuner.trainset import _select

        with pytest.raises(TrainSetError, match="fix: "):
            _select("high_rating", {"x": {"tags": ["high_rating"]}}, "eval e9")

    def test_a_train_split_of_all_items_refuses_the_start(self, tmp_path):
        p = trainset_project(tmp_path)
        p.eval("e3", "c", {"train": {"source": "eval_input", "filter_id": "all"}})
        with pytest.raises(TrainSetError, match="'all'"):
            compute(p.root, TASK)

    def test_a_tag_a_train_split_uses_is_not_excluded(self, tmp_path):
        p = trainset_project(tmp_path)
        p.eval(
            "e4", "d", {"train": {"source": "eval_input", "filter_id": "tag::val_x"}}
        )
        p.eval_input("vx", ["val_x"])
        assert "vx" in compute(p.root, TASK).eval_inputs

    @pytest.mark.parametrize(
        "train_text",
        ["SECRET val question", "  secret   VAL question\n", "Secret val\tquestion"],
    )
    def test_a_train_input_with_a_held_out_input_text_is_out(
        self, tmp_path, train_text
    ):
        # The same example under another id: case and white space differ.
        p = trainset_project(tmp_path)
        p.eval_input("dup", ["train_a"], text=train_text)
        p.eval_input("near", ["train_a"], text="SECRET val question two")
        train = compute(p.root, TASK)
        assert "dup" not in train.eval_inputs
        assert "dup" not in train.per_eval["e1"]
        assert {"tr1", "tr2", "near"} <= train.eval_inputs

    def test_a_train_input_with_a_held_out_task_run_input_is_out(self, tmp_path):
        p = trainset_project(tmp_path)
        p.eval("e3", "c", {"test": {"source": "task_run", "filter_id": "tag::t_c"}})
        p.task_run("held_run", input="Train question ONE", tags=["t_c"])
        assert compute(p.root, TASK).eval_inputs == {"tr2"}

    def test_round_trip_and_a_bad_file(self, tmp_path):
        train = compute(trainset_project(tmp_path).root, TASK)
        path = tmp_path / "train_set.json"
        train.write(path)
        assert TrainSet.load(path) == train
        path.write_text('{"version": 2}')
        with pytest.raises(TrainSetError, match="fix: "):
            TrainSet.load(path)


def test_changing_a_split_source_keeps_same_id_records_distinct(tmp_path):
    from kiln_harness_tuner.trainset import measurement_items

    p = Project(tmp_path / "proj")
    p.eval("a", "a")
    run_split = {"train": {"source": "task_run", "filter_id": "tag::train_b"}}
    p.eval("b", "b", run_split)
    p.eval_input("shared", ["train_a"])
    p.task_run("shared", tags=["train_b"])
    frozen = compute(p.root, TASK)
    assert measurement_items(p.root, TASK, frozen, "train") == {
        "a": {("eval_input", "shared")},
        "b": {("task_run", "shared")},
    }
    p.eval("a", "a", run_split)
    assert measurement_items(p.root, TASK, frozen, "train") == {
        "b": {("task_run", "shared")}
    }
