import json
import logging
import os
import re
import time
from functools import partial
from pathlib import Path
from typing import Any, Callable

from kiln_ai.utils.git_sync_protocols import SaveContext
from kiln_ai.utils.project_file_lock import project_config_transaction
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Match
from starlette.types import Receive, Scope, Send

from app.desktop.git_sync.config import get_git_sync_config, project_path_from_id
from app.desktop.git_sync.errors import (
    CorruptRepoError,
    GitAuthError,
    GitSyncError,
    RemoteUnreachableError,
    SyncConflictError,
    WriteLockTimeoutError,
)
from app.desktop.git_sync.git_sync_manager import GitSyncManager
from app.desktop.git_sync.registry import GitSyncRegistry

logger = logging.getLogger(__name__)

MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

PROJECT_ID_PATTERN = re.compile(r"^/api/projects/([^/]+)")

LONG_LOCK_HOLD_THRESHOLD = 5.0


def _is_dev_mode() -> bool:
    return os.environ.get("KILN_DEV_MODE", "false") == "true"


class _StreamingUnderWriteLock(Exception):
    """Sentinel raised when an SSE response is detected under the write lock.

    Raising inside an atomic_write block triggers rollback of any dirty
    changes. The middleware catches this sentinel just outside the block
    and returns a 500 JSON response.
    """


ERROR_MAP: dict[type[GitSyncError], tuple[int, str]] = {
    GitAuthError: (
        401,
        "Git authentication failed or expired. Re-import the project to "
        "reconnect with fresh credentials.",
    ),
    RemoteUnreachableError: (
        503,
        "Cannot sync with remote. Check your connection.",
    ),
    SyncConflictError: (
        409,
        "There was a problem saving. Please try again.",
    ),
    WriteLockTimeoutError: (
        503,
        "Another save is in progress. Please wait a moment and try again.",
    ),
    CorruptRepoError: (
        500,
        "Git repository is in an unexpected state.",
    ),
}


