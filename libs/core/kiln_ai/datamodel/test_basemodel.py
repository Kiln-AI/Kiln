import datetime
import json
import logging
import shutil
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional
from unittest.mock import MagicMock, patch

import pytest
from pydantic import PrivateAttr, ValidationError, ValidationInfo, model_validator
from typing_extensions import Self

from kiln_ai.adapters.model_adapters.base_adapter import BaseAdapter
from kiln_ai.adapters.run_output import RunOutput
from kiln_ai.datamodel import Project, Task, TaskOutput, TaskRun
from kiln_ai.datamodel import model_cache as model_cache_module
from kiln_ai.datamodel.basemodel import (
    MAX_FILENAME_LENGTH,
    KilnBaseModel,
    KilnParentedModel,
    ReadOnlyMutationError,
    name_validator,
    string_to_valid_name,
)
from kiln_ai.datamodel.datamodel_enums import TaskOutputRatingType, TurnMode
from kiln_ai.datamodel.eval import (
    Eval,
    EvalConfig,
    EvalConfigType,
    EvalDataType,
    EvalOutputScore,
)
from kiln_ai.datamodel.model_cache import (
    MIN_RECORD_BYTES,
    FileIdentity,
    ModelCache,
    _cache_key,
)
from kiln_ai.datamodel.run_config import KilnAgentRunConfigProperties


@pytest.fixture
def test_base_file(tmp_path) -> Path:
    test_file_path = tmp_path / "test_model.json"
    data = {"v": 1, "model_type": "kiln_base_model"}

    with open(test_file_path, "w") as file:
        json.dump(data, file, indent=4)

    return test_file_path


@pytest.fixture
def test_base_parented_file(tmp_path) -> Path:
    test_file_path = tmp_path / "test_model.json"
    data = {"v": 1, "model_type": "base_parent_example"}

    with open(test_file_path, "w") as file:
        json.dump(data, file, indent=4)

    return test_file_path


@pytest.fixture
def test_newer_file(tmp_path) -> Path:
    test_file_path = tmp_path / "test_model_sv.json"
    data = {"v": 99}

    with open(test_file_path, "w") as file:
        json.dump(data, file, indent=4)

    return test_file_path


def test_load_from_file(test_base_file):
    model = KilnBaseModel.load_from_file(test_base_file)
    assert model.v == 1
    assert model.path == test_base_file


def test_save_to_file(test_base_file):
    model = KilnBaseModel(path=test_base_file)
    model.save_to_file()

    with open(test_base_file, "r") as file:
        data = json.load(file)

    assert data["v"] == 1
    assert data["model_type"] == "kiln_base_model"


def test_save_to_file_without_path():
    model = KilnBaseModel()
    with pytest.raises(ValueError):
        model.save_to_file()


def test_max_schema_version(test_newer_file):
    with pytest.raises(ValueError):
        KilnBaseModel.load_from_file(test_newer_file)


def test_type_name():
    model = KilnBaseModel()
    assert model.model_type == "kiln_base_model"


def test_created_atby():
    model = KilnBaseModel()
    assert model.created_at is not None
    # Check it's within 2 seconds of now
    now = datetime.datetime.now().astimezone()
    assert abs((model.created_at - now).total_seconds()) < 2

    # Created by
    assert len(model.created_by) > 0
    # assert model.created_by == "scosman"


# Instance of the parented model for abstract methods
class NamedParentedModel(KilnParentedModel):
    @classmethod
    def relationship_name(cls) -> str:
        return "tests"

    @classmethod
    def parent_type(cls):
        return KilnBaseModel


def test_parented_model_path_gen(tmp_path):
    parent = KilnBaseModel(path=tmp_path)
    assert parent.id is not None
    child = NamedParentedModel(parent=parent)
    child_path = child.build_path()
    assert child_path.name == "named_parented_model.kiln"
    assert child_path.parent.name == child.id
    assert child_path.parent.parent.name == "tests"
    assert child_path.parent.parent.parent == tmp_path.parent


class BaseParentExample(KilnBaseModel):
    name: Optional[str] = None


# Instance of the parented model for abstract methods, with default name builder
class DefaultParentedModel(KilnParentedModel):
    name: Optional[str] = None

    @classmethod
    def relationship_name(self):
        return "children"

    @classmethod
    def parent_type(cls):
        return BaseParentExample


def test_build_default_child_filename(tmp_path):
    parent = BaseParentExample(path=tmp_path)
    child = DefaultParentedModel(parent=parent)
    child_path = child.build_path()
    assert child_path.name == "default_parented_model.kiln"
    assert child_path.parent.name == child.id
    assert child_path.parent.parent.name == "children"
    assert child_path.parent.parent.parent == tmp_path.parent
    # now with name
    child = DefaultParentedModel(parent=parent, name="Name")
    child_path = child.build_path()
    assert child_path.name == "default_parented_model.kiln"
    assert child_path.parent.name == child.id + " - Name"
    assert child_path.parent.parent.name == "children"
    assert child_path.parent.parent.parent == tmp_path.parent


def test_build_child_dirname_truncation_uses_first_32_chars(tmp_path):
    parent = BaseParentExample(path=tmp_path)
    long_name = "a" * 32 + " suffix"
    child = DefaultParentedModel(parent=parent, name=long_name)
    dirname = child.build_child_dirname()
    assert str(dirname).endswith("a" * 32)


def test_build_child_dirname_run_config_style_name_no_trailing_space(tmp_path):
    """Prefix can end with a space in the raw name; sanitization strips trailing space from the path segment."""
    parent = BaseParentExample(path=tmp_path)
    name = "Deepseek 3p2 + KilnOptimized (3 tokens)"
    assert len(name[:32]) == 32 and name[:32].endswith(" ")
    child = DefaultParentedModel(parent=parent, name=name)
    dirname = child.build_child_dirname()
    segment = str(dirname)
    assert segment == segment.rstrip()
    child_path = child.build_path()
    assert child_path is not None
    assert child_path.parent.name == child_path.parent.name.rstrip()


def test_build_child_dirname_raises_when_sanitized_prefix_empty(tmp_path):
    parent = BaseParentExample(path=tmp_path)
    name = " " * 32 + "suffix"
    assert name[:32].strip() == ""
    child = DefaultParentedModel(parent=parent, name=name)
    with pytest.raises(
        ValueError,
        match="first 32 characters of `name` produced an empty string",
    ):
        child.build_child_dirname()


def test_serialize_child(tmp_path):
    parent = BaseParentExample(path=tmp_path)
    child = DefaultParentedModel(parent=parent, name="Name")

    expected_path = child.build_path()
    assert child.path is None
    child.save_to_file()

    # ensure we save exact path
    assert child.path is not None
    assert child.path == expected_path

    # should have made the directory, and saved the file
    with open(child.path, "r") as file:
        data = json.load(file)

    assert data["v"] == 1
    assert data["name"] == "Name"
    assert data["model_type"] == "default_parented_model"
    assert len(data["id"]) == 12
    assert child.path.parent.name == child.id + " - Name"
    assert child.path.parent.parent.name == "children"
    assert child.path.parent.parent.parent == tmp_path.parent

    # change name, see it serializes, but path stays the same
    child.name = "Name2"
    child.save_to_file()
    assert child.path == expected_path
    with open(child.path, "r") as file:
        data = json.load(file)
    assert data["name"] == "Name2"


def test_save_to_set_location(tmp_path):
    # Keeps the OG path if parent and path are both set
    parent = BaseParentExample(path=tmp_path)
    child_path = tmp_path.parent / "child.kiln"
    child = DefaultParentedModel(path=child_path, parent=parent, name="Name")
    assert child.build_path() == child_path

    # check file created at child_path, not the default smart path
    assert not child_path.exists()
    child.save_to_file()
    assert child_path.exists()

    # if we don't set the path, use the parent + smartpath
    child2 = DefaultParentedModel(parent=parent, name="Name2")
    assert child2.build_path().parent.name == child2.id + " - Name2"
    assert child2.build_path().parent.parent.name == "children"
    assert child2.build_path().parent.parent.parent == tmp_path.parent


def test_parent_without_path():
    # no path from parent or direct path
    parent = BaseParentExample()
    child = DefaultParentedModel(parent=parent, name="Name")
    with pytest.raises(ValueError):
        child.save_to_file()


def test_parent_wrong_type():
    # DefaultParentedModel is parented to BaseParentExample, not KilnBaseModel
    parent = KilnBaseModel()
    with pytest.raises(ValueError):
        DefaultParentedModel(parent=parent, name="Name")


def test_load_children(test_base_parented_file):
    # Set up parent and children models
    parent = BaseParentExample.load_from_file(test_base_parented_file)

    child1 = DefaultParentedModel(parent=parent, name="Child1")
    child2 = DefaultParentedModel(parent=parent, name="Child2")
    child3 = DefaultParentedModel(parent=parent, name="Child3")

    # Ensure the children are saved correctly
    child1.save_to_file()
    child2.save_to_file()
    child3.save_to_file()

    # Load children from parent path
    children = DefaultParentedModel.all_children_of_parent_path(test_base_parented_file)

    # Verify that all children are loaded correctly
    assert len(children) == 3
    names = [child.name for child in children]
    assert "Child1" in names
    assert "Child2" in names
    assert "Child3" in names
    assert all(child.model_type == "default_parented_model" for child in children)


def test_base_filename():
    model = DefaultParentedModel(name="Test")
    assert model.base_filename() == "default_parented_model.kiln"
    model = NamedParentedModel(name="Test")
    assert model.base_filename() == "named_parented_model.kiln"
    assert NamedParentedModel.base_filename() == "named_parented_model.kiln"


def test_load_from_folder(test_base_parented_file):
    parent = BaseParentExample.load_from_file(test_base_parented_file)
    child1 = DefaultParentedModel(parent=parent, name="Child1")
    child1.save_to_file()

    loaded_child1 = DefaultParentedModel.load_from_folder(child1.path.parent)
    assert loaded_child1.name == "Child1"


def test_lazy_load_parent(tmp_path):
    # Create a parent
    parent = BaseParentExample(
        name="Parent", path=(tmp_path / BaseParentExample.base_filename())
    )
    parent.save_to_file()

    # Create a child
    child = DefaultParentedModel(parent=parent, name="Child")
    child.save_to_file()

    # Load the child by path
    loaded_child = DefaultParentedModel.load_from_file(child.path)

    # Access the parent to trigger lazy loading
    loaded_parent = loaded_child.parent

    # Verify that the parent is now loaded and correct
    assert loaded_parent is not None
    assert loaded_parent.name == "Parent"
    assert loaded_parent.path == parent.path

    # Verify that the parent is cached
    assert loaded_child.cached_parent() is loaded_parent


