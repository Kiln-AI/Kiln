"""Observed Kiln MCP failures and CLI token usage for the two trial modes."""

from __future__ import annotations

import argparse
import json
import logging
import tempfile
import uuid
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from mcp import types
from mcp.server.fastmcp import FastMCP

from kiln_harness_tuner.cli_output import write_line
from kiln_harness_tuner.gateway.trace_files import write_atomic
from kiln_harness_tuner.schemas import Usage

logger = logging.getLogger(__name__)

JOB_PROFILES = {
    "preflight": "tuner_review",
    "describe_eval": "tuner_review",
    "baseline_review": "tuner_review",
    "batch_plan": "tuner_plan",
    "analyze_experiment_results": "tuner_plan",
    "create_experiment_rc": "tuner_build",
    "probe": "tuner_build",
    "promote_best": "tuner_val",
    "report_writer": "tuner_val",
}
GATEWAY_JOBS = frozenset((*JOB_PROFILES, "eval_build"))


def record_session(
    run_dir: Path,
    job: str,
    label: str,
    status: str,
    usage: Usage | None,
    *,
    trial_id: str,
    **evidence: Any,
) -> None:
    folder = run_dir / "job_evidence"
    try:
        write_atomic(
            folder / f"{uuid.UUID(trial_id).hex}.json",
            json.dumps(
                {
                    "job": job,
                    "label": label,
                    "status": status,
                    "trial_id": trial_id,
                    **evidence,
                    "tokens": usage.reported_tokens if usage is not None else None,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
        )
    except OSError:
        logger.exception("Cannot save %s comparison evidence", job)


def _baseline_failure(result: types.CallToolResult) -> bool:
    if result.isError:
        return True
    for block in result.content:
        if isinstance(block, types.TextContent):
            try:
                payload = json.loads(block.text)
            except ValueError:
                continue
            if isinstance(payload, dict) and (
                payload.get("ok") is False
                or (set(payload) == {"error"} and isinstance(payload["error"], str))
            ):
                return True
    return False


@contextmanager
def gateway_trial_config(
    base: Path | None, run_dir: Path, job: str, trial_id: str
) -> Iterator[Path | None]:
    """Bind every baseline server instance for this dispatch, including repair rounds."""
    if base is None or job not in GATEWAY_JOBS:
        yield base
        return
    role_path = base.parent / f"mcp_config.{job}.json"
    source = role_path if role_path.is_file() else base
    if not source.is_file():
        yield base
        return
    with tempfile.TemporaryDirectory(prefix="kiln-gateway-trial-") as folder:
        config = json.loads(source.read_text(encoding="utf-8"))
        for name, server in config.get("mcpServers", {}).items():
            if name == "kiln_harness_tuner_gateway":
                server["args"] += ["--trial-session", trial_id]
            elif name == "skill_installer":
                server["args"] += [
                    "--run-dir",
                    str(run_dir.resolve()),
                    "--trial-session",
                    trial_id,
                ]
        rendered = Path(folder) / "mcp_config.json"
        rendered.write_text(json.dumps(config), encoding="utf-8")
        yield rendered


def observe_gateway(mcp: FastMCP, run_dir: Path, trial_id: str, source: str) -> None:
    """Wrap the MCP protocol handler so schema failures and unknown tools count too."""
    folder = run_dir / "job_evidence" / "gateway_calls" / uuid.UUID(trial_id).hex
    receipt = folder / f"{source}-{uuid.uuid4().hex}.jsonl"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        receipt.touch(exist_ok=False)
    except OSError:
        logger.exception("Cannot start %s evidence for session %s", source, trial_id)
        return

    handlers = mcp._mcp_server.request_handlers
    original = handlers[types.CallToolRequest]

    async def observed(request: types.CallToolRequest):
        failed = True
        try:
            response = await original(request)
            if isinstance(response.root, types.CallToolResult):
                failed = _baseline_failure(response.root)
            return response
        finally:
            # Every subprocess owns its file; concurrent sessions and resumes add
            # their own receipts. No tool arguments or responses are persisted.
            try:
                with receipt.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps({"failed": failed}) + "\n")
            except OSError:
                logger.exception(
                    "Cannot save %s tool evidence for session %s", source, trial_id
                )

    handlers[types.CallToolRequest] = observed


def summarize(run_dir: Path) -> dict[str, dict[str, int | None]]:
    """A null total has incomplete evidence. An absent role was not recorded."""
    folder = run_dir / "job_evidence"
    sessions: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for path in folder.glob("*.json"):
        record = json.loads(path.read_text(encoding="utf-8"))
        job = record["job"]
        if job not in GATEWAY_JOBS and job not in {
            "generality_review",
            "integrity_review",
        }:
            raise ValueError(f"Unknown job in {path.name}")
        sessions[job].append(record)
    if not sessions:
        raise ValueError("No dispatch evidence in this run. Check the CLI transcripts.")
    # Only the candidate emitted receipts before the two-mode observer.
    connections = {
        r.get("connection", "kiln-mcp") for rows in sessions.values() for r in rows
    }
    if len(connections) != 1 or not connections <= {"gateway", "kiln-mcp"}:
        raise ValueError(
            "The dispatch receipts do not identify a single connection mode."
        )
    trial_ids = {r.get("trial_id") for rows in sessions.values() for r in rows}
    if any(
        path.name not in trial_ids for path in (folder / "gateway_calls").glob("*/")
    ):
        raise ValueError(
            "A gateway observer has no dispatch receipt. Check the run transcripts."
        )
    result = {}
    for job, records in sorted(sessions.items()):
        tokens: int | None = 0
        for record in records:
            if not record.get("trial_id") or record["tokens"] is None:
                tokens = None
                break
            tokens += record["tokens"]
        failed: int | None
        if any(r["status"] == "started" for r in records):
            failed = None
        elif records[0].get("connection") == "gateway":
            # Offline reviewers receive neither of the two Kiln MCP servers.
            required = {"gateway"} if job in GATEWAY_JOBS else set()
            if job in {"create_experiment_rc", "probe"}:
                required.add("installer")
            failed = 0
            for record in records:
                path = folder / "gateway_calls" / uuid.UUID(record["trial_id"]).hex
                sources = set()
                for receipt in path.glob("*.jsonl"):
                    sources.add(receipt.name.split("-", 1)[0])
                    for line in receipt.read_text(encoding="utf-8").splitlines():
                        failed += int(json.loads(line)["failed"])
                if not required.issubset(sources):
                    failed = None
                    break
        elif job in GATEWAY_JOBS and any(
            r.get("call_observer_version") != 1 for r in records
        ):
            failed = None
        else:
            failed = sum(r["failed_calls"] for r in records)
        result[job] = {
            "sessions": len(records),
            "failed_calls": failed,
            "tokens": tokens,
        }
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    args = parser.parse_args()
    write_line(json.dumps(summarize(args.run_dir), indent=2))


if __name__ == "__main__":
    main()
