"""Shared error types for adapter runs.

Provides:
- `ErrorWithTrace`: the API response body for run failures.
- `KilnRunError`: the exception thrown by the adapter that carries the partial
  conversation trace across the exception boundary so the API layer can return
  it to the client.
- `StructuredOutputParseError`: on a structured-output task, the model's
  response wasn't parseable JSON, or parsed to something other than an object.
- `EmptyModelResponseError`: the model returned no content and no tool calls.
- `FailureFacts`: the error type, HTTP status and finish reason of a failed
  model call, for logs and analytics.
- `format_error_message`: maps known exceptions to user-friendly text.
- `EMPTY_RESPONSE_ERROR_MESSAGE`: the error raised when a model returns an
  assistant message with no content and no tool calls.
- `REASONING_SUMMARY_VERIFICATION_ERROR_MESSAGE`: the message shown when OpenAI
  refuses reasoning summaries because the user's organization isn't verified.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

import litellm
from pydantic import BaseModel

from kiln_ai.utils.open_ai_types import ChatCompletionMessageParam
from kiln_ai.utils.usage import MessageUsage

_GENERIC_FALLBACK_MESSAGE = "An unexpected error occurred."

EMPTY_RESPONSE_ERROR_MESSAGE = (
    "Model returned an assistant message, but no content or tool calls. "
    "This is not supported."
)

REASONING_SUMMARY_VERIFICATION_ERROR_MESSAGE = (
    "Your OpenAI organization must be verified to show reasoning summaries. "
    "Verify it in your OpenAI organization settings "
    "(https://platform.openai.com/settings/organization/general), or disconnect "
    "OpenAI in Kiln settings and reconnect with reasoning summaries turned off."
)

_OPENAI_UNVERIFIED_ORG_SUMMARY_ERROR = (
    "must be verified to generate reasoning summaries"
)


class ErrorWithTrace(BaseModel):
    """Structured error response pairing a user-friendly message with the
    partial conversation trace built up before the failure.

    Returned by endpoints that run a task adapter when the adapter throws
    after starting a run (LLM calls made, tools invoked, etc.).
    """

    message: str
    error_type: str
    trace: list[ChatCompletionMessageParam] | None = None


class KilnRunError(Exception):
    """Raised when an adapter run fails after the trace has started being built.

    Carries the partial trace so the API layer can return it to the client.
    The original exception chain is preserved via `__cause__`.
    """

    def __init__(
        self,
        message: str,
        partial_trace: list[ChatCompletionMessageParam] | None,
        original: Exception,
        usage: MessageUsage | None = None,
    ) -> None:
        super().__init__(message)
        self.partial_trace = partial_trace
        self.original = original
        self.error_type = type(original).__name__
        self._usage = usage

    def usage_before_failure(self) -> MessageUsage | None:
        """Tokens and cost this run spent before it failed: its own model calls
        and the usage its tool calls reported, plus the spend of each run that
        this error ended on its way out. Not a seeded prior trace. None when
        nothing was recorded."""
        if self._usage is None or self._usage.is_empty():
            return None
        return self._usage

    def add_usage_before_failure(self, usage: MessageUsage) -> None:
        """Add the spend of a run that this error ended on its way out (a
        sub-agent's run-ending error that its parent re-raises)."""
        self._usage = usage if self._usage is None else self._usage + usage


_SPEND_BEFORE_CANCEL_ATTR = "kiln_usage_before_cancel"


def record_usage_before_cancel(
    cancelled: asyncio.CancelledError, usage: MessageUsage
) -> None:
    """Add a run's spend so far to the cancellation that stopped it.

    The same CancelledError is re-raised, so cancellation works as before; a
    caller that stopped the run (a code tool's timeout) reads the spend with
    `usage_before_cancel`. Runs stopped by one cancellation add up.
    """
    previous = usage_before_cancel(cancelled)
    setattr(
        cancelled,
        _SPEND_BEFORE_CANCEL_ATTR,
        usage if previous is None else previous + usage,
    )


def usage_before_cancel(cancelled: BaseException) -> MessageUsage | None:
    """The spend that cancelled runs recorded with `record_usage_before_cancel`."""
    usage = getattr(cancelled, _SPEND_BEFORE_CANCEL_ATTR, None)
    return usage if isinstance(usage, MessageUsage) else None


def take_usage_before_cancel(cancelled: BaseException) -> MessageUsage | None:
    """Like `usage_before_cancel`, and clears it, so a caller that records the
    spend again on another cancellation (or this one) counts it once."""
    usage = usage_before_cancel(cancelled)
    if hasattr(cancelled, _SPEND_BEFORE_CANCEL_ATTR):
        delattr(cancelled, _SPEND_BEFORE_CANCEL_ATTR)
    return usage


class StructuredOutputParseError(ValueError):
    """Raised when a structured-output task's model response is the wrong
    shape: not valid JSON, or valid JSON that isn't the object the task needs
    (a list, number, or null — commonly the object wrapped in a list).

    Subclasses ValueError so existing `except ValueError` handling and the
    user-facing message are unchanged. The distinct type exists so retry
    classification can treat wrong-shape output like a schema mismatch: both
    mean the model flubbed its output shape once, and a retry may fix it.

    `finish_reason` is the provider's finish reason for the call that produced
    the output, when known: "length" means the output was cut off at the token
    limit rather than malformed.
    """

    def __init__(self, message: str, finish_reason: str | None = None) -> None:
        super().__init__(message)
        self.finish_reason = finish_reason


class EmptyModelResponseError(ValueError):
    """Raised when a model returns an assistant message with no content and no
    tool calls. `finish_reason` is the provider's finish reason for that call:
    "length" means the token limit was spent (often all on reasoning) before
    any content, "content_filter" a refusal.

    Subclasses ValueError so existing handling and retry classification are
    unchanged.
    """

    def __init__(self, message: str, finish_reason: str | None = None) -> None:
        super().__init__(message)
        self.finish_reason = finish_reason


@dataclass(frozen=True)
class FailureFacts:
    """Enum-like facts about a failed model call, safe to report in analytics
    and logs: no message text."""

    error_type: str
    http_status: int | None
    finish_reason: str | None

    @classmethod
    def from_error(cls, error: BaseException) -> FailureFacts:
        """Facts about `error`, which should already be unwrapped from any
        KilnRunError. The HTTP status is read from the provider exception
        (litellm sets `status_code`) or the first cause that has one."""
        return cls(
            error_type=type(error).__name__,
            http_status=_http_status(error),
            finish_reason=error.finish_reason
            if isinstance(error, (StructuredOutputParseError, EmptyModelResponseError))
            else None,
        )


def _http_status(error: BaseException) -> int | None:
    current: BaseException | None = error
    while current is not None:
        # litellm gives these a made-up status (500, 408) though no response
        # came back, so they report none.
        if isinstance(current, (litellm.APIConnectionError, litellm.Timeout)):
            return None
        status = getattr(current, "status_code", None)
        if isinstance(status, int):
            return status
        current = current.__cause__
    return None


def _safe_str(exc: Exception) -> str:
    """Return str(exc); fall back to the exception class name if the string
    is empty, and to a generic message only if str() itself misbehaves."""
    try:
        result = str(exc)
    except Exception:
        return _GENERIC_FALLBACK_MESSAGE
    if not isinstance(result, str):
        return _GENERIC_FALLBACK_MESSAGE
    if not result:
        # An exception with an empty __str__ (e.g., RuntimeError("")) is more
        # useful to the user as the class name than a generic fallback.
        return type(exc).__name__
    return result


def format_error_message(exc: Exception) -> str:
    """Map an exception to a user-friendly message.

    Known exception types get custom messages. Unknown types get a generic
    fallback to avoid leaking provider internals to the client.
    """
    try:
        # Order matters: several litellm error classes inherit from each
        # other (e.g., RateLimitError is a subclass of InternalServerError in
        # some litellm versions), so we match the most specific types first
        # and fall through to the broader "provider unavailable" bucket last.
        if isinstance(exc, litellm.RateLimitError):
            return "Rate limit exceeded. Wait a moment and try again."
        if isinstance(exc, litellm.AuthenticationError):
            return "Authentication with the model provider failed. Check your API key."
        # Listed before the connection bucket: litellm.Timeout inherits from
        # openai's connection error, not litellm's, so it needs its own branch
        # (and a request that timed out did connect, so that message would lie).
        if isinstance(exc, litellm.Timeout):
            return "The model provider took too long to respond. Try again in a moment."
        if isinstance(exc, litellm.APIConnectionError):
            return "Could not connect to the model provider. Check your network connection."
        if isinstance(
            exc,
            (
                litellm.ServiceUnavailableError,
                litellm.BadGatewayError,
                litellm.InternalServerError,
            ),
        ):
            return "The model provider is currently unavailable. Try again in a moment."
        if isinstance(exc, litellm.JSONSchemaValidationError):
            return "The model's output didn't match the expected format."
        if isinstance(
            exc, litellm.BadRequestError
        ) and _OPENAI_UNVERIFIED_ORG_SUMMARY_ERROR in _safe_str(exc):
            return REASONING_SUMMARY_VERIFICATION_ERROR_MESSAGE

        if isinstance(exc, RuntimeError):
            msg = _safe_str(exc)
            if msg.startswith("Too many turns"):
                return "The run exceeded the maximum number of turns."
            if msg.startswith("Too many tool calls"):
                return "The run exceeded the maximum number of tool calls in one turn."
            # Other RuntimeErrors (reasoning required, task_response mixed with
            # other tool calls) already have user-friendly messages, so pass
            # them through.
            return msg

        if isinstance(exc, ValueError):
            # ValueError messages from the adapter (schema mismatches, etc.)
            # are already user-readable and include helpful detail.
            return _safe_str(exc)

        return _GENERIC_FALLBACK_MESSAGE
    except Exception:
        return _GENERIC_FALLBACK_MESSAGE