def test_delete(tmp_path):
    # Test deleting a file
    file_path = tmp_path / "test.kiln"
    model = KilnBaseModel(path=file_path)
    model.save_to_file()
    assert file_path.exists()
    model.delete()
    assert not file_path.exists()
    assert not file_path.parent.exists()
    assert model.path is None


def test_delete_dir(tmp_path):
    # Test deleting a directory
    dir_path = tmp_path / "test_dir"
    dir_path.mkdir(parents=True)
    model = KilnBaseModel(path=dir_path)
    assert dir_path.exists()
    model.delete()
    assert not dir_path.exists()
    assert model.path is None


def test_delete_no_path():
    # Test deleting with no path
    model = KilnBaseModel()
    with pytest.raises(ValueError, match="Cannot delete model because path is not set"):
        model.delete()


@pytest.mark.parametrize(
    "name,expected",
    [
        # Basic valid strings remain unchanged
        ("Hello World", "Hello World"),
        ("Test-123", "Test-123"),
        ("my_file_name", "my_file_name"),
        ("multiple!!!symbols", "multiple!!!symbols"),
        # Emoji
        ("Hello 👍", "Hello 👍"),
        # Invalid characters are replaced
        ("Hello@World!", "Hello@World!"),
        ("File.name.txt", "File name txt"),
        ("Special%%%Chars", "Special Chars"),
        ("Special#$%Chars", "Special#$ Chars"),
        # Consecutive invalid characters are replaced
        ("Special%%%Chars", "Special Chars"),
        ("path/to/file", "path to file"),
        # Leading/trailing special characters are removed
        ("__test__", "test"),
        ("...test...", "test"),
        # Whitespace is replaced
        ("", ""),
        ("   ", ""),
        ("Hello   World", "Hello World"),
        # Unicode characters are replaced
        ("你好", "你好"),
        ("你好_世界", "你好_世界"),
        ("你好_世界_你好", "你好_世界_你好"),
        # Newlines, tabs, and other control characters are replaced
        ("Hello\nworld", "Hello world"),
        ("Hello\tworld", "Hello world"),
        ("Hello\rworld", "Hello world"),
        ("Hello\fworld", "Hello world"),
        ("Hello\bworld", "Hello world"),
        ("Hello\vworld", "Hello world"),
        ("Hello\0world", "Hello world"),
        ("Hello\x00world", "Hello world"),
    ],
)
def test_string_to_valid_name(tmp_path, name, expected):
    assert string_to_valid_name(name) == expected

    # check we can create a folder with the valid name
    dir_path = tmp_path / str(uuid.uuid4()) / expected
    dir_path.mkdir(parents=True)


@pytest.mark.parametrize(
    "name,expected",
    [
        # Names shorter than MAX_FILENAME_LENGTH are processed but may change due to forbidden chars
        ("short_name.txt", "short_name txt"),  # . becomes space
        (
            "a" * 119 + ".txt",
            "a" * 119,
        ),  # . becomes space, gets stripped after truncation
        # Names exactly MAX_FILENAME_LENGTH are unchanged if no forbidden chars
        ("a" * 120, "a" * 120),
        # Names longer than MAX_FILENAME_LENGTH are truncated
        ("a" * 121, "a" * 120),
        (
            "very_long_filename_that_exceeds_the_maximum_length_limit.txt",
            "very_long_filename_that_exceeds_the_maximum_length_limit txt",
        ),  # . becomes space, 67 chars
        # Empty and edge cases with truncation
        ("", ""),
        ("a" * 120 + "extra", "a" * 120),
        # Invalid characters are still processed before truncation
        (
            "file/with/invalid@chars.and_very_long_name.txt",
            "file with invalid@chars and_very_long_name txt",
        ),  # / and . become spaces
        (
            "a" * 100 + "@invalid" + "b" * 50,
            "a" * 100 + "@invalid" + "b" * 12,
        ),  # @ stays, total 158 chars -> truncated to 120
    ],
)
def test_string_to_valid_name_with_truncate(tmp_path, name, expected):
    assert string_to_valid_name(name, truncate_to_max_length=True) == expected

    # Check that result is never longer than MAX_FILENAME_LENGTH
    assert (
        len(string_to_valid_name(name, truncate_to_max_length=True))
        <= MAX_FILENAME_LENGTH
    )

    # Check that without truncation, longer names would exceed the limit
    if len(name) > MAX_FILENAME_LENGTH:
        untruncated = string_to_valid_name(name, truncate_to_max_length=False)
        assert len(untruncated) > MAX_FILENAME_LENGTH or untruncated != expected


@pytest.mark.parametrize(
    "name,min_length,max_length,should_pass",
    [
        # Valid cases
        ("ValidName", 5, 20, True),
        ("Short", 1, 10, True),
        ("LongerValidName", 5, 20, True),
        # None case (line 53)
        (None, 5, 20, False),
        # Too short cases (lines 57-59)
        ("Hi", 5, 20, False),
        ("", 1, 20, False),
        ("a", 2, 20, False),
        # Too long cases (lines 61-63)
        ("ThisNameIsTooLong", 5, 10, False),
        ("VeryVeryVeryLongName", 1, 15, False),
    ],
)
def test_name_validator_error_conditions(name, min_length, max_length, should_pass):
    validator = name_validator(min_length=min_length, max_length=max_length)

    if should_pass:
        result = validator(name)
        assert result == name
    else:
        with pytest.raises(ValueError):
            validator(name)


def test_load_from_file_with_cache(test_base_file, model_cache_enabled):
    model_cache_enabled.get_model = MagicMock(return_value=None)
    model_cache_enabled.set_model = MagicMock()

    # Load the model with readonly=True to enable caching
    model = KilnBaseModel.load_from_file(test_base_file, readonly=True)

    # Check that the cache was checked and set
    model_cache_enabled.get_model.assert_called_once_with(
        test_base_file, KilnBaseModel, readonly=True
    )
    model_cache_enabled.set_model.assert_called_once()

    # Ensure the model is correctly loaded
    assert model.v == 1
    assert model.path == test_base_file
    assert model._readonly is True


def test_load_from_file_stores_identity(test_base_file, model_cache_enabled):
    model_cache_enabled.set_model = MagicMock()

    model = KilnBaseModel.load_from_file(test_base_file, readonly=True)

    model_cache_enabled.set_model.assert_called_once_with(
        test_base_file, model, FileIdentity.from_path(test_base_file), None, ()
    )


def test_readonly_loads_are_not_cached_by_default(test_base_file):
    first = KilnBaseModel.load_from_file(test_base_file, readonly=True)
    second = KilnBaseModel.load_from_file(test_base_file, readonly=True)

    assert not ModelCache.shared().enabled
    assert first is not second


def test_readonly_loads_are_cached_when_enabled(test_base_file, model_cache_enabled):
    first = KilnBaseModel.load_from_file(test_base_file, readonly=True)
    assert KilnBaseModel.load_from_file(test_base_file, readonly=True) is first

    test_base_file.write_text(test_base_file.read_text() + "\n")

    assert KilnBaseModel.load_from_file(test_base_file, readonly=True) is not first


def write_base_model_files(folder: Path, count: int) -> list[Path]:
    """Files of equal size, so each cached record counts the same bytes."""
    paths = [folder / f"model_{i}.kiln" for i in range(count)]
    for path in paths:
        path.write_text(
            json.dumps({"v": 1, "model_type": "kiln_base_model"}, ensure_ascii=False)
        )
    return paths


def install_shared_cache(
    monkeypatch, budget_bytes: int, enabled: bool = True
) -> ModelCache:
    cache = ModelCache(enabled=enabled, budget_bytes=budget_bytes)
    monkeypatch.setattr(ModelCache, "_shared_instance", cache)
    return cache


def test_readonly_load_evicts_least_recently_used(tmp_path, monkeypatch):
    paths = write_base_model_files(tmp_path, 3)
    # Each small record counts MIN_RECORD_BYTES: room for two, so the third load evicts the first.
    install_shared_cache(monkeypatch, int(2.5 * MIN_RECORD_BYTES))

    first, second, third = [
        KilnBaseModel.load_from_file(path, readonly=True) for path in paths
    ]

    assert KilnBaseModel.load_from_file(paths[1], readonly=True) is second
    assert KilnBaseModel.load_from_file(paths[2], readonly=True) is third
    assert KilnBaseModel.load_from_file(paths[0], readonly=True) is not first


def test_readonly_load_larger_than_budget_is_served_not_cached(tmp_path, monkeypatch):
    [path] = write_base_model_files(tmp_path, 1)
    install_shared_cache(monkeypatch, path.stat().st_size)

    first = KilnBaseModel.load_from_file(path, readonly=True)

    assert first.path == path
    assert KilnBaseModel.load_from_file(path, readonly=True) is not first
    assert ModelCache.shared().stats().records == 0


class Gate:
    """Holds the threads that reach `hold()` until the test calls `open()`."""

    def __init__(self) -> None:
        self.reached = threading.Event()
        self._opened = threading.Event()

    def hold(self) -> None:
        self.reached.set()
        assert self._opened.wait(5)

    def open(self) -> None:
        self._opened.set()


@dataclass
class ParseSpy:
    """Counts file parses; the first one calls `during_first_parse` before validating."""

    during_first_parse: Callable[[], None] = lambda: None
    parses: int = 0


@pytest.fixture
def parse_spy(monkeypatch) -> ParseSpy:
    spy = ParseSpy()
    validate = KilnBaseModel.__dict__["_validate_file_data"].__func__

    def counting_validate(cls, raw, path, parent, **kwargs):
        spy.parses += 1
        if spy.parses == 1:
            spy.during_first_parse()
        return validate(cls, raw, path, parent, **kwargs)

    monkeypatch.setattr(
        KilnBaseModel, "_validate_file_data", classmethod(counting_validate)
    )
    return spy


