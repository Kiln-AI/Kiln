"""Data projections available to a job on its already-scoped API response."""

from __future__ import annotations

import json
import re
from dataclasses import replace

import jq
from kiln_ai.tools.built_in_tools import KilnApiResponse

_MAX_FILTER_CHARS = 1024
_MAX_INPUT_BYTES = 256 * 1024
_MAX_VALUES = 10_000
# Tokens are consumed contiguously. String literals can contain spaces and
# punctuation, but no escapes or jq interpolation.
_TOKEN = r'\s+|==|[A-Za-z_][A-Za-z_0-9]*|[0-9]+|"[^"\\\x00-\x1f]*"|[][.{}():,|]'
_UNSUPPORTED = (
    "Unsupported job jq_filter. Use field paths, indexes, slices, keys, length, "
    "object/array projections, map, or select with equality. You can also request "
    "a smaller page or save the response without a filter and read the issued "
    "file with a permitted file tool."
)


class _Projection:
    """Recognize a bounded grammar before giving any expression to libjq.

    A pipeline can walk its input, select rows and project them once. Object
    fields read scalar paths, or collect a single row pipeline at the root.
    This prevents repeatedly expanding or multiplying intermediate results.
    """

    def __init__(self, source: str):
        if len(source) > _MAX_FILTER_CHARS:
            raise ValueError(f"Job jq_filter exceeds {_MAX_FILTER_CHARS} characters.")
        self.tokens: list[str] = []
        pos = 0
        for match in re.finditer(_TOKEN, source):
            if match.start() != pos:
                raise ValueError(_UNSUPPORTED)
            pos = match.end()
            if not match[0].isspace():
                self.tokens.append(match[0])
        if pos != len(source):
            raise ValueError(_UNSUPPORTED)
        self.pos = 0
        self.fields = 0
        if self.take("["):
            self.pipeline(nested_fields=False)
            self.expect("]")
        else:
            self.pipeline(nested_fields=True)
        if self.pos != len(self.tokens):
            raise ValueError(_UNSUPPORTED)

    def peek(self) -> str:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else ""

    def take(self, token: str) -> bool:
        if self.peek() != token:
            return False
        self.pos += 1
        return True

    def expect(self, token: str) -> None:
        if not self.take(token):
            raise ValueError(_UNSUPPORTED)

    def name(self) -> None:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", self.peek()):
            raise ValueError(_UNSUPPORTED)
        self.pos += 1

    def path(self, *, iterate: bool = False) -> None:
        self.expect(".")
        if re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", self.peek()):
            self.pos += 1
        while self.peek() in {".", "["}:
            if self.take("."):
                self.name()
                continue
            self.expect("[")
            if iterate and self.take("]"):
                return
            if not re.fullmatch(r"[0-9]{1,7}", self.peek()):
                raise ValueError(_UNSUPPORTED)
            self.pos += 1
            if self.take(":"):
                if not re.fullmatch(r"[0-9]{1,7}", self.peek()):
                    raise ValueError(_UNSUPPORTED)
                self.pos += 1
            self.expect("]")

    def select(self) -> None:
        self.expect("(")
        while True:
            self.path()
            self.expect("==")
            value = self.peek()
            if not (
                value.startswith('"')
                or re.fullmatch(r"[0-9]{1,16}|true|false|null", value)
            ):
                raise ValueError(_UNSUPPORTED)
            self.pos += 1
            if not self.take("or"):
                break
        self.expect(")")

    def project(self, *, nested_fields: bool = False) -> None:
        if self.take("{"):
            while True:
                self.fields += 1
                if self.fields > 16:
                    raise ValueError(
                        "Job jq_filter accepts at most 16 projected object fields."
                    )
                self.name()
                if self.take(":"):
                    if nested_fields and self.take("["):
                        self.pipeline(nested_fields=False)
                        self.expect("]")
                    else:
                        self.path()
                if not self.take(","):
                    break
            self.expect("}")
        elif self.take("select"):
            self.select()
        elif not (self.take("keys") or self.take("length")):
            self.path()

    def pipeline(self, *, nested_fields: bool) -> None:
        if self.peek() == ".":
            self.path(iterate=True)
            if not self.take("|"):
                return
            nested_fields = False
        if self.take("select"):
            self.select()
            if not self.take("|"):
                return
        if self.take("map"):
            self.expect("(")
            self.project()
            self.expect(")")
        else:
            self.project(nested_fields=nested_fields)


class JobFilter:
    def __init__(self, source: str):
        _Projection(source)
        try:
            self._program = jq.compile(source)
        except ValueError as exc:
            raise ValueError(_UNSUPPORTED) from exc

    def apply(self, response: KilnApiResponse) -> KilnApiResponse:
        if not response.body_is_json:
            raise ValueError("Job jq_filter requires a JSON response.")
        if len(response.body_text.encode("utf-8")) > _MAX_INPUT_BYTES:
            raise ValueError("Job jq_filter accepts at most 256 KiB of JSON.")
        # A small JSON document can still contain many tiny values. Bound the
        # number of row projections and the depth passed to the native library.
        stack = [(response.body, 0)]
        count = 1
        while stack:
            value, depth = stack.pop()
            if isinstance(value, (dict, list)):
                count += len(value)
                if count > _MAX_VALUES or depth >= 64:
                    raise ValueError(
                        "Job jq_filter accepts at most 10,000 JSON values and 64 container levels."
                    )
                children = value.values() if isinstance(value, dict) else value
                stack.extend((item, depth + 1) for item in children)
        try:
            body_text = self._program.input_value(response.body).text()
        except ValueError as exc:
            raise ValueError(f"Job jq_filter failed on this response: {exc}") from exc
        try:
            body = json.loads(body_text)
            body_is_json = True
        except json.JSONDecodeError:
            # As on the public MCP, zero or multiple jq outputs are text.
            body = body_text
            body_is_json = False
        return replace(
            response, body=body, body_text=body_text, body_is_json=body_is_json
        )
