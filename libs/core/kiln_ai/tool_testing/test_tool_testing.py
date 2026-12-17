"""Behavioral tests for the ``kiln`` test shim (functional spec §5/§6).

These tests exercise the shipped pytest plugin the same way an author would: the
plugin is auto-loaded via the ``pytest11`` entry point, so the synthetic ``kiln``
modules are already installed and the ``kiln_tools`` fixture is available.
"""

from __future__ import annotations

import asyncio
import importlib
import sys
import textwrap
from pathlib import Path
from typing import Any, Iterator

import pytest

from kiln_ai.sandbox import tools_surface
from kiln_ai.tool_testing.fake_bridge import FakeToolBridge, RecordedToolCall


class TestPluginInstall:
    def test_kiln_modules_installed_at_plugin_load(self) -> None:
        # pytest_configure (plugin load) installed these before any collection.
        assert "kiln" in sys.modules
        assert "kiln.tools" in sys.modules
        assert "kiln.async_tools" in sys.modules

    def test_from_kiln_import_tools_resolves(self) -> None:
        # This is the import a tool.py does at its top level.
        from kiln import async_tools, tools

        assert tools is sys.modules["kiln.tools"]
        assert async_tools is sys.modules["kiln.async_tools"]

    def test_exception_classes_are_the_runtime_classes(self) -> None:
        from kiln import async_tools, tools

        # A test catching kiln.tools.ToolCallError catches the same class the
        # runtime (sandbox) raises — one definition, shared surface.
        assert tools.ToolCallError is tools_surface.ToolCallError
        assert tools.ToolNotAllowed is tools_surface.ToolNotAllowed
        assert tools.ToolTimeout is tools_surface.ToolTimeout
        # sync and async modules expose the identical classes
        assert async_tools.ToolCallError is tools.ToolCallError
        assert async_tools.ToolNotAllowed is tools.ToolNotAllowed
        assert async_tools.ToolTimeout is tools.ToolTimeout


class TestSetReplies:
    def test_static_reply_returned_verbatim(self, kiln_tools: FakeToolBridge) -> None:
        from kiln import tools

        kiln_tools.set("get_user", '{"id": 1234, "name": "Alice"}')
        assert tools.get_user(id=1234) == '{"id": 1234, "name": "Alice"}'

    def test_callable_reply_receives_kwargs(self, kiln_tools: FakeToolBridge) -> None:
        import json

        from kiln import tools

        kiln_tools.set("list_jobs", lambda **kw: json.dumps(sorted(kw["ids"])))
        assert tools.list_jobs(ids=["b", "a"]) == '["a", "b"]'

    def test_calls_recorded_with_arguments(self, kiln_tools: FakeToolBridge) -> None:
        from kiln import tools

        kiln_tools.set("get_user", "ok")
        tools.get_user(id=7, verbose=True)
        assert kiln_tools.calls == [
            RecordedToolCall(name="get_user", arguments={"id": 7, "verbose": True})
        ]
        assert kiln_tools.calls[0].name == "get_user"

    def test_set_rejects_non_str_non_callable(self, kiln_tools: FakeToolBridge) -> None:
        with pytest.raises(TypeError, match="must be a str or a callable"):
            kiln_tools.set("bad", 123)  # type: ignore[arg-type]

    def test_callable_returning_non_str_raises(
        self, kiln_tools: FakeToolBridge
    ) -> None:
        from kiln import tools

        kiln_tools.set("bad", lambda **kw: 123)  # type: ignore[return-value,arg-type]
        with pytest.raises(TypeError, match="must return a str"):
            tools.bad()