def watch_waits(cache: ModelCache, monkeypatch) -> threading.Event:
    """Set when a load starts waiting for another thread's load of the same file."""
    waiting = threading.Event()
    wait_for_load = cache.wait_for_load

    def signalling_wait(path: Path) -> bool:
        waiting.set()
        return wait_for_load(path)

    monkeypatch.setattr(cache, "wait_for_load", signalling_wait)
    return waiting


def race_two_loads(
    path: Path, cache: ModelCache, parse_spy: ParseSpy, monkeypatch
) -> tuple[Future, Future]:
    """Loads `path` readonly in two threads; the second blocks in `wait_for_load`
    while the first is parsing the file, and must be woken by its release."""
    gate = Gate()
    parse_spy.during_first_parse = gate.hold
    # Far longer than the checks below allow, so a release that doesn't wake the
    # waiter fails the test instead of passing once the wait times out.
    monkeypatch.setattr(model_cache_module, "LOAD_WAIT_TIMEOUT_SECONDS", 30.0)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(KilnBaseModel.load_from_file, path, readonly=True)
        assert gate.reached.wait(5)
        second = pool.submit(KilnBaseModel.load_from_file, path, readonly=True)
        # The waiter counts itself under the registry's lock and holds it until it
        # blocks, so once it's counted, the first load's release must notify it.
        deadline = time.monotonic() + 5
        while cache._load_waiters == 0:
            assert time.monotonic() < deadline
            time.sleep(0.001)
        gate.open()
        first.exception(timeout=5)
        second.exception(timeout=5)
    return first, second


def test_concurrent_readonly_loads_of_a_file_share_one_parse(
    test_base_file, model_cache_enabled, parse_spy, monkeypatch
):
    first, second = race_two_loads(
        test_base_file, model_cache_enabled, parse_spy, monkeypatch
    )

    assert first.result() is second.result()
    assert parse_spy.parses == 1
    assert model_cache_enabled._loading == {}


def test_load_waiting_on_a_failed_load_parses_the_file_itself(
    tmp_path, model_cache_enabled, parse_spy, monkeypatch
):
    path = tmp_path / "wrong_type.kiln"
    path.write_text(json.dumps({"v": 1, "model_type": "not_a_kiln_base_model"}))

    first, second = race_two_loads(path, model_cache_enabled, parse_spy, monkeypatch)

    for load in (first, second):
        with pytest.raises(ValueError, match="model type is incorrect"):
            load.result()
    assert parse_spy.parses == 2
    assert model_cache_enabled._loading == {}


def test_load_waiting_on_an_uncached_record_parses_the_file_itself(
    tmp_path, parse_spy, monkeypatch
):
    [path] = write_base_model_files(tmp_path, 1)
    cache = install_shared_cache(monkeypatch, budget_bytes=path.stat().st_size)

    first, second = race_two_loads(path, cache, parse_spy, monkeypatch)

    assert first.result() is not second.result()
    assert second.result().path == path
    assert parse_spy.parses == 2
    assert cache._loading == {}


