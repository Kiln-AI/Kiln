import asyncio
import logging
import unittest
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import anyio

from kiln_ai.datamodel.external_tool_server import ExternalToolServer, ToolServerType
from kiln_ai.run_context import clear_agent_run_id, get_agent_run_id
from kiln_ai.tools.mcp_session_manager import MCPSessionManager, mcp_session_scope


@asynccontextmanager
async def _transport_with_cancel_scope(*args, **kwargs):
    """Like the real MCP transports: holds an anyio task group (cancel scope)
    open for the lifetime of the session."""
    async with anyio.create_task_group():
        yield (MagicMock(), MagicMock(), None)


def _server(server_id: str) -> ExternalToolServer:
    server = ExternalToolServer(
        name=f"server_{server_id}",
        type=ToolServerType.remote_mcp,
        description="Test server",
        properties={"server_url": "http://example.com/mcp", "is_archived": False},
    )
    server.id = server_id
    return server


class TestCleanupAcrossTasks(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        MCPSessionManager._shared_instance = None
        clear_agent_run_id()

    def tearDown(self):
        clear_agent_run_id()
        MCPSessionManager._shared_instance = None

    async def test_cleanup_after_sessions_opened_in_child_tasks(self):
        session_obj = AsyncMock()
        servers = [_server("s1"), _server("s2")]

        with (
            patch(
                "kiln_ai.tools.mcp_session_manager.streamablehttp_client",
                _transport_with_cancel_scope,
            ),
            patch("kiln_ai.tools.mcp_session_manager.ClientSession") as session_cls,
            self.assertNoLogs("kiln_ai.tools.mcp_session_manager", logging.WARNING),
        ):
            session_cls.return_value.__aenter__.return_value = session_obj

            async with mcp_session_scope():
                run_id = get_agent_run_id()
                assert run_id is not None
                manager = MCPSessionManager.shared()

                async def open_in_child(server):
                    return await manager.get_or_create_session(server, run_id)

                # Each session is first opened inside a child task, like a
                # nested tool call served via asyncio.create_task / gather.
                tasks = [asyncio.create_task(open_in_child(s)) for s in servers]
                results = await asyncio.gather(*tasks)
                self.assertTrue(all(r is session_obj for r in results))
                self.assertEqual(len(manager._session_cache), 2)

            self.assertEqual(manager._session_cache, {})


if __name__ == "__main__":
    unittest.main()
