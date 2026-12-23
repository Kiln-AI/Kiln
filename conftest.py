import builtins
import os
import shutil
import socket
import sys
import uuid
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Iterator
from unittest.mock import MagicMock, patch

import pytest
from dotenv import load_dotenv
from kiln_ai.pytest_mock_files import MockFileFactoryMimeType
from kiln_ai.pytest_test_output import make_test_output_dir
from kiln_ai.utils.config import Config

# Harness Tuner has its own pytest root and conftest (app/harness-tuner), so this
# suite skips it. Its release launcher (app/harness-tuner/launcher) has no tuner
# dependencies and its tests stay here, where they also run on Windows.
collect_ignore = [
    str(path)
    for path in (Path(__file__).parent / "app" / "harness-tuner").iterdir()
    if path.name != "launcher"
]


if TYPE_CHECKING:
    from kiln_ai.datamodel.basemodel import KilnAttachmentModel
    from kiln_ai.datamodel.model_cache import ModelCache


@pytest.fixture(autouse=True)
def _litellm_per_test_setup() -> None:
    # Importing litellm costs several seconds, and pytest imports this conftest on
    # every invocation. Most test modules never touch litellm, so this only runs
    # once something else has already imported it. Skipping it is safe: with no
    # litellm import there are no cached HTTP clients to flush.
    #
    # The tradeoff is that litellm logging is configured no earlier than the first
    # test to run after litellm is in sys.modules. Two cases go unconfigured: a run
    # that never imports litellm at all, and a test that imports it partway through
    # its own body — this fixture has already run and returned by then, so that one
    # test executes with the "LiteLLM" logger at its default level and no
    # "ModelCalls" handler. Collection-time imports are covered, since pytest
    # imports every test module before running any test. Nothing depends on either
    # gap today.
    #
    # setup_litellm_logging resolves its log path here rather than at session
    # scope, so it reads whatever Config.settings_dir() returns at this moment.
    # Two vector-store test modules patch settings_dir to tmp_path via their own
    # autouse fixtures; this stays correct because pytest instantiates autouse
    # fixtures from the root conftest before module-level ones, so the real path
    # is what gets cached in the handler.
    litellm = sys.modules.get("litellm")
    if litellm is None:
        return

    from kiln_ai.utils.logging import setup_litellm_logging

    # Idempotent: returns immediately once a CustomLiteLLMLogger is registered.
    setup_litellm_logging("test_model_calls.log")
    litellm.in_memory_llm_clients_cache.flush_cache()


@pytest.fixture(autouse=True)
def skip_remote_model_list():
    """Set environment variable to skip remote model list fetching during tests"""
    os.environ["KILN_SKIP_REMOTE_MODEL_LIST"] = "true"
    yield
    # Clean up after the test
    if "KILN_SKIP_REMOTE_MODEL_LIST" in os.environ:
        del os.environ["KILN_SKIP_REMOTE_MODEL_LIST"]


@pytest.fixture(autouse=True)
def skip_models_dev(monkeypatch):
    """Turn off the models.dev load of every desktop app built in a test."""
    monkeypatch.setenv("KILN_SKIP_MODELS_DEV", "true")


@pytest.fixture(scope="session", autouse=True)
def load_env():
    load_dotenv()


# Reset Config singleton between tests to prevent state leakage
@pytest.fixture(autouse=True)
def reset_config():
    Config._shared_instance = None
    yield
    Config._shared_instance = None


# Give each test an empty Ollama tag cache, so tags one test stored never resolve
# another test's model IDs.
@pytest.fixture(autouse=True)
def fresh_ollama_tag_cache():
    ollama_tools = sys.modules.get("kiln_ai.adapters.ollama_tools")
    if ollama_tools is None:
        yield
        return
    with patch.object(ollama_tools, "_ollama_tag_cache", ollama_tools.OllamaTagCache()):
        yield


def _drop_shared_model_cache() -> None:
    # Importing kiln_ai.datamodel takes over a second, and some test runs never do.
    # Until something imports it, there is no shared cache to drop.
    model_cache_module = sys.modules.get("kiln_ai.datamodel.model_cache")
    if model_cache_module is not None:
        model_cache_module.ModelCache._shared_instance = None


@pytest.fixture(autouse=True)
def reset_model_cache() -> Iterator[None]:
    """Each test starts with the library default: a fresh shared cache, turned off."""
    _drop_shared_model_cache()
    yield
    _drop_shared_model_cache()


