"""Run the normal jq evaluator on a job's scoped JSON in a private process."""

import ctypes
import json
import multiprocessing
import os
import sys
from multiprocessing.connection import Connection
from time import monotonic

import jq

from kiln_ai.sandbox.spawn import start_process_with_light_main

_OUTPUT_BYTES = 8 * 1024 * 1024
_MEMORY_BYTES = 512 * 1024 * 1024
_TIMEOUT_SECONDS = 5


def _evaluate(sender: Connection, expression: str, body_text: str | None) -> None:
    try:
        # Job connections use Unix domain sockets. Import the POSIX-only
        # resource module here so the public MCP remains portable.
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
        output = (
            program.input_value(json.loads(body_text)).text()
            if body_text is not None
            else ""
        )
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
    """Compile a job's jq filter, or evaluate it when given a JSON body."""
    if os.name != "posix":
        raise ValueError("Job jq filtering requires POSIX process limits.")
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