class TestErrors:
    def test_set_error_raises_that_exception(self, kiln_tools: FakeToolBridge) -> None:
        from kiln.tools import ToolCallError

        boom = ToolCallError(tool="explode", message="kaboom", raw="raw-output")
        kiln_tools.set_error("explode", boom)
        with pytest.raises(ToolCallError) as exc_info:
            from kiln import tools

            tools.explode()
        assert exc_info.value is boom
        assert exc_info.value.tool == "explode"
        assert exc_info.value.message == "kaboom"
        assert exc_info.value.raw == "raw-output"

    def test_set_error_supports_all_three_types(
        self, kiln_tools: FakeToolBridge
    ) -> None:
        from kiln import tools
        from kiln.tools import ToolNotAllowed, ToolTimeout

        kiln_tools.set_error("slow", ToolTimeout(tool="slow", message="too slow"))
        kiln_tools.set_error("nope", ToolNotAllowed(tool="nope", message="denied"))
        with pytest.raises(ToolTimeout):
            tools.slow()
        with pytest.raises(ToolNotAllowed):
            tools.nope()

    def test_set_error_rejects_non_exception(self, kiln_tools: FakeToolBridge) -> None:
        with pytest.raises(TypeError, match="must be an exception instance"):
            kiln_tools.set_error("x", "not an exception")  # type: ignore[arg-type]

    def test_unregistered_name_raises_tool_not_allowed(
        self, kiln_tools: FakeToolBridge
    ) -> None:
        from kiln import tools
        from kiln.tools import ToolNotAllowed

        with pytest.raises(ToolNotAllowed) as exc_info:
            tools.never_registered(x=1)
        assert exc_info.value.tool == "never_registered"
        # still recorded so authors can inspect the attempted call
        assert kiln_tools.calls[0].name == "never_registered"

    def test_positional_args_on_registered_tool_raise_tool_call_error(
        self, kiln_tools: FakeToolBridge
    ) -> None:
        from kiln import tools
        from kiln.tools import ToolCallError

        kiln_tools.set("add", "3")
        with pytest.raises(ToolCallError, match="keyword arguments"):
            tools.add(1, 2)

    def test_positional_on_unregistered_name_still_not_allowed(
        self, kiln_tools: FakeToolBridge
    ) -> None:
        # Mirrors the runtime's test_positional_on_nonsense_name_still_not_allowed:
        # the not-allowed check precedes the positional-args check, so an unknown
        # tool raises ToolNotAllowed regardless of how it was called.
        from kiln import tools
        from kiln.tools import ToolNotAllowed

        with pytest.raises(ToolNotAllowed):
            tools.bad_tool(1, 2)


class TestListTools:
    def test_list_tools_returns_declarations(self, kiln_tools: FakeToolBridge) -> None:
        from kiln import tools

        kiln_tools.set(
            "get_user",
            "{}",
            declaration={"description": "Get a user", "parameters": {"id": "int"}},
        )
        kiln_tools.set_error(
            "explode", tools.ToolCallError(tool="explode", message="x")
        )
        listed = tools.list_tools()
        by_name = {d["name"]: d for d in listed}
        assert set(by_name) == {"get_user", "explode"}
        assert by_name["get_user"]["description"] == "Get a user"
        assert by_name["get_user"]["parameters"] == {"id": "int"}

    async def test_async_list_tools(self, kiln_tools: FakeToolBridge) -> None:
        from kiln import async_tools

        kiln_tools.set("get_user", "{}")
        listed = await async_tools.list_tools()
        assert [d["name"] for d in listed] == ["get_user"]


class TestAsyncTools:
    async def test_async_tools_under_gather(self, kiln_tools: FakeToolBridge) -> None:
        from kiln import async_tools

        kiln_tools.set("a", lambda **kw: f"a:{kw['v']}")
        kiln_tools.set("b", lambda **kw: f"b:{kw['v']}")

        results = await asyncio.gather(
            async_tools.a(v=1),
            async_tools.b(v=2),
        )
        assert set(results) == {"a:1", "b:2"}
        # both calls were routed through the same registry / call log
        assert {c.name for c in kiln_tools.calls} == {"a", "b"}

    async def test_async_and_sync_share_registry(
        self, kiln_tools: FakeToolBridge
    ) -> None:
        from kiln import async_tools, tools

        kiln_tools.set("shared", "same-reply")
        assert tools.shared() == "same-reply"
        assert await async_tools.shared() == "same-reply"


class TestAutoReset:
    # These two tests assert the fixture resets registry + call log per test.
    def test_auto_reset_first(self, kiln_tools: FakeToolBridge) -> None:
        assert kiln_tools.calls == []
        from kiln import tools

        kiln_tools.set("leaky", "value")
        tools.leaky()
        assert len(kiln_tools.calls) == 1

    def test_auto_reset_second(self, kiln_tools: FakeToolBridge) -> None:
        # Nothing from the previous test leaked in.
        assert kiln_tools.calls == []
        from kiln import tools
        from kiln.tools import ToolNotAllowed

        with pytest.raises(ToolNotAllowed):
            tools.leaky()


