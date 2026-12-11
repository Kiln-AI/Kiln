from typing import Callable, TypeVar

from fastapi import Request
from kiln_ai.utils.git_sync_protocols import AtomicWriteCapable, SaveContext

F = TypeVar("F", bound=Callable)


def config_reference_write(fn: F) -> F:
    """This endpoint writes configs or their references inspected by tuner archival."""
    fn._kiln_config_reference_write = True  # type: ignore[attr-defined]
    return fn


def write_lock(fn: F) -> F:
    """Mark a GET endpoint as requiring the git sync write lock.

    Use on GET endpoints that perform mutations (e.g., browser limitations
    requiring GET for a mutating action).
    """
    fn._git_sync_write_lock = True  # type: ignore[attr-defined]
    return fn


def no_write_lock(fn: F) -> F:
    """Mark a mutating endpoint as NOT requiring the git sync write lock.

    Use on long-running endpoints (e.g., SSE eval batch jobs) that manage
    their own lock scopes and commit cycle.
    """
    fn._git_sync_no_write_lock = True  # type: ignore[attr-defined]
    return fn


def build_save_context(request: Request) -> SaveContext | None:
    """Give a runner the desktop transaction for each save in a streaming request."""
    manager: AtomicWriteCapable | None = getattr(
        request.state, "git_sync_manager", None
    )
    if manager is None:
        return getattr(request.state, "local_config_save_context", None)

    context = f"{request.method} {request.url.path}"

    def factory():
        return manager.atomic_write(context=context)

    return factory