@pytest.fixture
def model_cache_enabled() -> Iterator["ModelCache"]:
    """Installs a fresh shared cache, turned on as the app hosts run it, for one test.

    Its budget is a fixed 1 GiB rather than a share of the machine's RAM, so whether a
    test sees evictions doesn't depend on where it runs.
    """
    from kiln_ai.datamodel.model_cache import ModelCache

    previous = ModelCache._shared_instance
    cache = ModelCache(enabled=True, budget_bytes=1024**3)
    ModelCache._shared_instance = cache
    yield cache
    ModelCache._shared_instance = previous


@pytest.fixture
def count_code_compiles() -> Callable[[str], AbstractContextManager[list[str]]]:
    """Counts compiles of user code (code tools, code judges) by the shared validator.

    `with count_code_compiles("<code_eval>") as compiles:` records one entry per
    compile of a source with that filename while the block runs.
    """

    @contextmanager
    def counting(filename: str) -> Iterator[list[str]]:
        compiles: list[str] = []
        real_compile = builtins.compile

        def counting_compile(source: Any, name: Any, *args: Any, **kwargs: Any) -> Any:
            if name == filename:
                compiles.append(name)
            return real_compile(source, name, *args, **kwargs)

        with patch(
            "kiln_ai.datamodel.code_validation.compile", counting_compile, create=True
        ):
            yield compiles

    return counting


@pytest.fixture
def evict_large_values(model_cache_enabled: "ModelCache") -> Callable[[], None]:
    """Drops the large values of every record in the test's cache, keeping the records.

    That is what memory pressure does first. Reading a large field afterwards re-reads
    the record's file.
    """

    def evict() -> None:
        with model_cache_enabled._lock:
            for key in list(model_cache_enabled._loaded):
                model_cache_enabled._drop_large_values(key)

    return evict


@pytest.fixture
def large_field_restores() -> Iterator[MagicMock]:
    """Counts the times a cached record re-reads its file to get its large fields back."""
    from kiln_ai.datamodel import lazy_fields

    with patch.object(lazy_fields, "_restore", wraps=lazy_fields._restore) as spy:
        yield spy


