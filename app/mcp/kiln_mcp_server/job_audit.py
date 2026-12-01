"""A host hook for the result of a tool invoked on a bound job request."""

from typing import Protocol


class JobAudit(Protocol):
    def skill_result(self, path: str, success: bool) -> None: ...

    def api_result(self, method: str, path: str, success: bool) -> None: ...