def test_load_waiting_on_a_load_of_an_older_version_reads_the_file_again(
    test_base_file, model_cache_enabled, parse_spy, monkeypatch
):
    wait_for_load = model_cache_enabled.wait_for_load

    def rewrite_then_wait(path: Path) -> bool:
        # The first load has read the old version and is held in validation.
        path.write_text(
            json.dumps(
                {"v": 1, "model_type": "kiln_base_model", "id": "v2"},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        return wait_for_load(path)

    gate = Gate()
    parse_spy.during_first_parse = gate.hold
    monkeypatch.setattr(model_cache_enabled, "wait_for_load", rewrite_then_wait)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(KilnBaseModel.load_from_file, test_base_file, readonly=True)
        assert gate.reached.wait(5)
        second = pool.submit(
            KilnBaseModel.load_from_file, test_base_file, readonly=True
        )
        deadline = time.monotonic() + 5
        while model_cache_enabled._load_waiters == 0:
            assert time.monotonic() < deadline
            time.sleep(0.001)
        gate.open()

    assert first.result().id != "v2"
    assert second.result().id == "v2"
    assert parse_spy.parses == 2
    assert model_cache_enabled._loading == {}


def test_load_whose_wait_times_out_parses_the_file_itself(
    test_base_file, model_cache_enabled, parse_spy, monkeypatch
):
    monkeypatch.setattr(model_cache_module, "LOAD_WAIT_TIMEOUT_SECONDS", 0.01)
    wait_for_load = MagicMock(wraps=model_cache_enabled.wait_for_load)
    monkeypatch.setattr(model_cache_enabled, "wait_for_load", wait_for_load)
    gate = Gate()
    parse_spy.during_first_parse = gate.hold

    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(KilnBaseModel.load_from_file, test_base_file, readonly=True)
        assert gate.reached.wait(5)
        second = KilnBaseModel.load_from_file(test_base_file, readonly=True)
        assert parse_spy.parses == 2
        gate.open()

    assert first.result() is not second
    wait_for_load.assert_called_once_with(test_base_file)
    assert model_cache_enabled._loading == {}


def test_nested_load_of_a_file_being_loaded_parses_it_without_waiting(
    test_base_file, model_cache_enabled, parse_spy, monkeypatch
):
    waiting = watch_waits(model_cache_enabled, monkeypatch)
    claims_after_nested_load: list[dict[str, int]] = []

    def load_again() -> None:
        KilnBaseModel.load_from_file(test_base_file, readonly=True)
        claims_after_nested_load.append(dict(model_cache_enabled._loading))

    parse_spy.during_first_parse = load_again
    KilnBaseModel.load_from_file(test_base_file, readonly=True)

    assert not waiting.is_set()
    assert claims_after_nested_load == [
        {_cache_key(test_base_file): threading.get_ident()}
    ]
    assert parse_spy.parses == 2
    assert model_cache_enabled._loading == {}


@pytest.mark.parametrize(
    "cache_on, readonly",
    [(True, False), (False, True), (False, False)],
    ids=["editable", "readonly_cache_off", "editable_cache_off"],
)
def test_loads_the_cache_does_not_keep_never_claim_or_wait(
    test_base_file, monkeypatch, cache_on, readonly
):
    cache = install_shared_cache(monkeypatch, budget_bytes=1024**3, enabled=cache_on)
    claim_load = MagicMock(wraps=cache.claim_load)
    wait_for_load = MagicMock(wraps=cache.wait_for_load)
    monkeypatch.setattr(cache, "claim_load", claim_load)
    monkeypatch.setattr(cache, "wait_for_load", wait_for_load)

    KilnBaseModel.load_from_file(test_base_file, readonly=readonly)

    claim_load.assert_not_called()
    wait_for_load.assert_not_called()


def test_readonly_hit_never_claims_or_waits(
    test_base_file, model_cache_enabled, monkeypatch
):
    KilnBaseModel.load_from_file(test_base_file, readonly=True)
    claim_load = MagicMock(wraps=model_cache_enabled.claim_load)
    monkeypatch.setattr(model_cache_enabled, "claim_load", claim_load)

    KilnBaseModel.load_from_file(test_base_file, readonly=True)

    claim_load.assert_not_called()


def test_save_to_file_invalidates_cache(test_base_file, model_cache_enabled):
    # Create and save the model
    model = KilnBaseModel(path=test_base_file)

    # Set mock after to ignore any previous calls, we want to see save calls it
    model_cache_enabled.invalidate = MagicMock()
    model.save_to_file()

    # Check that the cache was invalidated. Might be called multiple times for setting props like path. but must be called at least once.
    model_cache_enabled.invalidate.assert_called_with(test_base_file)


def test_delete_invalidates_cache(tmp_path, model_cache_enabled):
    # Create and save the model
    file_path = tmp_path / "test.kiln"
    model = KilnBaseModel(path=file_path)
    model.save_to_file()

    # populate and check cache with readonly=True
    model = KilnBaseModel.load_from_file(file_path, readonly=True)
    cached_model = model_cache_enabled.get_model(
        file_path, KilnBaseModel, readonly=True
    )
    assert cached_model.id == model.id

    model_cache_enabled.invalidate = MagicMock()

    # Delete the model
    model.delete()

    # Check that the cache was invalidated
    model_cache_enabled.invalidate.assert_called_with(file_path)
    assert model_cache_enabled.get_model(file_path, KilnBaseModel) is None


def test_no_cache_when_readonly_false(test_base_file, model_cache_enabled):
    """Test that models are not cached when loaded with readonly=False."""
    model_cache_enabled.get_model = MagicMock(return_value=None)
    model_cache_enabled.set_model = MagicMock()

    # Load the model with readonly=False (default)
    model = KilnBaseModel.load_from_file(test_base_file, readonly=False)

    # Check that the cache was checked but NOT set
    model_cache_enabled.get_model.assert_called_once_with(
        test_base_file, KilnBaseModel, readonly=False
    )
    model_cache_enabled.set_model.assert_not_called()

    # Ensure the model is correctly loaded but not readonly
    assert model.v == 1
    assert model.path == test_base_file
    assert model._readonly is False


def test_load_from_file_with_cached_model(test_base_file, model_cache_enabled):
    # Set up the mock to return a cached model
    cached_model = KilnBaseModel(v=1, path=test_base_file)
    model_cache_enabled.get_model = MagicMock(return_value=cached_model)

    with patch("builtins.open", create=True) as mock_open:
        # Load the model
        model = KilnBaseModel.load_from_file(test_base_file)

        # Check that the cache was checked and the cached model was returned
        model_cache_enabled.get_model.assert_called_once_with(
            test_base_file, KilnBaseModel, readonly=False
        )
        assert model is cached_model

        # Assert that open was not called (we used the cached model, not file)
        mock_open.assert_not_called()


def test_from_id_and_parent_path(test_base_parented_file, model_cache_enabled):
    # Set up parent and children models
    parent = BaseParentExample.load_from_file(test_base_parented_file)

    child1 = DefaultParentedModel(parent=parent, name="Child1")
    child2 = DefaultParentedModel(parent=parent, name="Child2")
    child3 = DefaultParentedModel(parent=parent, name="Child3")

    # Save all children
    child1.save_to_file()
    child2.save_to_file()
    child3.save_to_file()

    # Test finding existing child by ID
    assert child2.id is not None  # Type safety
    found_child = DefaultParentedModel.from_id_and_parent_path(
        child2.id, test_base_parented_file
    )
    assert found_child is not None
    assert found_child.id == child2.id
    assert found_child.name == "Child2"
    assert found_child is not child2  # not same instance (deep copy)

    # Test non-existent ID returns None
    not_found = DefaultParentedModel.from_id_and_parent_path(
        "nonexistent", test_base_parented_file
    )
    assert not_found is None


def test_from_id_and_parent_path_with_cache(
    test_base_parented_file, model_cache_enabled, monkeypatch
):
    parent = BaseParentExample.load_from_file(test_base_parented_file)
    child = DefaultParentedModel(parent=parent, name="Child")
    child.save_to_file()
    assert child.id is not None and child.path is not None
    DefaultParentedModel.load_from_file(child.path, readonly=True)
    get_model_id = MagicMock(wraps=model_cache_enabled.get_model_id)
    model_cache_enabled.get_model_id = get_model_id
    parse_child = MagicMock(wraps=DefaultParentedModel._parse_validate_and_cache)
    monkeypatch.setattr(DefaultParentedModel, "_parse_validate_and_cache", parse_child)

    found_child = DefaultParentedModel.from_id_and_parent_path(
        child.id, test_base_parented_file
    )

    assert found_child is not None
    assert found_child.id == child.id
    get_model_id.assert_called_once_with(child.path, DefaultParentedModel)
    parse_child.assert_not_called()


def _replace_after_id_check(cache, path, replacement_json):
    """Make the cache's id check for `path` succeed, then swap the file's contents, as
    a sync can between the check and the load."""
    real_get_model_id = cache.get_model_id

    def get_model_id(child_path, model_type):
        child_id = real_get_model_id(child_path, model_type)
        if child_path == path:
            path.write_text(replacement_json)
        return child_id

    cache.get_model_id = get_model_id


@pytest.mark.parametrize("readonly", [True, False])
def test_from_id_and_parent_path_rejects_record_replaced_after_id_check(
    test_base_parented_file, model_cache_enabled, readonly
):
    parent = BaseParentExample.load_from_file(test_base_parented_file)
    child = DefaultParentedModel(parent=parent, name="Child")
    child.save_to_file()
    assert child.id is not None and child.path is not None
    DefaultParentedModel.load_from_file(child.path, readonly=True)
    replacement = child.model_copy(update={"id": "replacement-id", "name": "Other"})
    _replace_after_id_check(
        model_cache_enabled, child.path, replacement.model_dump_json()
    )

    found = DefaultParentedModel.from_id_and_parent_path(
        child.id, test_base_parented_file, readonly=readonly
    )

    assert found is None


@pytest.mark.parametrize("readonly", [True, False])
def test_from_ids_and_parent_path_keys_by_loaded_id(
    test_base_parented_file, model_cache_enabled, readonly
):
    parent = BaseParentExample.load_from_file(test_base_parented_file)
    child = DefaultParentedModel(parent=parent, name="Child")
    child.save_to_file()
    assert child.id is not None and child.path is not None
    DefaultParentedModel.load_from_file(child.path, readonly=True)
    replacement = child.model_copy(update={"id": "replacement-id", "name": "Other"})
    _replace_after_id_check(
        model_cache_enabled, child.path, replacement.model_dump_json()
    )

    found = DefaultParentedModel.from_ids_and_parent_path(
        {child.id}, test_base_parented_file, readonly=readonly
    )

    assert found == {}


def test_from_id_and_parent_path_without_parent():
    # Test with None parent_path
    not_found = DefaultParentedModel.from_id_and_parent_path("any-id", None)
    assert not_found is None


def test_from_id_and_parent_path_readonly(test_base_parented_file, model_cache_enabled):
    parent = BaseParentExample.load_from_file(test_base_parented_file)
    child = DefaultParentedModel(parent=parent, name="Child")
    child.save_to_file()
    assert child.id is not None and child.path is not None

    found = DefaultParentedModel.from_id_and_parent_path(
        child.id, test_base_parented_file, readonly=True
    )

    assert found is DefaultParentedModel.load_from_file(child.path, readonly=True)
    with pytest.raises(ReadOnlyMutationError):
        found.name = "Renamed"
    editable = DefaultParentedModel.from_id_and_parent_path(
        child.id, test_base_parented_file
    )
    assert editable is not None and editable is not found
    editable.name = "Renamed"


@pytest.mark.parametrize("readonly", [True, False])
def test_from_id_and_parent_path_caches_scanned_siblings_only_when_readonly(
    test_base_parented_file, model_cache_enabled, readonly
):
    parent = BaseParentExample.load_from_file(test_base_parented_file)
    children = [DefaultParentedModel(parent=parent, name=f"Child{i}") for i in range(3)]
    for child in children:
        child.save_to_file()

    assert (
        DefaultParentedModel.from_id_and_parent_path(
            "missing", test_base_parented_file, readonly=readonly
        )
        is None
    )

    cached_ids = [
        model_cache_enabled.get_model_id(child.path, DefaultParentedModel)
        for child in children
        if child.path is not None
    ]
    expected = [child.id for child in children] if readonly else [None] * 3
    assert cached_ids == expected


def test_from_ids_and_parent_path_basic(test_base_parented_file, model_cache_enabled):
    """Test basic functionality of from_ids_and_parent_path method"""
    # Set up parent and children models
    parent = BaseParentExample.load_from_file(test_base_parented_file)

    child1 = DefaultParentedModel(parent=parent, name="Child1")
    child2 = DefaultParentedModel(parent=parent, name="Child2")
    child3 = DefaultParentedModel(parent=parent, name="Child3")

    # Save all children
    child1.save_to_file()
    child2.save_to_file()
    child3.save_to_file()

    # Test finding multiple children by IDs
    assert child1.id is not None and child2.id is not None  # Type safety
    target_ids = {child1.id, child3.id}
    found_children = DefaultParentedModel.from_ids_and_parent_path(
        target_ids, test_base_parented_file
    )

    # Verify correct children were found
    assert len(found_children) == 2
    assert child1.id in found_children
    assert child3.id in found_children
    assert child2.id not in found_children

    # Verify the returned models have correct data
    assert found_children[child1.id].name == "Child1"
    assert found_children[child3.id].name == "Child3"

    # Verify they are not the same instances (deep copies)
    assert found_children[child1.id] is not child1
    assert found_children[child3.id] is not child3


def test_from_ids_and_parent_path_empty_list(test_base_parented_file):
    """Test from_ids_and_parent_path with empty ID list"""
    found_children = DefaultParentedModel.from_ids_and_parent_path(
        set(), test_base_parented_file
    )
    assert found_children == {}


def test_from_ids_and_parent_path_none_parent():
    """Test from_ids_and_parent_path with None parent_path"""
    found_children = DefaultParentedModel.from_ids_and_parent_path({"any-id"}, None)
    assert found_children == {}


def test_from_ids_and_parent_path_no_matches(
    test_base_parented_file, model_cache_enabled
):
    """Test from_ids_and_parent_path when no IDs match existing children"""
    # Set up parent and children models
    parent = BaseParentExample.load_from_file(test_base_parented_file)

    child1 = DefaultParentedModel(parent=parent, name="Child1")
    child1.save_to_file()

    # Test with non-existent IDs
    found_children = DefaultParentedModel.from_ids_and_parent_path(
        {"nonexistent1", "nonexistent2"}, test_base_parented_file
    )
    assert found_children == {}


def test_from_ids_and_parent_path_partial_matches(
    test_base_parented_file, model_cache_enabled
):
    """Test from_ids_and_parent_path when only some IDs match"""
    # Set up parent and children models
    parent = BaseParentExample.load_from_file(test_base_parented_file)

    child1 = DefaultParentedModel(parent=parent, name="Child1")
    child2 = DefaultParentedModel(parent=parent, name="Child2")

    # Save children
    child1.save_to_file()
    child2.save_to_file()

    # Test with mix of existing and non-existent IDs
    assert child1.id is not None and child2.id is not None  # Type safety
    target_ids = {child1.id, "nonexistent", child2.id, "another_nonexistent"}
    found_children = DefaultParentedModel.from_ids_and_parent_path(
        target_ids, test_base_parented_file
    )

    # Should only find the existing children
    assert len(found_children) == 2
    assert child1.id in found_children
    assert child2.id in found_children
    assert "nonexistent" not in found_children
    assert "another_nonexistent" not in found_children


def test_from_ids_and_parent_path_with_cache_fallback(
    test_base_parented_file, model_cache_enabled
):
    """Test from_ids_and_parent_path when cache returns None and needs to load file"""
    # Set up parent and child
    parent = BaseParentExample.load_from_file(test_base_parented_file)
    child = DefaultParentedModel(parent=parent, name="Child")
    child.save_to_file()

    # Mock cache to return None for get_model_id, forcing file load
    model_cache_enabled.get_model_id = MagicMock(return_value=None)

    # Test should still work by loading the file
    assert child.id is not None  # Type safety
    found_children = DefaultParentedModel.from_ids_and_parent_path(
        {child.id}, test_base_parented_file
    )

    assert len(found_children) == 1
    assert child.id in found_children
    assert found_children[child.id].name == "Child"

    # Verify cache was checked
    model_cache_enabled.get_model_id.assert_called()


def test_from_ids_and_parent_path_equivalent_to_individual_lookups(
    test_base_parented_file, model_cache_enabled
):
    """Test that from_ids_and_parent_path returns the same results as individual lookups"""
    # Set up parent and multiple children
    parent = BaseParentExample.load_from_file(test_base_parented_file)

    children = []
    for i in range(10):
        child = DefaultParentedModel(parent=parent, name=f"Child{i}")
        child.save_to_file()
        children.append(child)

    # Select 5 children to lookup
    target_ids = {
        child.id for child in children[::2] if child.id is not None
    }  # Every other child
    assert len(target_ids) == 5  # Ensure we have 5 children to test

    # Test bulk method
    bulk_results = DefaultParentedModel.from_ids_and_parent_path(
        target_ids, test_base_parented_file
    )

    # Test individual method
    individual_results = {}
    for target_id in target_ids:
        result = DefaultParentedModel.from_id_and_parent_path(
            target_id, test_base_parented_file
        )
        if result:
            individual_results[target_id] = result

    # Results should be equivalent
    assert len(bulk_results) == len(individual_results) == 5

    for target_id in target_ids:
        assert target_id in bulk_results
        assert target_id in individual_results

        # Compare the key attributes
        bulk_child = bulk_results[target_id]
        individual_child = individual_results[target_id]

        assert bulk_child.id == individual_child.id
        assert bulk_child.name == individual_child.name
        assert bulk_child.model_type == individual_child.model_type


# Not actually paid, but we want the "must be run manually" feature of the paid marker as this is very slow
@pytest.mark.paid
@pytest.mark.parametrize("num_children", [100, 1000, 2500, 5000])
def test_from_ids_and_parent_path_benchmark(
    test_base_parented_file, model_cache_enabled, num_children
):
    """Benchmark test for from_ids_and_parent_path method performance at scale"""
    # Set up parent and many children
    parent = BaseParentExample.load_from_file(test_base_parented_file)

    children = []
    for i in range(num_children):
        child = DefaultParentedModel(parent=parent, name=f"Child{i:05d}")
        child.save_to_file()
        children.append(child)

    # look up all children
    lookup_count = num_children
    target_ids = {child.id for child in children[:lookup_count] if child.id is not None}
    assert len(target_ids) == lookup_count

    # Benchmark the bulk method using manual timing
    def bulk_lookup():
        return DefaultParentedModel.from_ids_and_parent_path(
            target_ids, test_base_parented_file
        )

    # Run bulk method once and time it
    start_time = time.perf_counter()
    bulk_result = bulk_lookup()
    end_time = time.perf_counter()
    bulk_time = end_time - start_time

    # Verify we got the expected results
    assert len(bulk_result) == lookup_count

    # Calculate bulk method stats
    bulk_ops_per_second = lookup_count / bulk_time

    # Benchmark the individual lookup method using manual timing
    def individual_lookups():
        results = {}
        for target_id in target_ids:
            result = DefaultParentedModel.from_id_and_parent_path(
                target_id, test_base_parented_file
            )
            if result:
                results[target_id] = result
        return results

    # Run individual lookup method
    start_time = time.perf_counter()
    individual_result = individual_lookups()
    end_time = time.perf_counter()
    individual_time = end_time - start_time

    assert len(individual_result) == lookup_count
    individual_ops_per_second = lookup_count / individual_time

    # Calculate performance comparison
    speedup = individual_time / bulk_time
    time_savings_pct = (individual_time - bulk_time) / individual_time * 100

    # Use logging to display results (will show with -s flag or --log-cli-level=INFO)
    logger = logging.getLogger(__name__)
    logger.info(
        f"Benchmark results for {num_children} children, {lookup_count} lookups:"
    )
    logger.info(f"  Bulk method: {bulk_time:.4f}s ({bulk_ops_per_second:.2f} ops/sec)")
    logger.info(
        f"  Individual method: {individual_time:.4f}s ({individual_ops_per_second:.2f} ops/sec)"
    )
    logger.info(
        f"  Speedup: {speedup:.2f}x faster, {time_savings_pct:.1f}% time savings"
    )

    assert bulk_time > 0, "Bulk method should complete successfully"
    assert individual_time > 0, "Individual method should complete successfully"
    assert speedup >= 1.0, (
        f"Expected bulk method to be faster, but got {speedup:.2f}x speedup"
    )


class MockAdapter(BaseAdapter):
    """Implementation of BaseAdapter for testing"""

    async def _run(self, input, messages, **kwargs):
        return RunOutput(output="test output", intermediate_outputs=None), None

    def adapter_name(self) -> str:
        return "test"


@pytest.fixture
def base_task():
    return Task(name="test_task", instruction="test_instruction")


@pytest.fixture
def adapter(base_task):
    return MockAdapter(
        task=base_task,
        run_config=KilnAgentRunConfigProperties(
            model_name="test_model",
            model_provider_name="openai",
            prompt_id="simple_prompt_builder",
            structured_output_mode="json_schema",
        ),
    )


async def test_invoke_parsing_flow(adapter):
    # Mock dependencies
    mock_provider = MagicMock()
    mock_provider.parser = "test_parser"
    mock_provider.formatter = None
    mock_provider.reasoning_capable = False

    mock_parser = MagicMock()
    mock_parser.parse_output.return_value = RunOutput(
        output="parsed test output", intermediate_outputs={"key": "value"}
    )

    with (
        patch.object(adapter, "model_provider", return_value=mock_provider),
        patch(
            "kiln_ai.adapters.model_adapters.base_adapter.model_parser_from_id",
            return_value=mock_parser,
        ),
        patch("kiln_ai.adapters.model_adapters.base_adapter.Config") as mock_config,
    ):
        # Disable autosaving for this test
        mock_config.shared.return_value.autosave_runs = False
        mock_config.shared.return_value.user_id = "test_user_id"

        # Execute
        result = await adapter.invoke("test input")

        # Verify parsing occurred
        mock_parser.parse_output.assert_called_once()
        parsed_args = mock_parser.parse_output.call_args[1]
        assert isinstance(parsed_args["original_output"], RunOutput)
        assert parsed_args["original_output"].output == "test output"

        # Verify result contains parsed output
        assert isinstance(result, TaskRun)
        assert result.output.output == "parsed test output"
        assert result.intermediate_outputs == {"key": "value"}
        assert result.input == "test input"

        # Test with reasoning required, that we error if no reasoning is returned.
        # The underlying RuntimeError is wrapped in KilnRunError; check via
        # `.original` to confirm the original exception propagated.
        from kiln_ai.adapters.errors import KilnRunError

        mock_provider.reasoning_capable = True
        with pytest.raises(KilnRunError) as ei:
            await adapter.invoke("test input")
        assert isinstance(ei.value.original, RuntimeError)
        assert (
            str(ei.value.original)
            == "Reasoning is required for this model, but no reasoning was returned."
        )


async def test_invoke_parsing_flow_basic_no_reasoning(adapter):
    """Test for reasoning_optional_for_structured_output
    when reasoning is not required.
    This is a special case where we want to return the output as is.
    """
    # Mock dependencies
    mock_provider = MagicMock()
    mock_provider.parser = "test_parser"
    mock_provider.formatter = None
    mock_provider.reasoning_capable = False
    mock_provider.reasoning_optional_for_structured_output = True

    mock_parser = MagicMock()
    mock_parser.parse_output.return_value = RunOutput(
        output="parsed test output", intermediate_outputs={"key": "value"}
    )

    with (
        patch.object(adapter, "model_provider", return_value=mock_provider),
        patch(
            "kiln_ai.adapters.model_adapters.base_adapter.model_parser_from_id",
            return_value=mock_parser,
        ),
        patch("kiln_ai.adapters.model_adapters.base_adapter.Config") as mock_config,
    ):
        # Disable autosaving for this test
        mock_config.shared.return_value.autosave_runs = False
        mock_config.shared.return_value.user_id = "test_user_id"

        # Execute
        result = await adapter.invoke("test input")

        # Verify parsing occurred
        mock_parser.parse_output.assert_called_once()
        parsed_args = mock_parser.parse_output.call_args[1]
        assert isinstance(parsed_args["original_output"], RunOutput)
        assert parsed_args["original_output"].output == "test output"

        # Verify result contains parsed output
        assert isinstance(result, TaskRun)
        assert result.output.output == "parsed test output"
        assert result.intermediate_outputs == {"key": "value"}
        assert result.input == "test input"


async def test_invoke_parsing_flow_no_reasoning_with_structured_output(adapter):
    """Test for reasoning_optional_for_structured_output
    when reasoning is required but not provided, with structured output enabled.
    This is a special case where we don't want to error, but we want to return the output as is.
    """
    # Mock dependencies
    mock_provider = MagicMock()
    mock_provider.parser = "test_parser"
    mock_provider.formatter = None
    mock_provider.reasoning_capable = True
    mock_provider.reasoning_optional_for_structured_output = True

    mock_parser = MagicMock()
    mock_parser.parse_output.return_value = RunOutput(
        output="parsed test output", intermediate_outputs={"key": "value"}
    )

    with (
        patch.object(adapter, "model_provider", return_value=mock_provider),
        patch(
            "kiln_ai.adapters.model_adapters.base_adapter.model_parser_from_id",
            return_value=mock_parser,
        ),
        patch("kiln_ai.adapters.model_adapters.base_adapter.Config") as mock_config,
        patch.object(adapter, "has_structured_output", return_value=True),
    ):
        # Disable autosaving for this test
        mock_config.shared.return_value.autosave_runs = False
        mock_config.shared.return_value.user_id = "test_user_id"

        # Execute
        result = await adapter.invoke("test input")

        # Verify parsing occurred
        mock_parser.parse_output.assert_called_once()
        parsed_args = mock_parser.parse_output.call_args[1]
        assert isinstance(parsed_args["original_output"], RunOutput)
        assert parsed_args["original_output"].output == "test output"

        # Verify result contains parsed output
        assert isinstance(result, TaskRun)
        assert result.output.output == "parsed test output"
        assert result.intermediate_outputs == {"key": "value"}
        assert result.input == "test input"


async def test_invoke_parsing_flow_with_reasoning_and_structured_output(adapter):
    """Test for reasoning_optional_for_structured_output
    when reasoning is provided with structured output enabled.
    This is a special case where we want to return the output as is.
    """
    # Mock dependencies
    mock_provider = MagicMock()
    mock_provider.parser = "test_parser"
    mock_provider.formatter = None
    mock_provider.reasoning_capable = True
    mock_provider.reasoning_optional_for_structured_output = True

    mock_parser = MagicMock()
    mock_parser.parse_output.return_value = RunOutput(
        output="parsed test output", intermediate_outputs={"reasoning": "value"}
    )

    with (
        patch.object(adapter, "model_provider", return_value=mock_provider),
        patch(
            "kiln_ai.adapters.model_adapters.base_adapter.model_parser_from_id",
            return_value=mock_parser,
        ),
        patch("kiln_ai.adapters.model_adapters.base_adapter.Config") as mock_config,
        patch.object(adapter, "has_structured_output", return_value=True),
    ):
        # Disable autosaving for this test
        mock_config.shared.return_value.autosave_runs = False
        mock_config.shared.return_value.user_id = "test_user_id"

        # Execute
        result = await adapter.invoke("test input")

        # Verify parsing occurred
        mock_parser.parse_output.assert_called_once()
        parsed_args = mock_parser.parse_output.call_args[1]
        assert isinstance(parsed_args["original_output"], RunOutput)
        assert parsed_args["original_output"].output == "test output"

        # Verify result contains parsed output
        assert isinstance(result, TaskRun)
        assert result.output.output == "parsed test output"
        assert result.intermediate_outputs == {"reasoning": "value"}
        assert result.input == "test input"


# Readonly tests


class ReadonlyTestModel(KilnBaseModel):
    """Simple test model for readonly functionality."""

    name: str = "test"
    value: int = 42


def test_readonly_protection():
    """Test that readonly models raise exceptions when mutated."""
    model = ReadonlyTestModel(name="original", value=100)

    # Model should not be readonly initially
    assert model._readonly is False

    # Should be able to mutate non-readonly model
    model.name = "changed"
    model.value = 200
    assert model.name == "changed"
    assert model.value == 200

    # Mark as readonly
    model.mark_as_readonly()
    assert model._readonly is True

    # Should raise exception when trying to mutate readonly model
    with pytest.raises(ReadOnlyMutationError) as exc_info:
        model.name = "should_fail"
    assert "Cannot mutate readonly model" in str(exc_info.value)
    assert "name" in str(exc_info.value)

    with pytest.raises(ReadOnlyMutationError) as exc_info:
        model.value = 999
    assert "Cannot mutate readonly model" in str(exc_info.value)
    assert "value" in str(exc_info.value)


def test_mutable_copy():
    """Test that mutable_copy creates a mutable copy of readonly models."""
    model = ReadonlyTestModel(name="readonly_model", value=123)
    model.mark_as_readonly()

    # Create mutable copy
    mutable_copy = model.mutable_copy()

    # Copy should be mutable
    assert mutable_copy._readonly is False

    # Should be able to mutate the copy
    mutable_copy.name = "mutated_name"
    mutable_copy.value = 456
    assert mutable_copy.name == "mutated_name"
    assert mutable_copy.value == 456

    # Original should remain unchanged
    assert model.name == "readonly_model"
    assert model.value == 123
    assert model._readonly is True


def test_readonly_cache_integration(model_cache_enabled, tmp_path):
    """Test that cache integration properly marks models as readonly."""
    # Create a test model file
    test_file = tmp_path / "test_readonly.kiln"
    model = ReadonlyTestModel(name="cached_model", value=999)
    model.path = test_file
    model.save_to_file()

    # Load readonly model (should be cached and readonly)
    readonly_model = ReadonlyTestModel.load_from_file(test_file, readonly=True)
    assert readonly_model._readonly is True
    assert readonly_model.name == "cached_model"

    # Should be protected from mutation
    with pytest.raises(ReadOnlyMutationError):
        readonly_model.name = "should_fail"

    # Load mutable copy
    mutable_model = ReadonlyTestModel.load_from_file(test_file, readonly=False)
    assert mutable_model._readonly is False
    assert mutable_model.name == "cached_model"

    # Should be mutable
    mutable_model.name = "mutated"
    mutable_model.value = 777
    assert mutable_model.name == "mutated"
    assert mutable_model.value == 777

    # Readonly model should still be cached and unchanged
    cached_readonly = ReadonlyTestModel.load_from_file(test_file, readonly=True)
    assert cached_readonly._readonly is True
    assert cached_readonly.name == "cached_model"


# ============================================================================
# Tests for parent type validation when iterating children of a parent path
# ============================================================================


def test_invalid_parent_with_single_parent_type(tmp_path):
    """Loading children fails when parent path points to wrong model type (single parent case)."""
    # Create a project (wrong parent type)
    project_path = tmp_path / "project.kiln"
    project = Project(name="Test Project", path=project_path)
    project.save_to_file()

    # Try to load DefaultParentedModel children from a Project path
    # DefaultParentedModel expects BaseParentExample as parent, not Project
    # The error occurs when trying to load the parent as the wrong type
    with pytest.raises(
        ValueError, match="Cannot load from file because the model type is incorrect"
    ):
        list(DefaultParentedModel.iterate_children_paths_of_parent_path(project_path))


def test_invalid_parent_task_run_expects_task(tmp_path):
    """TaskRun children load the parent as Task; wrong model type fails like other single-parent models."""
    project_path = tmp_path / "project.kiln"
    project = Project(name="Test Project", path=project_path)
    project.save_to_file()

    with pytest.raises(ValidationError, match="validation error for Task"):
        list(TaskRun.iterate_children_paths_of_parent_path(project_path))


def test_valid_parent_type_single_parent(tmp_path):
    """Successfully loads children when parent type matches single expected type."""
    parent = BaseParentExample(path=tmp_path / BaseParentExample.base_filename())
    parent.save_to_file()

    child = DefaultParentedModel(parent=parent, name="Test Child")
    child.save_to_file()

    # Load children - should succeed since parent is correct type
    children = list(
        DefaultParentedModel.iterate_children_paths_of_parent_path(parent.path)
    )
    assert len(children) == 1
    assert children[0] == child.path


def test_iterate_children_paths_in_folder_does_not_load_parent(tmp_path):
    parent = BaseParentExample(path=tmp_path / BaseParentExample.base_filename())
    parent.save_to_file()
    child = DefaultParentedModel(parent=parent, name="Test Child")
    child.save_to_file()
    parent.path.unlink()

    assert list(DefaultParentedModel.iterate_children_paths_in_folder(tmp_path)) == [
        child.path
    ]
    assert (
        list(DefaultParentedModel.iterate_children_paths_in_folder(tmp_path / "none"))
        == []
    )


def test_task_run_children_only_under_task_path_with_parent_task_run_id(tmp_path):
    """TaskRun files live under the task; lineage uses parent_task_run_id, not nested folders."""
    output = TaskOutput(output="test output")

    task = Task(
        name="Test Task",
        instruction="Test instruction",
        path=tmp_path / "task.kiln",
        turn_mode=TurnMode.multiturn,
    )
    task.save_to_file()

    parent_run = TaskRun(input="parent input", output=output, parent=task)
    parent_run.save_to_file()

    nested_run = TaskRun(
        input="nested input",
        output=output,
        parent=task,
        parent_task_run_id=parent_run.id,
    )
    nested_run.save_to_file()

    children = list(TaskRun.iterate_children_paths_of_parent_path(task.path))
    assert len(children) == 2
    assert {p for p in children} == {parent_run.path, nested_run.path}


def test_valid_parent_type_task_as_parent_for_task_run(tmp_path):
    """TaskRun children can be listed from a Task path."""
    output = TaskOutput(output="test output")

    # Create a task
    task = Task(
        name="Test Task",
        instruction="Test instruction",
        path=tmp_path / "task.kiln",
    )
    task.save_to_file()

    # Create a TaskRun under the task
    task_run = TaskRun(input="test input", output=output, parent=task)
    task_run.save_to_file()

    # Load children of task - should succeed
    children = list(TaskRun.iterate_children_paths_of_parent_path(task.path))
    assert len(children) == 1
    assert children[0] == task_run.path


def test_invalid_parent_type_name_mismatch_task_run(tmp_path):
    """TaskRun parent path must load as Task."""
    wrong_parent_path = tmp_path / "wrong_parent.kiln"
    wrong_data = {
        "v": 1,
        "name": "Wrong Parent",
        "model_type": "project",
    }
    with open(wrong_parent_path, "w") as f:
        json.dump(wrong_data, f)

    with pytest.raises(ValidationError, match="validation error for Task"):
        list(TaskRun.iterate_children_paths_of_parent_path(wrong_parent_path))


def test_parent_loading_single_parent_type_fails_on_corrupt_file(tmp_path):
    """Single parent type loading fails when parent file is corrupt/invalid."""
    # Create a corrupt parent file
    corrupt_parent_path = tmp_path / "corrupt.kiln"
    with open(corrupt_parent_path, "w") as f:
        f.write("not valid json {{{")

    # The load_from_file call within iterate_children_paths_of_parent_path
    # will fail when trying to parse the corrupt JSON
    with pytest.raises(ValueError, match="Expecting value"):
        list(
            DefaultParentedModel.iterate_children_paths_of_parent_path(
                corrupt_parent_path
            )
        )


def test_parent_loading_task_run_fails_on_corrupt_file(tmp_path):
    corrupt_parent_path = tmp_path / "corrupt.kiln"
    with open(corrupt_parent_path, "w") as f:
        f.write("not valid json {{{")

    with pytest.raises(ValueError, match="Expecting value"):
        list(TaskRun.iterate_children_paths_of_parent_path(corrupt_parent_path))


def test_parent_loading_single_parent_nonexistent_file(tmp_path):
    """Single parent type loading fails when parent file doesn't exist."""
    nonexistent_path = tmp_path / "nonexistent.kiln"

    with pytest.raises(FileNotFoundError):
        list(
            DefaultParentedModel.iterate_children_paths_of_parent_path(nonexistent_path)
        )


def test_parent_loading_task_run_nonexistent_file(tmp_path):
    nonexistent_path = tmp_path / "nonexistent.kiln"

    with pytest.raises(FileNotFoundError):
        list(TaskRun.iterate_children_paths_of_parent_path(nonexistent_path))


def test_all_children_of_parent_path_single_parent_type(tmp_path):
    """all_children_of_parent_path works correctly for single parent type models."""
    parent = BaseParentExample(path=tmp_path / "parent.kiln")
    parent.save_to_file()

    child1 = DefaultParentedModel(parent=parent, name="Child1")
    child2 = DefaultParentedModel(parent=parent, name="Child2")
    child1.save_to_file()
    child2.save_to_file()

    children = DefaultParentedModel.all_children_of_parent_path(parent.path)
    assert len(children) == 2
    names = {child.name for child in children}
    assert names == {"Child1", "Child2"}


def write_unloadable_child(parent: BaseParentExample, dirname: str) -> Path:
    """Write a child file this build refuses to load, as a newer Kiln might produce.

    Uses a schema version above `max_schema_version`, the mechanism Kiln already has for
    "this file was written by a build you don't have".
    """
    assert parent.path is not None
    child_dir = parent.path.parent / "children" / dirname
    child_dir.mkdir(parents=True)
    child_file = child_dir / DefaultParentedModel.base_filename()
    child_file.write_text(
        json.dumps({"v": 99, "id": dirname, "model_type": "default_parented_model"})
    )
    return child_file


def test_all_children_with_errors_all_loadable(tmp_path):
    parent = BaseParentExample(path=tmp_path / "parent.kiln")
    parent.save_to_file()
    DefaultParentedModel(parent=parent, name="Child1").save_to_file()
    DefaultParentedModel(parent=parent, name="Child2").save_to_file()

    children, errors = DefaultParentedModel.all_children_of_parent_path_with_errors(
        parent.path
    )

    assert {child.name for child in children} == {"Child1", "Child2"}
    assert errors == []


def test_all_children_with_errors_one_bad_among_several(tmp_path):
    parent = BaseParentExample(path=tmp_path / "parent.kiln")
    parent.save_to_file()
    DefaultParentedModel(parent=parent, name="Child1").save_to_file()
    DefaultParentedModel(parent=parent, name="Child2").save_to_file()
    DefaultParentedModel(parent=parent, name="Child3").save_to_file()
    bad_path = write_unloadable_child(parent, "from_the_future")

    children, errors = DefaultParentedModel.all_children_of_parent_path_with_errors(
        parent.path
    )

    assert {child.name for child in children} == {"Child1", "Child2", "Child3"}
    assert [error.path for error in errors] == [bad_path]
    assert "Upgrade kiln to the latest version" in errors[0].message


def test_all_children_with_errors_all_bad(tmp_path):
    parent = BaseParentExample(path=tmp_path / "parent.kiln")
    parent.save_to_file()
    bad_paths = {
        write_unloadable_child(parent, "bad1"),
        write_unloadable_child(parent, "bad2"),
    }

    children, errors = DefaultParentedModel.all_children_of_parent_path_with_errors(
        parent.path
    )

    assert children == []
    assert {error.path for error in errors} == bad_paths
    assert all(error.message for error in errors)


def test_all_children_with_errors_no_children(tmp_path):
    parent = BaseParentExample(path=tmp_path / "parent.kiln")
    parent.save_to_file()

    assert DefaultParentedModel.all_children_of_parent_path_with_errors(
        parent.path
    ) == (
        [],
        [],
    )


def test_all_children_of_parent_path_still_raises_on_bad_child(tmp_path):
    """The fail-fast API keeps failing where the partial-load API returns partial results."""
    parent = BaseParentExample(path=tmp_path / "parent.kiln")
    parent.save_to_file()
    DefaultParentedModel(parent=parent, name="Child1").save_to_file()
    write_unloadable_child(parent, "from_the_future")

    with pytest.raises(ValueError, match="Upgrade kiln to the latest version"):
        DefaultParentedModel.all_children_of_parent_path(parent.path)

    children, errors = DefaultParentedModel.all_children_of_parent_path_with_errors(
        parent.path
    )
    assert [child.name for child in children] == ["Child1"]
    assert len(errors) == 1


def test_created_at_is_timezone_aware():
    model = KilnBaseModel()
    assert model.created_at.tzinfo is not None


def test_created_at_roundtrip_preserves_offset(tmp_path):
    model = KilnBaseModel(path=tmp_path / "test.kiln")
    model.save_to_file()

    raw_json = json.loads(model.path.read_text())
    raw_ts = raw_json["created_at"]
    assert raw_ts.endswith("Z") or "+" in raw_ts or "-" in raw_ts[10:]

    loaded = KilnBaseModel.load_from_file(model.path)
    assert loaded.created_at.tzinfo is not None
    assert loaded.created_at == model.created_at


def test_legacy_naive_json_loads_as_aware(tmp_path):
    model = KilnBaseModel(path=tmp_path / "test.kiln")
    model.save_to_file()

    raw_json = json.loads(model.path.read_text())
    raw_json["created_at"] = "2025-06-09T13:33:35.276927"
    model.path.write_text(json.dumps(raw_json))

    loaded = KilnBaseModel.load_from_file(model.path)
    assert loaded.created_at.tzinfo is not None
    assert loaded.created_at.year == 2025
    assert loaded.created_at.month == 6
    assert loaded.created_at.second == 35


def test_naive_assignment_normalized_via_validate_assignment():
    model = KilnBaseModel()
    naive = datetime.datetime(2024, 3, 15, 10, 30, 0)
    model.created_at = naive
    assert model.created_at.tzinfo is not None
    assert model.created_at.year == 2024
    assert model.created_at.month == 3
    assert model.created_at.hour == 10


def test_aware_datetime_preserved_on_load(tmp_path):
    model = KilnBaseModel(path=tmp_path / "test.kiln")
    model.save_to_file()

    raw_json = json.loads(model.path.read_text())
    raw_json["created_at"] = "2026-04-16T09:26:04.806292-04:00"
    model.path.write_text(json.dumps(raw_json))

    loaded = KilnBaseModel.load_from_file(model.path)
    assert loaded.created_at.tzinfo is not None
    assert loaded.created_at.utcoffset().total_seconds() == -4 * 3600
    assert loaded.created_at.hour == 9


def _project_with_tasks(folder: Path, task_count: int = 2) -> Project:
    project = Project(name="Parent", path=folder / Project.base_filename())
    project.save_to_file()
    for i in range(task_count):
        Task(name=f"Task{i}", instruction="Do it", parent=project).save_to_file()
    return project


@pytest.fixture
def project_with_tasks(tmp_path) -> Project:
    return _project_with_tasks(tmp_path)


def test_child_method_attaches_a_mutable_parent_to_mutable_children(
    project_with_tasks,
):
    parent = Project.load_from_file(project_with_tasks.path)
    tasks = parent.tasks()

    assert len(tasks) == 2
    assert all(task.cached_parent() is parent for task in tasks)


@pytest.mark.parametrize("parent_readonly", [False, True])
def test_child_method_gives_readonly_children_the_cached_readonly_parent(
    project_with_tasks, parent_readonly
):
    parent = Project.load_from_file(project_with_tasks.path, readonly=parent_readonly)
    tasks = parent.tasks(readonly=True)

    assert len(tasks) == 2
    for task in tasks:
        attached = task.cached_parent()
        assert attached is not None
        assert attached._readonly
        assert attached.path == project_with_tasks.path
        if not parent_readonly:
            assert attached is not parent


def test_child_method_mutable_children_of_readonly_parent_get_own_parent(
    project_with_tasks,
):
    parent = Project.load_from_file(project_with_tasks.path, readonly=True)
    tasks = parent.tasks()

    assert len(tasks) == 2
    for task in tasks:
        assert task.cached_parent() is None
        loaded_parent = task.parent
        assert loaded_parent is not None
        assert loaded_parent is not parent
        assert not loaded_parent._readonly


def test_mutable_load_of_a_cached_child_has_an_editable_parent(
    project_with_tasks, model_cache_enabled
):
    readonly_parent = Project.load_from_file(project_with_tasks.path, readonly=True)
    cached_task = readonly_parent.tasks(readonly=True)[0]
    assert cached_task.path is not None

    task = Task.load_from_file(cached_task.path)

    assert task.parent is not None
    assert not task.parent._readonly
    task.parent.name = "Edited"


def test_mutable_listing_after_a_readonly_listing_attaches_the_callers_parent(
    project_with_tasks, model_cache_enabled
):
    Project.load_from_file(project_with_tasks.path, readonly=True).tasks(readonly=True)
    parent = Project.load_from_file(project_with_tasks.path)

    tasks = parent.tasks()

    assert all(task.cached_parent() is parent for task in tasks)


# Characterization of the single-pass load: `load_from_file` must give the same
# result as validating first and assigning `parent` and `path` afterwards.

PLAYWRIGHT_PROJECT = Path(__file__).parents[4] / ".agents" / "playwright_project"


def _validate_then_assign_load(
    cls: type[KilnBaseModel],
    path: Path | str,
    readonly: bool = False,
    parent: KilnBaseModel | None = None,
) -> KilnBaseModel:
    """Reference loader: validate, then assign `parent` and `path`.

    Each assignment re-runs every model validator without the load context.
    """
    path = Path(path)
    with open(path, "r", encoding="utf-8") as file:
        parsed_json = json.loads(file.read())
    m = cls.model_validate(
        parsed_json, context={"loading_from_file": True, "source_dir": path.parent}
    )
    if not isinstance(m, cls):
        raise ValueError(f"Loaded model is not of type {cls.__name__}")
    m._loaded_from_file = True
    if parent is not None:
        m.parent = parent  # type: ignore[attr-defined]
    m.path = path
    if m.v > m.max_schema_version():
        raise ValueError("schema version is higher than the current version")
    if parsed_json["model_type"] != cls.type_name():
        raise ValueError("model type is incorrect")
    if readonly:
        m.mark_as_readonly()
    return m


def _validated_assign_load_parent(self: KilnParentedModel) -> KilnBaseModel | None:
    """Reference `load_parent`: attaches the parent with a validated assignment."""
    cached_parent = self.cached_parent()
    if cached_parent is not None:
        return cached_parent
    if self.path is None:
        return None
    parent_path = (
        self.path.parent.parent.parent / self.__class__.parent_type().base_filename()
    )
    if not parent_path.exists():
        return None
    loaded_parent = self.__class__.parent_type().load_from_file(parent_path)
    self.parent = loaded_parent
    return loaded_parent


@contextmanager
def _validate_then_assign_loading() -> Iterator[None]:
    with (
        patch.object(
            KilnBaseModel, "load_from_file", classmethod(_validate_then_assign_load)
        ),
        patch.object(KilnParentedModel, "load_parent", _validated_assign_load_parent),
    ):
        yield


def _load_outcome(load: Callable[[], KilnBaseModel]) -> tuple[str, Any]:
    try:
        return "loaded", load().model_dump()
    except Exception as e:
        return "raised", type(e)


def _reference_and_single_pass_outcomes(
    cls: type[KilnBaseModel],
    path: Path,
    load_parent: Callable[[], KilnBaseModel] | None = None,
) -> tuple[tuple[str, Any], tuple[str, Any]]:
    """Load `path` with the reference loader, then with `load_from_file`.

    `load_parent` runs under the same loader as the child it is passed to.
    """

    def load() -> KilnBaseModel:
        parent = load_parent() if load_parent is not None else None
        return cls.load_from_file(path, parent=parent)

    with _validate_then_assign_loading():
        reference = _load_outcome(load)
    return reference, _load_outcome(load)


def _datamodel_classes_by_type_name() -> dict[str, type[KilnBaseModel]]:
    classes: dict[str, type[KilnBaseModel]] = {}
    pending: list[type[KilnBaseModel]] = [KilnBaseModel]
    while pending:
        for subclass in pending.pop().__subclasses__():
            pending.append(subclass)
            module = subclass.__module__
            if module.startswith("kiln_ai.datamodel.") and ".test_" not in module:
                classes[subclass.type_name()] = subclass
    return classes


def _parent_loaders(
    cls: type[KilnBaseModel], path: Path
) -> list[Callable[[], KilnBaseModel] | None]:
    """No parent, plus a loader for the record's parent file when it has one."""
    loaders: list[Callable[[], KilnBaseModel] | None] = [None]
    if issubclass(cls, KilnParentedModel):
        parent_cls = cls.parent_type()
        parent_path = path.parent.parent.parent / parent_cls.base_filename()
        if parent_path.exists():
            loaders.append(lambda: parent_cls.load_from_file(parent_path))
    return loaders


def _first_file_of_type(root: Path, model_type: str, under: str = "") -> Path:
    for path in sorted(root.rglob("*.kiln")):
        in_scope = under in path.as_posix()
        if (
            in_scope
            and json.loads(path.read_text(encoding="utf-8"))["model_type"] == model_type
        ):
            return path
    raise AssertionError(f"No {model_type} file under {root} matching {under!r}")


@pytest.fixture
def playwright_project_copy(tmp_path) -> Path:
    assert PLAYWRIGHT_PROJECT.is_dir(), f"Missing fixture project {PLAYWRIGHT_PROJECT}"
    return Path(shutil.copytree(PLAYWRIGHT_PROJECT, tmp_path / "project"))


def test_single_pass_load_matches_validate_then_assign(playwright_project_copy):
    classes = _datamodel_classes_by_type_name()
    mismatches: list[str] = []
    not_loaded: list[str] = []
    loaded_types: set[str] = set()

    for path in sorted(playwright_project_copy.rglob("*.kiln")):
        cls = classes[json.loads(path.read_text(encoding="utf-8"))["model_type"]]
        for load_parent in _parent_loaders(cls, path):
            relative_path = path.relative_to(playwright_project_copy)
            case = f"{relative_path} (parent passed: {load_parent is not None})"
            reference, single_pass = _reference_and_single_pass_outcomes(
                cls, path, load_parent
            )
            if reference != single_pass:
                mismatches.append(case)
            if single_pass[0] == "loaded":
                loaded_types.add(cls.type_name())
            else:
                not_loaded.append(f"{case}: {single_pass[1].__name__}")

    assert mismatches == []
    assert not_loaded == []
    assert {
        "project",
        "task",
        "task_run",
        "eval",
        "eval_config",
        "eval_run",
        "document",
        "chunk_embeddings",
    } <= loaded_types


def _set_field(key: str, value: Any) -> Callable[[dict[str, Any]], None]:
    def mutate(data: dict[str, Any]) -> None:
        data[key] = value

    return mutate


def _break_repaired_output(data: dict[str, Any]) -> None:
    data["repair_instructions"] = "Fix it"
    data["repaired_output"] = {"output": "not json", "model_type": "task_output"}


@pytest.mark.parametrize(
    "model_type,under,mutate,parent_type,expected_error",
    [
        ("project", "", _set_field("model_type", "task"), None, ValueError),
        ("project", "", _set_field("v", 99), None, ValueError),
        ("task_run", "", _set_field("tags", ["has space"]), None, ValidationError),
        # Only the parent task's output schema rejects this repaired output.
        (
            "task_run",
            "Triage Ticket",
            _break_repaired_output,
            None,
            ValidationError,
        ),
        ("task_run", "", None, Project, ValidationError),
    ],
    ids=[
        "wrong_model_type",
        "newer_schema_version",
        "invalid_field",
        "fails_parent_schema",
        "parent_of_wrong_type",
    ],
)
def test_single_pass_load_matches_on_invalid_files(
    playwright_project_copy, model_type, under, mutate, parent_type, expected_error
):
    path = _first_file_of_type(playwright_project_copy, model_type, under)
    if mutate is not None:
        data = json.loads(path.read_text(encoding="utf-8"))
        mutate(data)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    cls = _datamodel_classes_by_type_name()[model_type]
    project_path = playwright_project_copy / Project.base_filename()
    load_parent = (
        (lambda: parent_type.load_from_file(project_path)) if parent_type else None
    )

    reference, single_pass = _reference_and_single_pass_outcomes(cls, path, load_parent)

    assert single_pass == ("raised", expected_error)
    assert reference == single_pass


def test_single_pass_load_runs_eval_current_config_migration(tmp_path):
    task = _project_with_tasks(tmp_path, task_count=1).tasks()[0]
    eval = Eval(
        name="Reference eval",
        parent=task,
        evaluation_data_type=EvalDataType.reference_answer,
        eval_set_filter_id="all",
        eval_configs_filter_id="high_rating",
        output_scores=[
            EvalOutputScore(name="accuracy", type=TaskOutputRatingType.pass_fail)
        ],
    )
    eval.save_to_file()
    first_created = datetime.datetime.now().astimezone()
    configs = [
        EvalConfig(
            parent=eval,
            name=f"Config {i}",
            model_name="gpt-4",
            model_provider="openai",
            config_type=EvalConfigType.g_eval,
            properties={"eval_steps": ["step1"]},
            created_at=first_created + datetime.timedelta(seconds=i),
        )
        for i in (1, 0)
    ]
    for config in configs:
        config.save_to_file()
    assert eval.path is not None and eval.current_config_id is None

    reference, single_pass = _reference_and_single_pass_outcomes(Eval, eval.path)

    assert single_pass[0] == "loaded"
    assert single_pass[1]["current_config_id"] == configs[1].id
    assert reference == single_pass


class ValidationRecord(KilnParentedModel):
    """Records the state its validator sees, once per validator run."""

    name: Optional[str] = None
    _seen: list[tuple[bool, Path | None, KilnBaseModel | None]] = PrivateAttr(
        default_factory=list
    )

    @classmethod
    def relationship_name(cls) -> str:
        return "records"

    @classmethod
    def parent_type(cls):
        return BaseParentExample

    @model_validator(mode="after")
    def record_validation(self, info: ValidationInfo) -> Self:
        self._seen.append((self.loaded_from_file(info), self.path, self.parent))
        return self


@pytest.fixture
def saved_validation_record(tmp_path) -> tuple[Path, Path]:
    """Paths of a saved `BaseParentExample` and of its `ValidationRecord` child."""
    parent = BaseParentExample(
        name="Parent", path=tmp_path / BaseParentExample.base_filename()
    )
    parent.save_to_file()
    record = ValidationRecord(parent=parent, name="Child")
    record.save_to_file()
    assert parent.path is not None and record.path is not None
    return parent.path, record.path


@pytest.mark.parametrize("pass_parent", [True, False])
def test_load_from_file_runs_model_validators_once(
    saved_validation_record, pass_parent
):
    parent_path, record_path = saved_validation_record
    loaded_parent = BaseParentExample.load_from_file(parent_path)

    loaded = ValidationRecord.load_from_file(
        record_path, parent=loaded_parent if pass_parent else None
    )

    assert len(loaded._seen) == 1
    seen_loaded_from_file, seen_path, seen_parent = loaded._seen[0]
    assert seen_loaded_from_file
    assert seen_path == record_path
    assert isinstance(seen_parent, BaseParentExample)
    assert seen_parent.path == parent_path
    assert (seen_parent is loaded_parent) == pass_parent
    assert loaded.cached_parent() is seen_parent


def test_mutable_cache_hit_attaches_parent_without_revalidating(
    saved_validation_record, model_cache_enabled
):
    parent_path, record_path = saved_validation_record
    ValidationRecord.load_from_file(record_path, readonly=True)
    caller_parent = BaseParentExample.load_from_file(parent_path)

    loaded = ValidationRecord.load_from_file(record_path, parent=caller_parent)

    assert len(loaded._seen) == 1
    assert loaded.cached_parent() is caller_parent


def test_readonly_path_and_parent_assignment_skip_validators(
    saved_validation_record, tmp_path
):
    parent_path, record_path = saved_validation_record
    record = ValidationRecord.load_from_file(record_path, readonly=True)
    other_parent = BaseParentExample.load_from_file(parent_path)

    record.path = str(tmp_path / "moved.kiln")
    record.parent = other_parent

    assert len(record._seen) == 1
    assert record.path == tmp_path / "moved.kiln"
    assert record.cached_parent() is other_parent
    with pytest.raises(ValidationError, match="Parent must be of type"):
        record.parent = KilnBaseModel()
    with pytest.raises(ReadOnlyMutationError):
        record.name = "renamed"


def test_mutable_path_assignment_still_validates(saved_validation_record, tmp_path):
    _, record_path = saved_validation_record
    record = ValidationRecord.load_from_file(record_path)

    record.path = tmp_path / "moved.kiln"

    assert len(record._seen) == 2


@pytest.mark.parametrize("warm_cache", [False, True])
def test_load_from_file_rejects_parent_of_wrong_type(
    saved_validation_record, model_cache_enabled, warm_cache
):
    _, record_path = saved_validation_record
    if warm_cache:
        ValidationRecord.load_from_file(record_path, readonly=True)

    with pytest.raises(ValidationError, match="Parent must be of type"):
        ValidationRecord.load_from_file(record_path, parent=KilnBaseModel())


@pytest.mark.parametrize("warm_cache", [False, True])
def test_load_from_file_rejects_parent_for_unparented_model(
    test_base_file, model_cache_enabled, warm_cache
):
    if warm_cache:
        KilnBaseModel.load_from_file(test_base_file, readonly=True)

    with pytest.raises(ValueError, match="has no parent"):
        KilnBaseModel.load_from_file(test_base_file, parent=KilnBaseModel())


@pytest.mark.parametrize("body", ["null", "[]", '"text"', "3"])
@pytest.mark.parametrize("cls", [Project, TaskRun, EvalConfig])
def test_single_pass_load_matches_on_non_object_json(tmp_path, cls, body):
    path = tmp_path / cls.base_filename()
    path.write_text(body)

    reference, single_pass = _reference_and_single_pass_outcomes(cls, path)

    assert single_pass[0] == "raised"
    assert reference == single_pass


@pytest.mark.parametrize("body", ["null", "[]", '"text"', "3"])
def test_load_from_file_rejects_non_object_json(tmp_path, body):
    path = tmp_path / Project.base_filename()
    path.write_text(body)

    with pytest.raises(ValidationError):
        Project.load_from_file(path)
