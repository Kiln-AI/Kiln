"""Shared definition of the synthetic ``kiln`` package that code tools and code evals import.

Stdlib only — no Pydantic / Kiln-model / DB / UI imports.

This is the single source of truth for the ``kiln`` / ``kiln.tools`` /
``kiln.async_tools`` / ``kiln.documents`` / ``kiln.async_documents`` surface that
user code (``from kiln import tools, documents``) sees.
Both the sandbox runtime (``sandbox/tools_api.py``) and the test shim
(``tool_testing/``) build the exact same module objects from here, so runtime
and tests can never drift — a test that catches ``kiln.tools.ToolCallError``
catches the same class the runtime raises.

The surface is parameterized over a *bridge* (see :class:`ToolBridge`): the
sandbox injects its real IPC bridge, the shim injects an in-process fake. This
module contains no execution, IPC, or subprocess behavior of its own.
"""

from __future__ import annotations

import asyncio
import sys
import types
from typing import Any, Protocol

# ---------------------------------------------------------------------------
# Typed exceptions
# ---------------------------------------------------------------------------


class ToolNotAllowed(Exception):
    """The requested tool is not in this code tool's allowlist."""

    def __init__(self, tool: str, message: str) -> None:
        self.tool = tool
        self.message = message
        self.raw: str | None = None
        super().__init__(message)


class ToolTimeout(Exception):
    """A nested tool call timed out."""

    def __init__(self, tool: str, message: str) -> None:
        self.tool = tool
        self.message = message
        self.raw: str | None = None
        super().__init__(message)


class ToolCallError(Exception):
    """Catch-all for nested tool-call failures."""

    def __init__(self, tool: str, message: str, raw: str | None = None) -> None:
        self.tool = tool
        self.message = message
        self.raw = raw
        super().__init__(message)


class DocumentError(Exception):
    """A project document could not be listed or read."""

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


_MAX_READ_FAILURES_SHOWN = 5


def read_failure_message(problems: list[str], total: int) -> str:
    """The message of a ``read_many`` that failed: the one failure as it is, or a
    count of the failures followed by the first few, out of *total* distinct ids."""
    if len(problems) == 1:
        return problems[0]
    shown = " ".join(problems[:_MAX_READ_FAILURES_SHOWN])
    more = len(problems) - _MAX_READ_FAILURES_SHOWN
    return f"{len(problems)} of {total} documents could not be read. {shown}" + (
        f" (and {more} more)" if more > 0 else ""
    )


# ---------------------------------------------------------------------------
# Bridge protocol
# ---------------------------------------------------------------------------


