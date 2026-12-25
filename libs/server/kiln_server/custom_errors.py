import json
import logging
import re
from collections.abc import Mapping
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from kiln_ai.adapters.errors import ErrorWithTrace, KilnRunError
from kiln_ai.adapters.provider_tools import ProviderNotConnectedError
from pydantic import BaseModel, ValidationError

from kiln_server.access.eval_access import eval_access

logger = logging.getLogger(__name__)

PROVIDER_NOT_CONNECTED_NEXT_STEP = (
    "Connect it in the Kiln app under Settings > AI Providers, or choose a model "
    "from a connected provider."
)

# Pydantic puts these in front of the text of a ValueError or an assert raised
# by a validator. They say nothing to the reader of the error.
_PYDANTIC_MESSAGE_PREFIXES = ("Value error, ", "Assertion failed, ")


class ValidationIssue(BaseModel):
    type: str
    loc: list[str]
    msg: str
    input: str
    ctx: dict[str, str]


class ValidationErrorResponse(BaseModel):
    """A repair message and, for invalid request fields, their locations and errors."""

    message: str
    error_messages: list[str] | None = None
    source_errors: list[ValidationIssue] | None = None


def not_found_error(kind: str, item_id: str | None, plural: str) -> HTTPException:
    """A 404 that names the missing object and says how to find the right ID.

    `kind` is the object's name as a sentence starts it ("Eval config"),
    `plural` names the list to look in ("eval's configs").
    """
    return HTTPException(
        status_code=404,
        detail=(
            f"{kind} not found. ID: {item_id}. "
            f"Check the ID, or list the {plural} to find the right one."
        ),
    )


def dangling_reference_error(
    owner: str, kind: str, item_id: str | None
) -> HTTPException:
    """A 404 for an ID that a saved object refers to, when what it names is gone.

    The caller did not send the ID, so unlike `not_found_error` this gives no
    advice to check it. `owner` and `kind` are lower-case unless a name
    ("RAG config").
    """
    return HTTPException(
        status_code=404,
        detail=f"The {owner} refers to {kind} {item_id}, which no longer exists.",
    )


def format_error_loc(loc: tuple):
    if not loc:
        return ""
    formatted = []
    # Skip the first item if it's "body" (case-insensitive)
    start_index = 1 if loc and loc[0].lower() == "body" else 0
    for i, item in enumerate(loc[start_index:]):
        if item is not None and item != "":
            if isinstance(item, str):
                formatted.append(
                    item.capitalize() if i == 0 else "." + item.capitalize()
                )
            elif isinstance(item, int):
                formatted.append(f"[{item}]")
            else:
                formatted.append(str(item))
    return "".join(formatted)


def validation_error_message(
    error: Mapping[str, Any], whole: str = "Request body"
) -> str:
    """One readable line for one pydantic error: where, then what is wrong.

    `whole` names the validated value, for an error that isn't about one field.
    """
    if error.get("type") == "json_invalid":
        loc = error.get("loc") or ()
        position = loc[-1] if loc else "?"
        reason = (error.get("ctx") or {}).get("error", "invalid JSON")
        return (
            f"Request body is not valid JSON ({reason}, at character {position}). "
            "Send a JSON value that matches the endpoint's schema."
        )

    message = str(error.get("msg", "Unknown error"))
    for prefix in _PYDANTIC_MESSAGE_PREFIXES:
        if message.startswith(prefix):
            message = message[len(prefix) :]
            break
    if "String should match pattern '^[A-Za-z0-9 _-]+$'" == message:
        message = (
            "must consist of only letters, numbers, spaces, hyphens, and underscores"
        )
    if error.get("type") == "union_tag_invalid":
        # Pydantic lists the allowed tags as Python reprs: <Color.red: 'red'>.
        message = re.sub(r"<\w+\.\w+: ('[^']*')>", r"\1", message)

    location = format_error_loc(error.get("loc") or ()) or whole
    return f"{location}: {message}"


def _internal_data_error(status_code: int) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        headers={"Access-Control-Allow-Origin": "*"},
        content={
            "message": "Kiln could not process the data for this request. Check the project in the Kiln app."
        },
    )


