"""HTTP client for the System One API, served by TypeSafe AI and by OpenRouter.

One POST, no retries, no streaming: callers decide whether to retry from
`JevApiError.retryable`. Wire models live in `jev_jsonschema` so this file holds only
transport and error mapping.
"""

import logging
from dataclasses import dataclass, field
from typing import Any

import httpx
from pydantic import ValidationError

from kiln_ai.adapters.jev.jev_jsonschema import SystemOneRequest, SystemOneResponse
from kiln_ai.adapters.openrouter_constants import (
    OPENROUTER_ATTRIBUTION_HEADERS,
)

logger = logging.getLogger(__name__)

JEV_TIMEOUT_SECONDS = 60.0

MAX_BODY_CHARS_IN_MESSAGE = 500


@dataclass(frozen=True)
class SystemOneEndpoint:
    """Where a provider serves System One, and the name its errors are reported under."""

    provider_name: str
    base_url: str
    path: str
    request_id_header: str
    extra_headers: dict[str, str] = field(default_factory=dict)


TYPESAFE_ENDPOINT = SystemOneEndpoint(
    provider_name="TypeSafe AI",
    base_url="https://api.typesafe.ai",
    path="/v1/systemone",
    request_id_header="x-typesafe-request-id",
)

OPENROUTER_ENDPOINT = SystemOneEndpoint(
    provider_name="OpenRouter",
    base_url="https://openrouter.ai/api/v1",
    path="/decisions",
    request_id_header="x-generation-id",
    extra_headers=dict(OPENROUTER_ATTRIBUTION_HEADERS),
)


class JevApiError(RuntimeError):
    """A call to a System One provider failed. The message is user-facing."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None,
        retryable: bool,
        request_id: str | None = None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable
        self.request_id = request_id


class JevClient:
    def __init__(
        self,
        api_key: str,
        endpoint: SystemOneEndpoint = TYPESAFE_ENDPOINT,
        timeout: float = JEV_TIMEOUT_SECONDS,
    ) -> None:
        self._api_key = api_key
        self._endpoint = endpoint
        self._timeout = timeout

    @property
    def provider_name(self) -> str:
        return self._endpoint.provider_name

    async def system_one(self, request: SystemOneRequest) -> SystemOneResponse:
        """Ask the model every question in the request against its state.

        Raises:
            JevApiError: transport failure or a non-2xx response.
            RuntimeError: a 2xx response that is not a System One response.
        """
        provider_name = self.provider_name
        body = request.to_body()
        try:
            # A client per call keeps this trivially safe under the eval runner's
            # concurrency; there is only one request per run to reuse a connection for.
            async with httpx.AsyncClient(
                base_url=self._endpoint.base_url, timeout=self._timeout
            ) as client:
                response = await client.post(
                    self._endpoint.path, json=body, headers=self._headers()
                )
        except httpx.TimeoutException as err:
            raise JevApiError(
                f"Could not connect to {provider_name}. Check your network connection. (timed out)",
                status_code=None,
                retryable=True,
            ) from err
        # RequestError, not the narrower TransportError: a proxy that mislabels the
        # response encoding raises httpx.DecodingError, which is a RequestError but not
        # a TransportError, and is as retryable as any other connection failure.
        except httpx.RequestError as err:
            raise JevApiError(
                f"Could not connect to {provider_name}. Check your network connection.",
                status_code=None,
                retryable=True,
            ) from err

        if response.is_success:
            return _parse_response(response, provider_name)
        raise _error_for_response(response, self._endpoint)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "KilnAI",
            **self._endpoint.extra_headers,
        }


def _parse_response(response: httpx.Response, provider_name: str) -> SystemOneResponse:
    try:
        payload: Any = response.json()
    except ValueError as err:
        raise RuntimeError(
            f"{provider_name} returned an unexpected response: invalid JSON"
        ) from err

    try:
        return SystemOneResponse.model_validate(payload)
    except ValidationError as err:
        errors = err.errors()
        detail = str(errors[0]["msg"]) if errors else str(err)
        raise RuntimeError(
            f"{provider_name} returned an unexpected response: {_truncated(detail)}"
        ) from err


def _error_for_response(
    response: httpx.Response, endpoint: SystemOneEndpoint
) -> JevApiError:
    status = response.status_code
    request_id = response.headers.get(endpoint.request_id_header)
    # Never log the body: it echoes the request's state and questions.
    logger.debug(
        "%s request failed. status=%s request_id=%s",
        endpoint.provider_name,
        status,
        request_id,
    )

    message, retryable = _message_for_status(response, status, endpoint.provider_name)
    return JevApiError(
        message, status_code=status, retryable=retryable, request_id=request_id
    )


def _message_for_status(
    response: httpx.Response, status: int, provider_name: str
) -> tuple[str, bool]:
    if status in (401, 403):
        return f"Authentication with {provider_name} failed. Check your API key.", False
    if status == 429:
        return (
            f"{provider_name} rate limit exceeded. Wait a moment and try again.",
            True,
        )
    if status in (400, 422):
        return f"{provider_name} rejected the request: {_error_detail(response)}", False
    if 500 <= status < 600:
        return f"{provider_name} is currently unavailable. Try again in a moment.", True
    return (
        f"{provider_name} rejected the request (HTTP {status}): {_error_detail(response)}",
        False,
    )


def _error_detail(response: httpx.Response) -> str:
    """The provider's own explanation of an error, or the raw body if it has none.

    Reads TypeSafe's FastAPI validation body (`{"detail": [{"msg": ...}]}`) and
    OpenRouter's error body (`{"error": {"message": ..., "metadata": {...}}}`).
    """
    try:
        payload: Any = response.json()
    except ValueError:
        return _truncated_body(response)
    detail = _validation_messages(payload) or _openrouter_error_message(payload)
    return _truncated(detail) if detail else _truncated_body(response)


def _validation_messages(payload: Any) -> str | None:
    detail = payload.get("detail") if isinstance(payload, dict) else None
    if not isinstance(detail, list) or not detail:
        return None
    messages = [item.get("msg") for item in detail if isinstance(item, dict)]
    strings = [message for message in messages if isinstance(message, str)]
    if len(strings) != len(detail):
        return None
    return "; ".join(strings)


def _openrouter_error_message(payload: Any) -> str | None:
    error = payload.get("error") if isinstance(payload, dict) else None
    if not isinstance(error, dict) or not isinstance(error.get("message"), str):
        return None
    message: str = error["message"]
    metadata = error.get("metadata")
    # A model that cannot serve a question type answers 400 and lists the types it does.
    accepted = (
        metadata.get("accepted_question_types") if isinstance(metadata, dict) else None
    )
    if isinstance(accepted, list) and all(isinstance(t, str) for t in accepted):
        message += f" (accepted question types: {', '.join(accepted)})"
    return message


def _truncated_body(response: httpx.Response) -> str:
    return _truncated(response.text)


def _truncated(text: str) -> str:
    return text[:MAX_BODY_CHARS_IN_MESSAGE]