class ToolBridge(Protocol):
    """Behavior the synthetic modules require of a bridge.

    ``call`` receives the tool name plus the positional/keyword arguments the
    user passed to the proxy and returns the tool's raw output string (or raises
    one of the typed exceptions). ``list_tools`` returns the tool declarations.
    ``list_documents``, ``read_document`` and ``read_documents`` back
    ``kiln.documents`` and raise :class:`DocumentError` on failure.
    """

    def call(self, name: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> str: ...

    def list_tools(self) -> list[dict[str, Any]]: ...

    def list_documents(self, tags: list[str] | None) -> list[dict[str, Any]]: ...

    def read_document(self, document_id: str) -> str: ...

    def read_documents(self, document_ids: list[str]) -> dict[str, str]: ...


# ---------------------------------------------------------------------------
# Synthetic module objects
# ---------------------------------------------------------------------------


class _SyncToolsModule(types.ModuleType):
    """``kiln.tools`` — sync callable proxies for tool calls."""

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        bridge: ToolBridge = self._bridge  # type: ignore[attr-defined]
        return lambda *args, **kw: bridge.call(name, args, kw)


class _AsyncToolsModule(types.ModuleType):
    """``kiln.async_tools`` — awaitable proxies for tool calls."""

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        bridge: ToolBridge = self._bridge  # type: ignore[attr-defined]

        async def _async_proxy(*args: Any, **kw: Any) -> str:
            return await asyncio.to_thread(bridge.call, name, args, kw)

        return _async_proxy


def _build_documents_modules(
    bridge: ToolBridge,
) -> tuple[types.ModuleType, types.ModuleType]:
    """``kiln.documents`` and its awaitable mirror ``kiln.async_documents``: the
    project's document library, read-only."""

    def list_documents(tags: str | list[str] | None = None) -> list[dict[str, Any]]:
        """List the project's documents, oldest first.

        Each entry has ``id``, ``name``, ``description``, ``tags``, ``kind``,
        ``mime_type`` and ``created_at``. With *tags* (one tag or a list), keep the
        documents that have at least one of them.
        """
        if isinstance(tags, str):
            tags = [tags]
        tags = list(tags) if tags else []
        bad = [t for t in tags if not isinstance(t, str)]
        if bad:
            raise TypeError(f"tags must be strings, got {bad!r}")
        return bridge.list_documents(tags or None)

    def read(document_id: str) -> str:
        """Return a document's text: a text file as uploaded, any other file from
        its newest extraction by an extractor config that is not archived."""
        return bridge.read_document(str(document_id))

    def read_many(document_ids: list[str]) -> dict[str, str]:
        """Return the text of each document, keyed by id, in one request.

        All or nothing: if any document is missing or has no text, raise
        :class:`DocumentError` naming each one.
        """
        if isinstance(document_ids, str):
            raise TypeError(
                "read_many takes a list of document ids; use read() for one id."
            )
        return bridge.read_documents([str(i) for i in document_ids])

    async def async_list(
        tags: str | list[str] | None = None,
    ) -> list[dict[str, Any]]:
        return await asyncio.to_thread(list_documents, tags)

    async def async_read(document_id: str) -> str:
        return await asyncio.to_thread(read, document_id)

    async def async_read_many(document_ids: list[str]) -> dict[str, str]:
        return await asyncio.to_thread(read_many, document_ids)

    # Each awaitable shows the name and help of the function it mirrors.
    for awaitable, mirrored in (
        (async_list, list_documents),
        (async_read, read),
        (async_read_many, read_many),
    ):
        awaitable.__doc__ = f"Awaitable form of ``kiln.documents``: {mirrored.__doc__}"
    for fn, name in (
        (list_documents, "list"),
        (read, "read"),
        (read_many, "read_many"),
        (async_list, "list"),
        (async_read, "read"),
        (async_read_many, "read_many"),
    ):
        fn.__name__ = fn.__qualname__ = name

    documents_mod = types.ModuleType("kiln.documents")
    async_documents_mod = types.ModuleType("kiln.async_documents")
    for mod, fns in (
        (documents_mod, (list_documents, read, read_many)),
        (async_documents_mod, (async_list, async_read, async_read_many)),
    ):
        mod.list, mod.read, mod.read_many = fns  # type: ignore[attr-defined]
        mod.DocumentError = DocumentError  # type: ignore[attr-defined]
    return documents_mod, async_documents_mod


def build_tools_modules(
    bridge: ToolBridge,
) -> tuple[types.ModuleType, _SyncToolsModule, _AsyncToolsModule]:
    """Build the ``kiln`` / ``kiln.tools`` / ``kiln.async_tools`` modules, with
    ``kiln.documents`` and ``kiln.async_documents`` as attributes of ``kiln``.

    Wires the modules to *bridge* and returns them WITHOUT installing them into
    ``sys.modules`` (see :func:`install_tools_modules_for_bridge`).
    """
    # -- kiln --
    kiln_mod = types.ModuleType("kiln")
    kiln_mod.__path__ = []  # type: ignore[attr-defined]  # make it a package so `from kiln import ...` works

    # -- kiln.tools (sync) --
    tools_mod = _SyncToolsModule("kiln.tools")
    tools_mod._bridge = bridge  # type: ignore[attr-defined]
    tools_mod.ToolNotAllowed = ToolNotAllowed  # type: ignore[attr-defined]
    tools_mod.ToolTimeout = ToolTimeout  # type: ignore[attr-defined]
    tools_mod.ToolCallError = ToolCallError  # type: ignore[attr-defined]
    tools_mod.list_tools = bridge.list_tools  # type: ignore[attr-defined]

    # -- kiln.async_tools (async) --
    async_tools_mod = _AsyncToolsModule("kiln.async_tools")
    async_tools_mod._bridge = bridge  # type: ignore[attr-defined]
    async_tools_mod.ToolNotAllowed = ToolNotAllowed  # type: ignore[attr-defined]
    async_tools_mod.ToolTimeout = ToolTimeout  # type: ignore[attr-defined]
    async_tools_mod.ToolCallError = ToolCallError  # type: ignore[attr-defined]

    async def _async_list_tools() -> list[dict[str, Any]]:
        return await asyncio.to_thread(bridge.list_tools)

    async_tools_mod.list_tools = _async_list_tools  # type: ignore[attr-defined]

    kiln_mod.tools = tools_mod  # type: ignore[attr-defined]
    kiln_mod.async_tools = async_tools_mod  # type: ignore[attr-defined]
    documents_mod, async_documents_mod = _build_documents_modules(bridge)
    kiln_mod.documents = documents_mod  # type: ignore[attr-defined]
    kiln_mod.async_documents = async_documents_mod  # type: ignore[attr-defined]

    return kiln_mod, tools_mod, async_tools_mod


def install_tools_modules_for_bridge(
    bridge: ToolBridge,
) -> tuple[types.ModuleType, _SyncToolsModule, _AsyncToolsModule]:
    """Build and install the synthetic ``kiln`` package into ``sys.modules``.

    Returns the built modules. After this call ``from kiln import tools`` (and
    ``kiln.async_tools``, ``kiln.documents``, ``kiln.async_documents``) resolves
    against these objects.
    """
    kiln_mod, tools_mod, async_tools_mod = build_tools_modules(bridge)

    sys.modules["kiln"] = kiln_mod
    sys.modules["kiln.tools"] = tools_mod
    sys.modules["kiln.async_tools"] = async_tools_mod
    sys.modules["kiln.documents"] = kiln_mod.documents  # type: ignore[attr-defined]
    sys.modules["kiln.async_documents"] = kiln_mod.async_documents  # type: ignore[attr-defined]

    return kiln_mod, tools_mod, async_tools_mod
