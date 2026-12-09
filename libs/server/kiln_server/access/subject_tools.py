"""The Kiln state tools that a subject's tools can reach.

A Kiln state tool reads or changes the project itself: `call_kiln_api` sends REST
calls without a connection role, and the memory tools read and write every memory
record. A subject that holds one can read held-out items and write them where a
scoped connection reads.
"""

from collections import deque
from collections.abc import Iterable

from kiln_ai.datamodel.project import Project
from kiln_ai.datamodel.run_config import (
    KilnAgentRunConfigProperties,
    RunConfigProperties,
)
from kiln_ai.datamodel.tool_id import (
    CODE_TOOL_ID_PREFIX,
    KILN_TASK_TOOL_ID_PREFIX,
    MEMORY_TOOL_ID_PREFIX,
    KilnBuiltInToolId,
)
from kiln_ai.tools.openenv_reach import ToolReachWalk


class UnverifiableToolError(ValueError):
    """A code tool or Kiln task tool whose reachable tools cannot be read."""

    def __init__(self, tool_id: str) -> None:
        self.tool_id = tool_id
        super().__init__(f"Cannot read the tools reachable from {tool_id}.")


def is_kiln_state_tool(tool_id: str) -> bool:
    return tool_id == KilnBuiltInToolId.CALL_KILN_API.value or tool_id.startswith(
        MEMORY_TOOL_ID_PREFIX
    )


def run_config_tool_ids(properties: RunConfigProperties) -> list[str]:
    if not isinstance(properties, KilnAgentRunConfigProperties):
        return []
    tools_config = properties.tools_config
    return list(tools_config.tools) if tools_config and tools_config.tools else []


def kiln_state_tools(project: Project, tool_ids: Iterable[str]) -> list[str]:
    """The Kiln state tools reached by `tool_ids`: directly, through the allowlists
    of code tools, and through the run configs of Kiln task tools, to any depth.

    Raises UnverifiableToolError for a code tool or Kiln task tool that is missing
    or whose run config cannot be read.
    """
    walk = ToolReachWalk(project)
    pending = deque(tool_ids)
    seen: set[str] = set()
    reached: list[str] = []
    while pending:
        tool_id = pending.popleft()
        if tool_id in seen:
            continue
        seen.add(tool_id)
        if is_kiln_state_tool(tool_id):
            reached.append(tool_id)
            continue
        if not tool_id.startswith((CODE_TOOL_ID_PREFIX, KILN_TASK_TOOL_ID_PREFIX)):
            continue
        expansion = walk.expand(tool_id)
        if expansion is None:
            raise UnverifiableToolError(tool_id)
        pending.extend(expansion[1])
    return reached
