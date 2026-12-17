"""Token usage and cost models.

These live in ``kiln_ai.utils`` rather than ``kiln_ai.datamodel`` to break an
import cycle, and this docstring is the single write-up of it.

``kiln_ai.utils.open_ai_types`` needs ``MessageUsage`` as a real class at
import time: it builds a pydantic ``TypeAdapter`` at module scope, which
resolves its TypedDict annotations eagerly, so a ``TYPE_CHECKING``-only
import is not enough. While these classes lived in ``kiln_ai.datamodel.usage``,
reaching them ran the whole ``kiln_ai.datamodel`` package init, which chains
down to ``datamodel/task_run.py``, which imports ``open_ai_types`` back --
raising ImportError whenever ``open_ai_types`` was the first kiln module
imported.

The layering rule that keeps the cycle broken: *importing this module must
not pull in ``kiln_ai.datamodel``*. That binds more than the import list
below -- ``kiln_ai/utils/__init__.py`` runs first and eagerly imports
``config``, ``formatting`` and ``lock``, so the rule covers the package init
and anything it reaches too. ``utils/test_import_layering.py`` enforces the
real rule rather than this file's imports: it imports this module first in a
fresh interpreter and asserts ``kiln_ai.datamodel`` never lands in
``sys.modules``.

``kiln_ai.datamodel.usage`` re-exports both classes, so external callers and
any serialized reference to the old path keep working.
"""

from typing import TYPE_CHECKING, Sequence

from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from kiln_ai.utils.open_ai_types import ChatCompletionMessageParam


def _add_optional_int(a: int | None, b: int | None) -> int | None:
    if a is None and b is None:
        return None
    if a is None:
        return b
    if b is None:
        return a
    return a + b


def _add_optional_float(a: float | None, b: float | None) -> float | None:
    if a is None and b is None:
        return None
    if a is None:
        return b
    if b is None:
        return a
    return a + b


class MessageUsage(BaseModel):
    """Token usage and cost for a single LLM call or a multi-message sum.

    Carries only the fields that are meaningfully aggregatable across
    messages: token counts and cost. Per-call latency lives on the
    individual message's ``latency_ms`` field; aggregating it across the
    full trace would mix latencies from different points in time, so
    ``MessageUsage`` does NOT carry ``total_llm_latency_ms``.

    The :class:`Usage` subclass adds ``total_llm_latency_ms`` for the
    in-flight per-run accumulator that tracks how long this run spent
    waiting on LLM calls.
    """

    input_tokens: int | None = Field(
        default=None,
        description="The number of input tokens used.",
        ge=0,
    )
    output_tokens: int | None = Field(
        default=None,
        description="The number of output tokens used.",
        ge=0,
    )
    total_tokens: int | None = Field(
        default=None,
        description="The total number of tokens used.",
        ge=0,
    )
    cost: float | None = Field(
        default=None,
        description="The cost in US dollars, saved at runtime (prices can change over time).",
        ge=0,
    )
    cost_complete: bool | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="Whether every model call included in this usage reported a price. Absent on older records. Cost retains the known subtotal when pricing is incomplete.",
    )
    cached_tokens: int | None = Field(
        default=None,
        description="Number of tokens served from prompt cache. None if not reported.",
        ge=0,
    )
    cache_write_tokens: int | None = Field(
        default=None,
        description="Number of input tokens written to the prompt cache, which providers bill above the normal input price. None if not reported.",
        ge=0,
    )

    def is_empty(self) -> bool:
        """True when no field was reported."""
        return all(value is None for value in self.model_dump().values())

    def __add__(self, other: "MessageUsage") -> "MessageUsage":
        """Add two MessageUsage objects together, handling None values gracefully.

        None + None = None
        None + value = value
        value + None = value
        value1 + value2 = value1 + value2
        """
        if not isinstance(other, MessageUsage):
            raise TypeError(f"Cannot add MessageUsage with {type(other).__name__}")

        # A blank accumulator contributes no calls. A non-empty older record
        # contributes usage, but cannot certify the price of its entire subtree.
        complete = None
        if self.cost_complete is not None or other.cost_complete is not None:
            complete = all(
                part.cost_complete is True
                or all(getattr(part, key) is None for key in MessageUsage.model_fields)
                for part in (self, other)
            )
        return MessageUsage(
            cost_complete=complete,
            input_tokens=_add_optional_int(self.input_tokens, other.input_tokens),
            output_tokens=_add_optional_int(self.output_tokens, other.output_tokens),
            total_tokens=_add_optional_int(self.total_tokens, other.total_tokens),
            cost=_add_optional_float(self.cost, other.cost),
            cached_tokens=_add_optional_int(self.cached_tokens, other.cached_tokens),
            cache_write_tokens=_add_optional_int(
                self.cache_write_tokens, other.cache_write_tokens
            ),
        )

    @staticmethod
    def from_trace(
        trace: "Sequence[ChatCompletionMessageParam] | None",
    ) -> "MessageUsage":
        """Sum per-message usage across a trace: every model call and every sub-agent call.

        Assistant messages carry the usage of the model call that produced
        them. Tool messages carry usage only when the tool spent on models
        itself (a Kiln task tool: the sub-task run's total).

        Returns MessageUsage() (all fields None) when trace is None/empty
        or no message has a `usage` field. A model or task tool message
        without usage leaves any subtotal incomplete. Always returns a MessageUsage
        instance — never None.

        Accepts per-message `usage` values that are either MessageUsage
        instances (including the Usage subclass) or plain dicts (e.g.
        from JSON round-trips); dicts are validated to MessageUsage
        before summing.
        """
        total: MessageUsage = MessageUsage()
        if not trace:
            return total

        missing_price = False
        for message in trace:
            if not isinstance(message, dict):
                continue
            if message.get("role") not in ("assistant", "tool"):
                continue
            raw_usage = message.get("usage")
            if raw_usage is None:
                if message.get("role") == "assistant" or message.get(
                    "kiln_task_tool_data"
                ):
                    missing_price = True
                continue
            if isinstance(raw_usage, MessageUsage):
                total = total + raw_usage
            elif isinstance(raw_usage, dict):
                total = total + MessageUsage.model_validate(raw_usage)
        if missing_price and not total.is_empty():
            total.cost_complete = False
        return total