class GitSyncMiddleware(BaseHTTPMiddleware):
    """Wraps mutating requests with write lock + git commit/push.

    For non-mutating requests and non-auto-sync routes,
    passes through without buffering (preserves streaming responses).
    """

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await super().__call__(scope, receive, send)
            return

        request = Request(scope)
        endpoint = self._resolve_endpoint(request)

        if endpoint is None or not getattr(endpoint, "_git_sync_no_write_lock", False):
            await super().__call__(scope, receive, send)
            return

        await self._no_write_lock_asgi(scope, receive, send, request)

    def _local_config_context(self, request: Request) -> SaveContext | None:
        endpoint = self._resolve_endpoint(request)
        if not getattr(endpoint, "_kiln_config_reference_write", False):
            return None
        match = PROJECT_ID_PATTERN.match(request.url.path)
        if match and (path := project_path_from_id(match.group(1))):
            return partial(project_config_transaction, Path(path))
        return None

    async def _no_write_lock_asgi(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
        request: Request,
    ) -> None:
        """
        Handle requests with @no_write_lock decorator.

        This is a special case for endpoints that need to bypass the
        write lock. Common for SSE endpoints, where we want to preserve
        the streaming response.
        """
        manager = self._get_manager_for_request(request)
        if manager is None:
            local_context = self._local_config_context(request)
            if local_context is not None:
                request.state.local_config_save_context = local_context
            await self.app(scope, receive, send)
            return

        try:
            await manager.ensure_fresh_for_read()
        except GitSyncError as e:
            status, message = self._map_error(e)
            error_response = Response(
                content=json.dumps({"message": message}, ensure_ascii=False),
                status_code=status,
                media_type="application/json",
            )
            await error_response(scope, receive, send)
            return

        self._notify_background_sync(manager)
        scope.setdefault("state", {})
        scope["state"]["git_sync_manager"] = manager

        await self.app(scope, receive, send)

    async def dispatch(self, request: Request, call_next):  # type: ignore[override]
        # Note: unlike _no_write_lock_asgi, this path does NOT attach the
        # manager to request.state. Today no non-@no_write_lock endpoint
        # reads request.state.git_sync_manager (build_save_context callers
        # are all @no_write_lock). If you're adding build_save_context to a
        # regular read endpoint, add @no_write_lock to route it through the
        # ASGI bypass instead.
        manager = self._get_manager_for_request(request)

        if manager is None:
            if request.method in MUTATING_METHODS:
                local_context = self._local_config_context(request)
                if local_context is not None:
                    async with local_context():
                        return await self._unmatched_dispatch(request, call_next)
            return await self._unmatched_dispatch(request, call_next)

        endpoint = self._resolve_endpoint(request)
        if endpoint is None and _is_dev_mode():
            logger.warning(
                "GitSyncMiddleware: could not resolve endpoint for "
                "project-scoped URL %s %s. Falling back to HTTP-method-only "
                "lock decision. If this is a @no_write_lock SSE endpoint, "
                "the lock fallback may buffer the response.",
                request.method,
                request.url.path,
            )
        needs_lock = (
            request.method in MUTATING_METHODS
            or getattr(endpoint, "_git_sync_write_lock", False)
        ) and not getattr(endpoint, "_git_sync_no_write_lock", False)

        if not needs_lock:
            try:
                await manager.ensure_fresh_for_read()
            except GitSyncError as e:
                status, message = self._map_error(e)
                return Response(
                    content=json.dumps({"message": message}, ensure_ascii=False),
                    status_code=status,
                    media_type="application/json",
                )
            self._notify_background_sync(manager)

            response = await call_next(request)

            if _is_dev_mode():
                return await self._dev_mode_dirty_check(request, response, manager)

            return response

        self._notify_background_sync(manager)
        lock_start = time.monotonic()
        try:
            async with manager.atomic_write(
                f"{request.method} {request.url.path}",
                requires_original_head=lambda: bool(
                    getattr(request.state, "requires_original_head", False)
                ),
            ):
                response = await call_next(request)

                content_type = response.headers.get("content-type", "")
                if "text/event-stream" in content_type:
                    logger.error(
                        "Streaming response under write lock for %s %s -- "
                        "use @no_write_lock instead",
                        request.method,
                        request.url.path,
                    )
                    raise _StreamingUnderWriteLock()

                body_chunks: list[bytes] = []
                # body_iterator is always present on StreamingResponse from
                # call_next; the union type includes None only because the
                # base Response class doesn't guarantee it.
                async for chunk in response.body_iterator:  # type: ignore[union-attr]
                    body_chunks.append(chunk)
                body = b"".join(body_chunks)

                held = time.monotonic() - lock_start
                if held > LONG_LOCK_HOLD_THRESHOLD:
                    logger.warning(
                        "Write lock held %.1fs for %s %s -- consider @no_write_lock",
                        held,
                        request.method,
                        request.url.path,
                    )

                proxy = Response(
                    content=body,
                    status_code=response.status_code,
                    media_type=response.media_type,
                    background=response.background,
                )
                # Use raw_headers to preserve duplicate headers (e.g. Set-Cookie)
                # that dict(response.headers) would collapse.
                proxy.raw_headers = response.raw_headers
                return proxy

        except _StreamingUnderWriteLock:
            return Response(
                content=json.dumps(
                    {
                        "message": "Internal error: streaming endpoint missing @no_write_lock decorator."
                    },
                    ensure_ascii=False,
                ),
                status_code=500,
                media_type="application/json",
            )
        except GitSyncError as e:
            status, message = self._map_error(e)
            return Response(
                content=json.dumps({"message": message}, ensure_ascii=False),
                status_code=status,
                media_type="application/json",
            )

    async def _dev_mode_dirty_check(
        self,
        request: Request,
        response: Response,
        manager: GitSyncManager,
    ) -> Response:
        """In dev mode, surface missing write locks immediately.

        Runs only on the regular read path (not write-locked, not
        @no_write_lock). If the response is SSE, log the missing decorator.
        If the repo is dirty, log the offending request and return 500.
        """
        content_type = response.headers.get("content-type", "")
        if "text/event-stream" in content_type:
            logger.error(
                "DEV MODE: SSE endpoint missing @no_write_lock: %s %s",
                request.method,
                request.url.path,
            )
            return response

        dirty = await manager.get_dirty_file_paths_unless_writing()
        if dirty:
            logger.error(
                "DEV MODE: Request left repo dirty without write lock! "
                "(May also be caused by a parallel request with @no_write_lock "
                "mid-atomic_write — check all recent logs before blaming this request.)\n"
                "  API: %s %s\n  Project: %s\n  Dirty files: %s",
                request.method,
                request.url.path,
                manager.repo_path,
                dirty,
            )
            return Response(
                content=json.dumps(
                    {
                        "message": "Dev mode: this endpoint wrote files without "
                        "holding a write lock, or a parallel request is "
                        "mid-write. See server logs for details."
                    },
                    ensure_ascii=False,
                ),
                status_code=500,
                media_type="application/json",
            )

        return response

    async def _unmatched_dispatch(self, request: Request, call_next) -> Response:
        """Handle requests whose URL does not match /api/projects/{id}/...

        In dev mode, after any request completes, sweep all cached managers
        for dirty repos. A dirty repo here means the endpoint wrote project
        files but lives outside the middleware-matched URL prefix, silently
        bypassing git commit/push. This runs on all methods (not just
        mutating ones) to match the dev-mode dirty check on matched URLs,
        since a GET that dirties a synced repo is also a bug worth surfacing.

        Only detects projects whose manager is currently cached in the
        registry (i.e. accessed at least once this session). Projects
        configured for auto-sync but not yet opened would be missed.
        """
        response = await call_next(request)

        if not _is_dev_mode():
            return response

        for mgr in GitSyncRegistry.all_managers():
            dirty = await mgr.get_dirty_file_paths_unless_writing()
            if dirty:
                logger.error(
                    "DEV MODE: Non-project-scoped endpoint wrote to a synced repo! "
                    "Endpoints that write project files MUST live under "
                    "/api/projects/{project_id}/... so GitSyncMiddleware can "
                    "commit and push changes.\n"
                    "(May also be caused by a parallel request with @no_write_lock "
                    "mid-atomic_write — check all recent logs before blaming this request.)\n"
                    "  API: %s %s\n  Repo: %s\n  Dirty files: %s",
                    request.method,
                    request.url.path,
                    mgr.repo_path,
                    dirty,
                )
                return Response(
                    content=json.dumps(
                        {
                            "message": "Dev mode: a non-project-scoped endpoint wrote "
                            "to a synced repo without going through "
                            "GitSyncMiddleware. See server logs for details."
                        },
                        ensure_ascii=False,
                    ),
                    status_code=500,
                    media_type="application/json",
                )

        return response

    def _resolve_endpoint(self, request: Request) -> Callable[..., Any] | None:
        """Resolve the endpoint function for this request by matching routes.

        BaseHTTPMiddleware runs before routing, so request.scope["endpoint"]
        is not yet populated. We manually match against the app's routes to
        find the endpoint and read decorator attributes.

        Note: This performs a linear scan over all registered routes on each
        request. This is acceptable for typical apps with tens-to-low-hundreds
        of routes, but would need revisiting for very large route tables.
        """
        app = request.scope.get("app")
        if app is None:
            return None
        for route in app.routes:
            match, scope = route.matches(request.scope)
            if match == Match.FULL:
                return scope.get("endpoint")
        return None

    def _get_manager_for_request(self, request: Request) -> GitSyncManager | None:
        """Extract project_id from URL, resolve to path, return manager if auto-sync enabled.

        Keep the project_id -> manager resolution below in sync with the request-free
        copy in save_context.get_manager_for_project (used by background job workers).
        """
        match = PROJECT_ID_PATTERN.match(request.url.path)
        if match is None:
            return None

        project_id = match.group(1)
        project_path = project_path_from_id(project_id)
        if project_path is None:
            return None
        config = get_git_sync_config(project_path)
        if config is None:
            return None

        if config["sync_mode"] != "auto":
            return None

        clone_path = config.get("clone_path")
        if clone_path is None:
            return None

        return GitSyncRegistry.get_or_create(
            repo_path=Path(clone_path),
            remote_name=config["remote_name"],
            pat_token=config.get("pat_token"),
            oauth_token=config.get("oauth_token"),
            auth_mode=config["auth_mode"],
        )

    def _notify_background_sync(self, manager: GitSyncManager) -> None:
        """Notify background sync of activity to prevent idle pause."""
        bg_sync = GitSyncRegistry.get_background_sync(manager.repo_path)
        if bg_sync is not None:
            bg_sync.notify_request()

    def _map_error(self, error: GitSyncError) -> tuple[int, str]:
        for error_type, (status, message) in ERROR_MAP.items():
            if isinstance(error, error_type):
                return status, message
        return 500, "An unexpected git sync error occurred."