# Sample tool.py source: does `from kiln import tools` at the top level (must
# resolve at import time) and calls a nested tool inside run().
_SAMPLE_TOOL_SOURCE = textwrap.dedent(
    """\
    import json
    from kiln import tools

    def run(job_ids):
        user = json.loads(tools.get_user(id=1234))
        jobs = json.loads(tools.list_jobs(ids=job_ids))
        return json.dumps({"name": user["name"], "jobs": jobs})
    """
)


@pytest.fixture
def sample_tool_module(tmp_path: Path) -> Iterator[Any]:
    """Write a sample tool.py, import it as `tool`, clean up sys.modules after."""
    (tmp_path / "tool.py").write_text(_SAMPLE_TOOL_SOURCE, encoding="utf-8")
    sys.path.insert(0, str(tmp_path))
    sys.modules.pop("tool", None)
    try:
        # Top-level `from kiln import tools` resolves here — the whole point of
        # installing the surface at plugin load rather than in a fixture.
        module = importlib.import_module("tool")
        yield module
    finally:
        sys.modules.pop("tool", None)
        sys.path.remove(str(tmp_path))


class TestEndToEnd:
    def test_sample_tool_py_imports_and_runs(
        self, kiln_tools: FakeToolBridge, sample_tool_module: Any
    ) -> None:
        import json

        kiln_tools.set("get_user", '{"id": 1234, "name": "Alice"}')
        kiln_tools.set("list_jobs", lambda **kw: json.dumps(sorted(kw["ids"])))

        out = sample_tool_module.run(job_ids=["b", "a"])

        parsed = json.loads(out)
        assert parsed == {"name": "Alice", "jobs": ["a", "b"]}
        # call assertions, in order
        assert [c.name for c in kiln_tools.calls] == ["get_user", "list_jobs"]
        assert kiln_tools.calls[0].arguments == {"id": 1234}
        assert kiln_tools.calls[1].arguments == {"ids": ["b", "a"]}

    def test_sample_tool_py_unknown_tool_raises(
        self, kiln_tools: FakeToolBridge, sample_tool_module: Any
    ) -> None:
        from kiln.tools import ToolNotAllowed

        # get_user is registered but list_jobs is not: the second call raises.
        kiln_tools.set("get_user", '{"id": 1234, "name": "Alice"}')
        with pytest.raises(ToolNotAllowed):
            sample_tool_module.run(job_ids=["a"])


