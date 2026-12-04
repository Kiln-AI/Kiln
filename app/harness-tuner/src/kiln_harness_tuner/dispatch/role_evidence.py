"""Read tool outcomes from the selected CLI's structured event stream."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from kiln_mcp_server.skill_files import (
    ROOT_FILE,
    SkillPathError,
    get_index,
    resolve_path,
)


def _http_error(content: Any) -> bool:
    blocks = content if isinstance(content, list) else [content]
    for block in blocks:
        text = block.get("text") if isinstance(block, dict) else block
        if not isinstance(text, str):
            continue
        try:
            response = json.loads(text)
        except ValueError:
            continue
        if isinstance(response, dict) and isinstance(response.get("status_code"), int):
            return not 200 <= response["status_code"] < 300
    return False


@dataclass
class RoleEvidence:
    skill_reads: list[str] = field(default_factory=list)
    api_calls: list[dict[str, str]] = field(default_factory=list)
    failed_calls: int = 0
    total_calls: int = 0
    complete: bool = True

    def record(self) -> dict[str, Any]:
        return {
            "call_observer_version": 1 if self.complete else None,
            "skill_reads": self.skill_reads,
            "api_calls": self.api_calls,
            "failed_calls": self.failed_calls,
            "total_calls": self.total_calls,
        }

    def _call(self, name: str, args: dict, failed: bool, content: Any) -> None:
        if name not in ("kiln_skill", "call_kiln_api"):
            return
        self.total_calls += 1
        if failed or (name == "call_kiln_api" and _http_error(content)):
            self.failed_calls += 1
        elif name == "kiln_skill":
            raw = args.get("path", args.get("resource"))
            if raw is not None and not isinstance(raw, str):
                return
            try:
                path = resolve_path(raw, get_index()) or ROOT_FILE
            except SkillPathError:
                return
            if path not in self.skill_reads:
                self.skill_reads.append(path)
        elif isinstance(args.get("url_path"), str) and isinstance(
            args.get("method"), str
        ):
            route = {"method": args["method"].upper(), "url_path": args["url_path"]}
            if route not in self.api_calls:
                self.api_calls.append(route)

    def _observe_claude(self, events: Iterable[dict[str, Any]]) -> None:
        pending = {}
        for event in events:
            blocks = event.get("message", {}).get("content")
            if not isinstance(blocks, list):
                continue
            for block in blocks:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_use" and block.get("name", "").startswith(
                    "mcp__kiln__"
                ):
                    pending[block["id"]] = (
                        block["name"].removeprefix("mcp__kiln__"),
                        block["input"],
                    )
                elif block.get("type") == "tool_result":
                    call = pending.pop(block.get("tool_use_id"), None)
                    if call is not None:
                        self._call(
                            call[0],
                            call[1],
                            block.get("is_error", False),
                            block.get("content"),
                        )
        if pending:
            self.complete = False

    def recover_claude_reads(self, lines: Iterable[str]) -> None:
        """Recover completed reads without counting earlier rounds of a resumed session twice."""

        def events():
            for line in lines:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if isinstance(event, dict) and isinstance(event.get("message"), dict):
                    yield event

        recovered = RoleEvidence()
        try:
            recovered._observe_claude(events())
        except (AttributeError, KeyError, TypeError):
            # A killed session can end partway through its last tool message.
            pass
        self.skill_reads.extend(
            path for path in recovered.skill_reads if path not in self.skill_reads
        )

    def observe(self, cli: str, stdout: str) -> None:
        if not stdout.strip():
            self.complete = False
            return
        try:
            if cli == "claude":
                events = json.loads(stdout)
                if not isinstance(events, list):
                    self.complete = False
                    return
                self._observe_claude(events)
                return
            started: set[str] = set()
            for line in stdout.splitlines():
                if not line.strip():
                    continue
                event = json.loads(line)
                if cli == "codex" and event.get("type") in {
                    "item.started",
                    "item.completed",
                }:
                    item = event["item"]
                    if (
                        item.get("type") == "mcp_tool_call"
                        and item.get("server") == "kiln"
                    ):
                        if event["type"] == "item.started":
                            started.add(item["id"])
                            continue
                        started.discard(item.get("id", ""))
                        result = item.get("result") or {}
                        self._call(
                            item["tool"],
                            item["arguments"],
                            item.get("status") != "completed"
                            or bool(item.get("error") or result.get("isError")),
                            result.get("content"),
                        )
                elif cli == "opencode" and event.get("type") == "tool_use":
                    part = event["part"]
                    if part.get("tool", "").startswith("kiln_"):
                        state = part["state"]
                        self._call(
                            part["tool"].removeprefix("kiln_"),
                            state.get("input", {}),
                            state.get("status") != "completed",
                            state.get("output"),
                        )
            if started:
                self.complete = False
        except (AttributeError, KeyError, ValueError, TypeError):
            self.complete = False