class Usage(MessageUsage):
    """Token usage, cost, and aggregate LLM latency for a per-run accumulator.

    Extends :class:`MessageUsage` with ``total_llm_latency_ms``, which is
    only meaningful while a single run is in flight (its model calls run
    sequentially in real time). For per-message records and full-trace
    sums use :class:`MessageUsage` — those values would mix latencies
    from different points in time, so the field doesn't apply.
    """

    total_llm_latency_ms: int | None = Field(
        default=None,
        description="Total time spent waiting on LLM API calls in milliseconds. Sum of per-call latencies, excludes tool execution time.",
        ge=0,
    )

    subject_elapsed_ms: float | None = Field(
        default=None,
        ge=0,
        description="Elapsed subject execution time including tools, excluding judging and time waiting for a job slot.",
    )

    def without_latency(self) -> MessageUsage:
        """The token and cost fields of this usage, as a :class:`MessageUsage`."""
        return MessageUsage(**self.model_dump(include=set(MessageUsage.model_fields)))

    def __add__(self, other: "MessageUsage | Usage") -> "Usage":
        """Add Usage to either Usage or MessageUsage.

        Token / cost fields sum the same way as :meth:`MessageUsage.__add__`.

        ``Usage + Usage`` sums both ``total_llm_latency_ms`` values
        (None-graceful). ``Usage + MessageUsage`` carries ``self``'s
        ``total_llm_latency_ms`` through unchanged — the right-hand side
        has no latency to contribute.

        Always returns a :class:`Usage` so chained ``usage += msg_usage``
        keeps the latency on the accumulator.
        """
        if not isinstance(other, MessageUsage):
            raise TypeError(f"Cannot add Usage with {type(other).__name__}")

        other_latency = other.total_llm_latency_ms if isinstance(other, Usage) else None

        return Usage(
            **super().__add__(other).model_dump(),
            subject_elapsed_ms=_add_optional_float(
                self.subject_elapsed_ms,
                other.subject_elapsed_ms if isinstance(other, Usage) else None,
            ),
            total_llm_latency_ms=_add_optional_int(
                self.total_llm_latency_ms, other_latency
            ),
        )