class TestDocuments:
    def test_documents_module_installed(self) -> None:
        from kiln import async_documents, documents

        assert documents is sys.modules["kiln.documents"]
        assert async_documents is sys.modules["kiln.async_documents"]
        assert documents.DocumentError is tools_surface.DocumentError
        assert async_documents.DocumentError is tools_surface.DocumentError

    def test_set_document_is_listed_and_read(self, kiln_tools: FakeToolBridge) -> None:
        from kiln import documents

        kiln_tools.set_document("d1", "first", tags=["a"])
        kiln_tools.set_document("d2", "second", name="Second", tags=["b"])

        assert [d["id"] for d in documents.list()] == ["d1", "d2"]
        assert [d["name"] for d in documents.list(tags="b")] == ["Second"]
        assert documents.read("d2") == "second"

    def test_missing_document_raises(self, kiln_tools: FakeToolBridge) -> None:
        from kiln import documents

        with pytest.raises(documents.DocumentError, match="set_document"):
            documents.read("missing")

    def test_reset_clears_documents(self, kiln_tools: FakeToolBridge) -> None:
        from kiln import documents

        kiln_tools.set_document("d1", "first")
        kiln_tools.reset()

        assert documents.list() == []

    def test_read_many_returns_texts_by_id(self, kiln_tools: FakeToolBridge) -> None:
        from kiln import documents

        kiln_tools.set_document("d1", "first")
        kiln_tools.set_document("d2", "second")

        assert documents.read_many(["d2", "d1"]) == {"d2": "second", "d1": "first"}

    def test_read_many_is_all_or_nothing(self, kiln_tools: FakeToolBridge) -> None:
        from kiln import documents

        kiln_tools.set_document("d1", "first")

        with pytest.raises(documents.DocumentError, match="'missing'"):
            documents.read_many(["d1", "missing"])

    def test_read_many_rejects_a_single_string(
        self, kiln_tools: FakeToolBridge
    ) -> None:
        from kiln import documents

        with pytest.raises(TypeError, match="use read"):
            documents.read_many("d1")

    def test_tags_must_be_strings(self, kiln_tools: FakeToolBridge) -> None:
        from kiln import documents

        with pytest.raises(TypeError, match="tags must be strings"):
            documents.list(tags=["a", 1])

    def test_read_many_failures_match_the_runtime_message(
        self, kiln_tools: FakeToolBridge
    ) -> None:
        from kiln import documents

        kiln_tools.set_document("d1", "first")

        with pytest.raises(documents.DocumentError) as raised:
            documents.read_many(["d1", "m1", "m2", "m1"])

        message = raised.value.message
        assert message.startswith("2 of 3 documents could not be read.")
        assert message.count("'m1'") == 2  # its own message names it twice

    def test_a_document_without_text_is_listed_but_not_read(
        self, kiln_tools: FakeToolBridge
    ) -> None:
        from kiln import documents

        kiln_tools.set_document("scan", None, mime_type="application/pdf")

        assert [d["id"] for d in documents.list()] == ["scan"]
        with pytest.raises(documents.DocumentError, match="no extraction yet"):
            documents.read("scan")

    def test_one_tag_may_be_a_string(self, kiln_tools: FakeToolBridge) -> None:
        from kiln import documents

        kiln_tools.set_document("d1", "first", tags="invoice")
        kiln_tools.set_document("d2", "second", tags=["receipt", "paid"])

        assert documents.list()[0]["tags"] == ["invoice"]
        assert [d["id"] for d in documents.list(tags="invoice")] == ["d1"]
        assert [d["id"] for d in documents.list(tags=["paid", "x"])] == ["d2"]

    @pytest.mark.parametrize("tags", [[""], ["has space"], [1]])
    def test_set_document_rejects_tags_the_runtime_rejects(
        self, kiln_tools: FakeToolBridge, tags: list
    ) -> None:
        with pytest.raises(ValueError, match="set_document"):
            kiln_tools.set_document("d1", "first", tags=tags)

    def test_set_document_rejects_an_id_that_is_not_a_string(
        self, kiln_tools: FakeToolBridge
    ) -> None:
        with pytest.raises(TypeError, match="document_id must be a str"):
            kiln_tools.set_document(3, "first")  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "mime_type,kind",
        [("text/plain", "document"), ("image/png", "image"), ("x/unknown", "document")],
    )
    def test_kind_follows_the_mime_type(
        self, kiln_tools: FakeToolBridge, mime_type: str, kind: str
    ) -> None:
        from kiln import documents

        kiln_tools.set_document("d1", "first", mime_type=mime_type)

        assert documents.list()[0]["kind"] == kind

    def test_list_returns_copies(self, kiln_tools: FakeToolBridge) -> None:
        from kiln import documents

        kiln_tools.set_document("d1", "first", tags=["a"])
        documents.list()[0]["tags"].append("injected")

        assert documents.list()[0]["tags"] == ["a"]
        assert documents.list(tags="injected") == []

    def test_async_documents_have_names_and_help(self) -> None:
        from kiln import async_documents, documents

        for name in ("list", "read", "read_many"):
            sync_fn, async_fn = getattr(documents, name), getattr(async_documents, name)
            assert sync_fn.__name__ == async_fn.__name__ == name
            assert async_fn.__doc__ and sync_fn.__doc__ in async_fn.__doc__

    def test_created_at_is_timezone_aware_and_ordered(
        self, kiln_tools: FakeToolBridge
    ) -> None:
        from datetime import datetime

        from kiln import documents

        kiln_tools.set_document("d1", "first")
        kiln_tools.set_document("d2", "second")
        kiln_tools.set_document("d1", "first again")

        listed = documents.list()
        stamps = [datetime.fromisoformat(d["created_at"]) for d in listed]
        assert [d["id"] for d in listed] == ["d2", "d1"]
        assert all(t.tzinfo is not None for t in stamps)
        assert stamps == sorted(stamps)

    def test_async_documents_share_the_fake(self, kiln_tools: FakeToolBridge) -> None:
        from kiln import async_documents

        kiln_tools.set_document("d1", "first")

        async def go() -> tuple:
            return (
                await async_documents.list(),
                await async_documents.read("d1"),
                await async_documents.read_many(["d1"]),
            )

        listed, one, many = asyncio.run(go())
        assert [d["id"] for d in listed] == ["d1"]
        assert one == "first" and many == {"d1": "first"}