@pytest.fixture
def unreachable_url() -> Iterator[str]:
    """A localhost URL where nothing answers for the whole test: a connection
    to it is refused, and no other test can serve on its port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        # Bound but never listening: connects are refused, and the port stays taken.
        sock.bind(("127.0.0.1", 0))
        yield f"http://127.0.0.1:{sock.getsockname()[1]}"


# mock out the settings path so we don't clobber the user's actual settings during tests
@pytest.fixture(autouse=True)
def use_temp_settings_dir(tmp_path):
    with patch.object(
        Config, "settings_path", return_value=str(tmp_path / "settings.yaml")
    ):
        yield


def pytest_addoption(parser):
    parser.addoption(
        "--runpaid",
        action="store_true",
        default=False,
        help="run tests that make paid API calls",
    )
    parser.addoption(
        "--runprerelease",
        action="store_true",
        default=False,
        help=(
            "run only the curated pre-release smoke tests "
            "(tests marked @pytest.mark.prerelease). Implies --runpaid for those tests."
        ),
    )
    parser.addoption(
        "--runslow",
        action="store_true",
        default=False,
        help="run slow tests",
    )
    parser.addoption(
        "--runsinglewithoutchecks",
        action="store_true",
        default=False,
        help="if testing a single test, don't check for skips like runpaid",
    )
    parser.addoption(
        "--ollama",
        action="store_true",
        default=False,
        help="run tests that use ollama server",
    )


def is_single_manual_test(config, items) -> bool:
    # Check if we're running manually (eg, in vscode)
    if not config.getoption("--runsinglewithoutchecks"):
        return False

    if len(items) == 1:
        return True
    if len(items) == 0:
        return False

    # Check if all of the items are the same prefix, expluding a.b.c[param]
    # This is still a 'single test' for the purposes of this flag
    prefix = items[0].name.split("[")[0] + "["
    for item in items:
        if not item.name.startswith(prefix):
            return False
    return True


def pytest_collection_modifyitems(config, items):
    # Always run test if it's a single test manually invoked
    if is_single_manual_test(config, items):
        return

    # --runprerelease runs only tests tagged @pytest.mark.prerelease and
    # implicitly enables paid for those (prerelease tests are a curated subset
    # of paid tests). Everything else gets skipped.
    if config.getoption("--runprerelease"):
        skip_non_prerelease = pytest.mark.skip(
            reason="--runprerelease only runs tests marked @pytest.mark.prerelease"
        )
        for item in items:
            if "prerelease" not in item.keywords:
                item.add_marker(skip_non_prerelease)
        return

    # Mark tests that use paid services as skipped unless --runpaid is passed
    if not config.getoption("--runpaid"):
        skip_paid = pytest.mark.skip(reason="need --runpaid option to run")
        for item in items:
            if "paid" in item.keywords:
                item.add_marker(skip_paid)

    # Mark tests that use slow services as skipped unless --runslow is passed
    if not config.getoption("--runslow"):
        skip_slow = pytest.mark.skip(reason="need --runslow option to run")
        for item in items:
            if "slow" in item.keywords:
                item.add_marker(skip_slow)

    # Mark tests that use ollama server as skipped unless --ollama is passed
    if not config.getoption("--ollama"):
        skip_ollama = pytest.mark.skip(reason="need --ollama option to run")
        for item in items:
            if "ollama" in item.keywords:
                item.add_marker(skip_ollama)


@pytest.fixture
def test_output_dir(request: pytest.FixtureRequest) -> Path:
    return make_test_output_dir(request)


@pytest.fixture
def test_data_dir() -> Path:
    """
    The directory that contains test files with various mime types.
    """
    return Path(__file__).parent / "libs" / "core" / "tests" / "assets"


@pytest.fixture
def mock_file_factory(
    tmp_path, test_data_dir
) -> Callable[[MockFileFactoryMimeType], Path]:
    """
    Create a mock file factory that creates a mock file for the given mime type.
    The file is copied to the tmp path so it is safe to alter it without contaminating the original file.
    """

    def create_file(mime_type: MockFileFactoryMimeType) -> Path:
        match mime_type:
            # document
            case MockFileFactoryMimeType.PDF:
                filename = test_data_dir / "document_paper.pdf"
            case MockFileFactoryMimeType.CSV:
                filename = test_data_dir / "document_people.csv"
            case MockFileFactoryMimeType.TXT:
                filename = test_data_dir / "document_ice_cubes.txt"
            case MockFileFactoryMimeType.HTML:
                filename = test_data_dir / "document_ice_cubes.html"
            case MockFileFactoryMimeType.MD:
                filename = test_data_dir / "document_ice_cubes.md"

            # images
            case MockFileFactoryMimeType.PNG:
                filename = test_data_dir / "image_kodim23.png"
            case MockFileFactoryMimeType.JPG:
                filename = test_data_dir / "image_nasa.jpg"
            case MockFileFactoryMimeType.JPEG:
                filename = test_data_dir / "image_nasa.jpeg"

            # audio
            case MockFileFactoryMimeType.OGG:
                filename = test_data_dir / "audio_ice_cubes.ogg"
            case MockFileFactoryMimeType.MP3:
                filename = test_data_dir / "audio_ice_cubes.mp3"
            case MockFileFactoryMimeType.WAV:
                filename = test_data_dir / "audio_ice_cubes.wav"

            # video
            case MockFileFactoryMimeType.MP4:
                filename = test_data_dir / "video_tv_bars.mp4"
            case MockFileFactoryMimeType.MOV:
                filename = test_data_dir / "video_tv_bars.mov"

            case _:
                raise ValueError(f"No test file found for mime type: {mime_type}")

        # copy the file to the tmp path to avoid test contamination of the original file
        path_copy = tmp_path / f"{uuid.uuid4()!s}.{filename.suffix}"
        shutil.copy(filename, path_copy)

        return path_copy

    return create_file


@pytest.fixture
def mock_attachment_factory(mock_file_factory):
    """
    Create a mock attachment factory that creates a mock attachment for the given mime type.
    The attachment is created from the mock file factory.
    """

    def create_attachment(
        mime_type: MockFileFactoryMimeType,
        text: str | None = None,
    ) -> "KilnAttachmentModel":
        from kiln_ai.datamodel.basemodel import KilnAttachmentModel

        if text is not None:
            return KilnAttachmentModel.from_data(text, mime_type)

        path = mock_file_factory(mime_type)
        return KilnAttachmentModel.from_file(path)

    return create_attachment