def _wraps_validation_error(exc: Exception) -> bool:
    cause = exc.__cause__ or exc.__context__
    seen = set()
    while cause is not None and id(cause) not in seen:
        if isinstance(cause, ValidationError):
            return True
        seen.add(id(cause))
        cause = cause.__cause__ or cause.__context__
    return False


def connect_custom_errors(app: FastAPI):
    @app.exception_handler(ValidationError)
    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError | ValidationError
    ):
        # A stored record can fail validation before its split can be checked.
        # Pydantic includes input values in fields, messages and validator context.
        if (
            isinstance(exc, ValidationError)
            and (await eval_access(request)).withholds_item_data
        ):
            return _internal_data_error(status.HTTP_422_UNPROCESSABLE_ENTITY)

        # Warn level because user data being incorrect isn't a server problem
        # Format errors as JSON string so they're fully captured in dev logs
        if logger.isEnabledFor(logging.WARNING):
            errors = exc.errors()
            errors_json = json.dumps(errors, indent=2, default=str)
            logger.warning(
                f"Validation error on {request.method} {request.url.path} ({len(errors)} error(s)):\n{errors_json}",
                exc_info=exc,
            )

        error_messages = [validation_error_message(error) for error in exc.errors()]

        def serialize_error(error):
            return {
                "type": error.get("type"),
                "loc": [str(loc) for loc in error.get("loc", [])],
                "msg": error.get("msg"),
                "input": str(error.get("input")),
                "ctx": {str(k): str(v) for k, v in error.get("ctx", {}).items()},
            }

        serialized_errors = [serialize_error(error) for error in exc.errors()]

        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            headers={"Access-Control-Allow-Origin": "*"},
            content={
                "error_messages": error_messages,
                "message": ".\n".join(error_messages),
                "source_errors": serialized_errors,
            },
        )

    # Wrap in a format that the client can understand (message, and error_messages)
    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        if (exc.status_code >= 500 or _wraps_validation_error(exc)) and (
            await eval_access(request)
        ).withholds_item_data:
            return _internal_data_error(exc.status_code)
        return JSONResponse(
            status_code=exc.status_code,
            headers={"Access-Control-Allow-Origin": "*"},
            content={"message": exc.detail},
        )

    @app.exception_handler(ProviderNotConnectedError)
    async def provider_not_connected_handler(
        request: Request, exc: ProviderNotConnectedError
    ):
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            headers={"Access-Control-Allow-Origin": "*"},
            content={"message": f"{exc}\n{PROVIDER_NOT_CONNECTED_NEXT_STEP}"},
        )

    @app.exception_handler(KilnRunError)
    async def kiln_run_error_handler(request: Request, exc: KilnRunError):
        # Log the ORIGINAL exception's traceback, not the KilnRunError wrapper.
        # `exc_info=exc.original` ensures the stack trace logged is the one
        # that actually failed inside the adapter.
        logger.exception(
            f"Task run failed on {request.method} {request.url.path}",
            exc_info=exc.original,
        )
        body = ErrorWithTrace(
            message=str(exc),
            error_type=exc.error_type,
            trace=exc.partial_trace,
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            headers={"Access-Control-Allow-Origin": "*"},
            content=body.model_dump(mode="json"),
        )

    @app.exception_handler(httpx.TimeoutException)
    async def timeout_error_handler(request: Request, exc: httpx.TimeoutException):
        logger.warning(
            f"Request timed out on {request.method} {request.url.path}",
            exc_info=exc,
        )
        return JSONResponse(
            status_code=status.HTTP_408_REQUEST_TIMEOUT,
            headers={"Access-Control-Allow-Origin": "*"},
            content={"message": "Request timed out. Please try again."},
        )

    # Fallback error handler for any other exception
    @app.exception_handler(Exception)
    async def fallback_error_handler(request: Request, exc: Exception):
        if (await eval_access(request)).withholds_item_data:
            return _internal_data_error(status.HTTP_500_INTERNAL_SERVER_ERROR)
        # Prefer the message/detail from the exception if available, fallback to the exception string
        message = str(exc)
        message = getattr(exc, "detail", message)
        message = getattr(exc, "message", message)

        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            headers={"Access-Control-Allow-Origin": "*"},
            content={"message": message, "raw_error": str(exc)},
        )
