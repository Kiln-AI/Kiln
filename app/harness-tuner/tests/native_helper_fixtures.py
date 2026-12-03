from typing import Any

from test_quarantine import TASK

PROJECT = "424242748186"
BASE = f"/api/projects/{PROJECT}/tasks/{TASK}"


# ------------------------------------------------------------ a fake Kiln


class FakeKiln:
    """Routes (method, path) to canned responses; records every call."""

    def __init__(self, routes: dict[tuple[str, str], Any]):
        self.routes = routes
        self.calls: list[tuple[str, str, Any, Any]] = []
        # The keyword options of each call (timeout, retries), by path.
        self.options: dict[str, dict[str, Any]] = {}

    async def __call__(self, method, path, query_params=None, body=None, **options):
        self.calls.append((method, path, query_params, body))
        self.options[path] = options
        value = self.routes.get((method, path))
        if callable(value):
            return value(query_params, body)
        if value is None:
            raise AssertionError(f"unrouted {method} {path}")
        return value
