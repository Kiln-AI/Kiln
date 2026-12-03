"""Run the normal jq evaluator on an MCP response in a private process."""

import ctypes
import json
import multiprocessing
import os
import re
import sys
from multiprocessing.connection import Connection
from time import monotonic

import jq

from kiln_ai.sandbox.spawn import start_process_with_light_main

_OUTPUT_BYTES = 8 * 1024 * 1024
_MEMORY_BYTES = 512 * 1024 * 1024
_TIMEOUT_SECONDS = 5


def _portable_projection(expression: str, body_text: str | None) -> str:
    """Evaluate field paths, array indexes and pipes without a native jq runtime."""
    steps: list[str | int | slice | None] = []
    for part in expression.split("|"):
        part = part.strip()
        if part == "length":
            steps.append(None)
            continue
        if part == ".":
            continue
        pos = 0
        for match in re.finditer(
            r"\.([A-Za-z_][A-Za-z_0-9]*)|\.?\[(-?[0-9]+)\]|\.?\[(-?[0-9]+)?:(-?[0-9]+)?\]",
            part,
        ):
            if pos != match.start():
                break
            field, index, start, stop = match.groups()
            if field is not None:
                steps.append(field)
            elif index is not None:
                steps.append(int(index))
            else:
                steps.append(
                    slice(int(start) if start else None, int(stop) if stop else None)
                )
            pos = match.end()
        if not part.startswith(".") or pos != len(part):
            raise ValueError(
                "This platform supports jq field paths, array indexes, slices, length and pipes. Use paging or save_to_tmpfile for other filters."
            )
    if body_text is None:
        return ""
    try:
        value = json.loads(body_text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Response is not valid JSON: {exc}") from None
    for step in steps:
        if step is None:
            if isinstance(value, (list, dict, str)):
                value = len(value)
            elif value is None:
                value = 0
            elif type(value) in (int, float):
                value = abs(value)
            else:
                raise ValueError("jq filter error: this value has no length.")
            continue
        if value is None:
            continue
        if isinstance(step, str) and isinstance(value, dict):
            value = value.get(step)
        elif isinstance(step, slice) and isinstance(value, (list, str)):
            value = value[step]
        elif isinstance(step, int) and isinstance(value, list):
            value = value[step] if -len(value) <= step < len(value) else None
        else:
            raise ValueError(
                "jq filter error: the field or index cannot select from this value."
            )
    output = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if len(output.encode("utf-8")) > _OUTPUT_BYTES:
        raise ValueError("jq output exceeds 8 MiB.")
    return output


def _evaluate(sender: Connection, expression: str, body_text: str | None) -> None:
    try:
        import resource

        with open(os.devnull, "rb+") as devnull:
            for fd in (0, 1, 2):
                os.dup2(devnull.fileno(), fd)
        os.chdir("/")
        os.environ.clear()
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_CPU, (_TIMEOUT_SECONDS, _TIMEOUT_SECONDS))
        if sys.platform.startswith("linux"):
            resource.setrlimit(resource.RLIMIT_AS, (_MEMORY_BYTES, _MEMORY_BYTES))
        # The fresh worker has already imported libjq. From this point on even
        # module compilation cannot open a file. Only the result pipe is used.
        resource.setrlimit(resource.RLIMIT_NOFILE, (0, 0))
        program = jq.compile(expression)
        output = ""
        if body_text is not None:
            try:
                parsed = json.loads(body_text)
            except json.JSONDecodeError as exc:
                sender.send_bytes(b"?" + str(exc).encode("utf-8")[:2048])
                return
            output = program.input_value(parsed).text()
        encoded = output.encode("utf-8")
        if len(encoded) > _OUTPUT_BYTES:
            raise ValueError("jq output exceeds 8 MiB.")
        sender.send_bytes(b"=" + encoded)
    except Exception as exc:
        sender.send_bytes(b"!" + str(exc).encode("utf-8", "replace")[:2048])
    finally:
        sender.close()


def _darwin_memory_bytes(pid: int) -> int | None:
    # macOS provides no enforcing RLIMIT_AS. libproc's RUSAGE_INFO_V0
    # layout is a 16-byte UUID followed by ten uint64 counters. The seventh
    # counter is ri_resident_size (see sys/resource.h).
    usage = (ctypes.c_uint64 * 12)()
    libproc = ctypes.CDLL("/usr/lib/libproc.dylib")
    if libproc.proc_pid_rusage(pid, 0, ctypes.byref(usage)) != 0:
        return None
    return usage[8]


def run_job_jq(expression: str, body_text: str | None = None) -> str:
    """Compile an MCP response filter, or evaluate it when given a JSON body."""
    if os.name != "posix":
        return _portable_projection(expression, body_text)
    context = multiprocessing.get_context("spawn")
    reader, writer = context.Pipe(duplex=False)
    child = context.Process(
        target=_evaluate, args=(writer, expression, body_text), daemon=True
    )
    try:
        start_process_with_light_main(child)
        writer.close()
        deadline = monotonic() + _TIMEOUT_SECONDS
        while not reader.poll(0.05):
            if monotonic() >= deadline:
                raise ValueError("jq filter exceeded its time limit.")
            if sys.platform == "darwin" and child.pid:
                memory = _darwin_memory_bytes(child.pid)
                if memory is None:
                    # It may have sent the answer and exited just after poll().
                    if reader.poll(0.05):
                        break
                    raise ValueError("Could not check jq worker memory.")
                if memory > _MEMORY_BYTES:
                    raise ValueError("jq filter exceeded its memory limit.")
        reply = reader.recv_bytes(_OUTPUT_BYTES + 1)
        if reply.startswith(b"?"):
            raise ValueError("Response is not valid JSON: " + reply[1:].decode("utf-8"))
        if not reply.startswith(b"="):
            raise ValueError("jq filter error: " + reply[1:].decode("utf-8", "replace"))
        return reply[1:].decode("utf-8")
    except (EOFError, OSError) as exc:
        raise ValueError(
            "jq worker could not return a result within its limits."
        ) from exc
    finally:
        writer.close()
        reader.close()
        if child.pid is not None:
            if child.is_alive():
                child.kill()
            child.join()
        child.close()
