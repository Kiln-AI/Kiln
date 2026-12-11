from unittest.mock import AsyncMock, patch

import pytest
from mcp.types import (
    CallToolResult,
    ContentBlock,
    ImageContent,
    ListToolsResult,
    TextContent,
    Tool,
)

from kiln_ai.datamodel.external_tool_server import (
    ExternalToolServer,
    ToolServerType,
)
from kiln_ai.datamodel.tool_id import MCP_REMOTE_TOOL_ID_PREFIX
from kiln_ai.tools.mcp_server_tool import MCPServerTool
from kiln_ai.tools.mcp_session_manager import MCPSessionManager


def _configure_ephemeral_mcp_client_mock(
    mock_session_manager, mock_session: AsyncMock
) -> None:
    mock_cm = AsyncMock()
    mock_cm.__aenter__ = AsyncMock(return_value=mock_session)
    mock_cm.__aexit__ = AsyncMock(return_value=False)
    mock_session_manager.shared.return_value.mcp_client.return_value = mock_cm


class TestMCPServerTool:
    """Unit tests for MCPServerTool."""

    @pytest.mark.asyncio
    async def test_constructor(self):
        """Test MCPServerTool initialization."""
        server = ExternalToolServer(
            name="test_server",
            type=ToolServerType.remote_mcp,
            description="Test server",
            properties={
                "server_url": "https://example.com",
                "is_archived": False,
            },
        )

        tool = MCPServerTool(server, "test_tool")

        # Check ID pattern - uses server's generated ID, not name
        tool_id = await tool.id()
        assert tool_id.startswith(MCP_REMOTE_TOOL_ID_PREFIX)
        assert tool_id.endswith("::test_tool")
        assert await tool.name() == "test_tool"
        # Note: description() now loads properties, so we can't test "Not Loaded" state
        # Instead we verify that _tool is initially None before properties are loaded
        assert tool._tool_server_model == server
        assert tool._tool is None

    @pytest.mark.asyncio
    @patch("kiln_ai.tools.mcp_server_tool.get_agent_run_id")
    @patch("kiln_ai.tools.mcp_server_tool.MCPSessionManager")
    async def test_run_success(self, mock_session_manager, mock_get_run_id):
        """Test successful run() execution."""
        # Setup mocks
        mock_get_run_id.return_value = "test_run_123"
        mock_session = AsyncMock()
        mock_session_manager.shared.return_value.get_or_create_session = AsyncMock(
            return_value=mock_session
        )

        result_content = [TextContent(type="text", text="Success result")]
        call_result = CallToolResult(content=result_content, isError=False)  # type: ignore
        mock_session.call_tool.return_value = call_result

        server = ExternalToolServer(
            name="test_server",
            type=ToolServerType.remote_mcp,
            properties={
                "server_url": "https://example.com",
                "is_archived": False,
            },
        )
        tool = MCPServerTool(server, "test_tool")

        result = await tool.run(param1="value1", param2="value2")

        assert result.output == "Success result"
        mock_session.call_tool.assert_called_once_with(
            name="test_tool", arguments={"param1": "value1", "param2": "value2"}
        )

    @pytest.mark.asyncio
    @patch("kiln_ai.tools.mcp_server_tool.get_agent_run_id")
    @patch("kiln_ai.tools.mcp_server_tool.MCPSessionManager")
    async def test_run_structured_content(self, mock_session_manager, mock_get_run_id):
        """Test run() uses structuredContent when present."""
        mock_get_run_id.return_value = "test_run_123"
        mock_session = AsyncMock()
        mock_session_manager.shared.return_value.get_or_create_session = AsyncMock(
            return_value=mock_session
        )

        call_result = CallToolResult(
            content=[],
            structuredContent={"status": "ok"},
            isError=False,
        )
        mock_session.call_tool.return_value = call_result

        server = ExternalToolServer(
            name="test_server",
            type=ToolServerType.remote_mcp,
            properties={
                "server_url": "https://example.com",
                "is_archived": False,
            },
        )
        tool = MCPServerTool(server, "test_tool")

        result = await tool.run()

        assert result.output == '{"status": "ok"}'

    @pytest.mark.asyncio
    @patch("kiln_ai.tools.mcp_server_tool.get_agent_run_id")
    @patch("kiln_ai.tools.mcp_server_tool.MCPSessionManager")
    async def test_run_empty_content(self, mock_session_manager, mock_get_run_id):
        """Test run() with empty content raises ValueError."""
        mock_get_run_id.return_value = "test_run_123"
        mock_session = AsyncMock()
        mock_session_manager.shared.return_value.get_or_create_session = AsyncMock(
            return_value=mock_session
        )

        call_result = CallToolResult(
            content=list[ContentBlock]([]),
            isError=False,  # type: ignore
        )
        mock_session.call_tool.return_value = call_result

        server = ExternalToolServer(
            name="test_server",
            type=ToolServerType.remote_mcp,
            properties={
                "server_url": "https://example.com",
                "is_archived": False,
            },
        )
        tool = MCPServerTool(server, "test_tool")

        with pytest.raises(ValueError, match="Tool returned no content"):
            await tool.run()

    @pytest.mark.asyncio
    @patch("kiln_ai.tools.mcp_server_tool.get_agent_run_id")
    @patch("kiln_ai.tools.mcp_server_tool.MCPSessionManager")
    async def test_run_non_text_content_error(
        self, mock_session_manager, mock_get_run_id
    ):
        """Test run() raises error when first content is not TextContent."""
        mock_get_run_id.return_value = "test_run_123"
        mock_session = AsyncMock()
        mock_session_manager.shared.return_value.get_or_create_session = AsyncMock(
            return_value=mock_session
        )

        result_content = [
            ImageContent(type="image", data="base64data", mimeType="image/png")
        ]
        call_result = CallToolResult(content=result_content, isError=False)  # type: ignore
        mock_session.call_tool.return_value = call_result

        server = ExternalToolServer(
            name="test_server",
            type=ToolServerType.remote_mcp,
            properties={
                "server_url": "https://example.com",
                "is_archived": False,
            },
        )
        tool = MCPServerTool(server, "test_tool")

        with pytest.raises(ValueError, match="First block must be a text block"):
            await tool.run()

    @pytest.mark.asyncio
    @patch("kiln_ai.tools.mcp_server_tool.get_agent_run_id")
    @patch("kiln_ai.tools.mcp_server_tool.MCPSessionManager")
    async def test_run_error_result_no_text_content(
        self, mock_session_manager, mock_get_run_id
    ):
        """Test run() returns Unknown error when isError=True with no TextContent."""
        mock_get_run_id.return_value = "test_run_123"
        mock_session = AsyncMock()
        mock_session_manager.shared.return_value.get_or_create_session = AsyncMock(
            return_value=mock_session
        )

        # Return ImageContent instead of TextContent
        result_content = [
            ImageContent(type="image", data="base64data", mimeType="image/png")
        ]
        call_result = CallToolResult(
            content=list[ContentBlock](result_content),
            isError=True,  # type: ignore
        )
        mock_session.call_tool.return_value = call_result

        server = ExternalToolServer(
            name="test_server",
            type=ToolServerType.remote_mcp,
            properties={
                "server_url": "https://example.com",
                "is_archived": False,
            },
        )
        tool = MCPServerTool(server, "test_tool")

        result = await tool.run()

        assert result.output == "Unknown error"
        assert result.is_error is True
        assert result.error_message == "Unknown error"

    @pytest.mark.asyncio
    @patch("kiln_ai.tools.mcp_server_tool.get_agent_run_id")
    @patch("kiln_ai.tools.mcp_server_tool.MCPSessionManager")
    async def test_run_error_result(self, mock_session_manager, mock_get_run_id):
        """Test run() returns structured error when tool returns isError=True."""
        mock_get_run_id.return_value = "test_run_123"
        mock_session = AsyncMock()
        mock_session_manager.shared.return_value.get_or_create_session = AsyncMock(
            return_value=mock_session
        )

        result_content = [TextContent(type="text", text="Error occurred")]
        call_result = CallToolResult(
            content=list[ContentBlock](result_content),
            isError=True,  # type: ignore
        )
        mock_session.call_tool.return_value = call_result

        server = ExternalToolServer(
            name="test_server",
            type=ToolServerType.remote_mcp,
            properties={
                "server_url": "https://example.com",
                "is_archived": False,
            },
        )
        tool = MCPServerTool(server, "test_tool")

        result = await tool.run()

        assert result.output == "Error occurred"
        assert result.is_error is True
        assert result.error_message == "Error occurred"

    @pytest.mark.asyncio
    @patch("kiln_ai.tools.mcp_server_tool.get_agent_run_id")
    @patch("kiln_ai.tools.mcp_server_tool.MCPSessionManager")
    async def test_run_multiple_content_blocks_error(
        self, mock_session_manager, mock_get_run_id
    ):
        """Test run() raises error when tool returns multiple content blocks."""
        mock_get_run_id.return_value = "test_run_123"
        mock_session = AsyncMock()
        mock_session_manager.shared.return_value.get_or_create_session = AsyncMock(
            return_value=mock_session
        )

        result_content = [
            TextContent(type="text", text="First block"),
            TextContent(type="text", text="Second block"),
        ]
        call_result = CallToolResult(content=result_content, isError=False)  # type: ignore
        mock_session.call_tool.return_value = call_result

        server = ExternalToolServer(
            name="test_server",
            type=ToolServerType.remote_mcp,
            properties={
                "server_url": "https://example.com",
                "is_archived": False,
            },
        )
        tool = MCPServerTool(server, "test_tool")

        with pytest.raises(
            ValueError, match="Tool returned multiple content blocks, expected one"
        ):
            await tool.run()

    @pytest.mark.asyncio
    @patch("kiln_ai.tools.mcp_server_tool.get_agent_run_id")
    @patch("kiln_ai.tools.mcp_server_tool.MCPSessionManager")
    async def test_call_tool_success(self, mock_session_manager, mock_get_run_id):
        """Test _call_tool() method."""
        mock_get_run_id.return_value = "test_run_123"
        mock_session = AsyncMock()
        mock_session_manager.shared.return_value.get_or_create_session = AsyncMock(
            return_value=mock_session
        )

        result_content = [TextContent(type="text", text="Async result")]
        call_result = CallToolResult(content=result_content, isError=False)  # type: ignore
        mock_session.call_tool.return_value = call_result

        server = ExternalToolServer(
            name="test_server",
            type=ToolServerType.remote_mcp,
            properties={
                "server_url": "https://example.com",
                "is_archived": False,
            },
        )
        tool = MCPServerTool(server, "test_tool")

        result = await tool._call_tool(arg1="test", arg2=123)

        assert result == call_result
        mock_session.call_tool.assert_called_once_with(
            name="test_tool", arguments={"arg1": "test", "arg2": 123}
        )

    @pytest.mark.asyncio
    @patch("kiln_ai.tools.mcp_server_tool.get_agent_run_id", return_value=None)
    @patch("kiln_ai.tools.mcp_server_tool.MCPSessionManager")
    async def test_get_tool_success(self, mock_session_manager, _mock_get_run_id):
        """Test _get_tool() method finds tool successfully."""
        mock_session = AsyncMock()
        _configure_ephemeral_mcp_client_mock(mock_session_manager, mock_session)

        # Mock tools list
        target_tool = Tool(
            name="target_tool",
            description="Target tool description",
            inputSchema={"type": "object", "properties": {"param": {"type": "string"}}},
        )
        other_tool = Tool(name="other_tool", description="Other tool", inputSchema={})

        tools_result = ListToolsResult(tools=[other_tool, target_tool])
        mock_session.list_tools = AsyncMock(return_value=tools_result)

        server = ExternalToolServer(
            name="test_server",
            type=ToolServerType.remote_mcp,
            properties={
                "server_url": "https://example.com",
                "is_archived": False,
            },
        )
        tool = MCPServerTool(server, "target_tool")

        result = await tool._get_tool("target_tool")

        assert result == target_tool
        mock_session.list_tools.assert_called_once()

    @pytest.mark.asyncio
    @patch("kiln_ai.tools.mcp_server_tool.get_agent_run_id", return_value=None)
    @patch("kiln_ai.tools.mcp_server_tool.MCPSessionManager")
    async def test_get_tool_on_later_page(self, mock_session_manager, _mock_get_run_id):
        """Test _get_tool() follows nextCursor to find a tool on a later page."""
        mock_session = AsyncMock()
        _configure_ephemeral_mcp_client_mock(mock_session_manager, mock_session)

        first_tool = Tool(name="first_tool", inputSchema={})
        target_tool = Tool(name="target_tool", inputSchema={})
        mock_session.list_tools = AsyncMock(
            side_effect=[
                ListToolsResult(tools=[first_tool], nextCursor="page-2"),
                ListToolsResult(tools=[target_tool]),
            ]
        )

        server = ExternalToolServer(
            name="test_server",
            type=ToolServerType.remote_mcp,
            properties={
                "server_url": "https://example.com",
                "is_archived": False,
            },
        )
        tool = MCPServerTool(server, "target_tool")

        result = await tool._get_tool("target_tool")

        assert result == target_tool
        assert mock_session.list_tools.await_args.kwargs["params"].cursor == "page-2"

    @pytest.mark.asyncio
    @patch("kiln_ai.tools.mcp_server_tool.get_agent_run_id", return_value=None)
    @patch("kiln_ai.tools.mcp_server_tool.MCPSessionManager")
    async def test_get_tool_not_found(self, mock_session_manager, _mock_get_run_id):
        """Test _get_tool() raises error when tool not found."""
        mock_session = AsyncMock()
        _configure_ephemeral_mcp_client_mock(mock_session_manager, mock_session)

        # Mock tools list without target tool
        other_tool = Tool(name="other_tool", description="Other tool", inputSchema={})
        tools_result = ListToolsResult(tools=[other_tool])
        mock_session.list_tools = AsyncMock(return_value=tools_result)

        server = ExternalToolServer(
            name="test_server",
            type=ToolServerType.remote_mcp,
            properties={
                "server_url": "https://example.com",
                "is_archived": False,
            },
        )
        tool = MCPServerTool(server, "missing_tool")

        with pytest.raises(ValueError, match="Tool missing_tool not found"):
            await tool._get_tool("missing_tool")

    @pytest.mark.asyncio
    @patch("kiln_ai.tools.mcp_server_tool.get_agent_run_id", return_value=None)
    @patch("kiln_ai.tools.mcp_server_tool.MCPSessionManager")
    async def test_load_tool_properties_success(
        self, mock_session_manager, _mock_get_run_id
    ):
        """Test _load_tool_properties() updates tool properties."""
        mock_session = AsyncMock()
        _configure_ephemeral_mcp_client_mock(mock_session_manager, mock_session)

        # Mock tool with properties
        tool_def = Tool(
            name="test_tool",
            description="Loaded tool description",
            inputSchema={"type": "object", "properties": {"param": {"type": "string"}}},
        )
        tools_result = ListToolsResult(tools=[tool_def])
        mock_session.list_tools = AsyncMock(return_value=tools_result)

        server = ExternalToolServer(
            name="test_server",
            type=ToolServerType.remote_mcp,
            properties={
                "server_url": "https://example.com",
                "is_archived": False,
            },
        )
        tool = MCPServerTool(server, "test_tool")

        # Verify initial state - _tool is None before loading
        assert tool._tool is None

        # After loading properties, verify state
        description = await tool.description()
        assert description == "Loaded tool description"
        assert tool._parameters_schema == {
            "type": "object",
            "properties": {"param": {"type": "string"}},
        }
        assert tool._tool == tool_def

    @pytest.mark.asyncio
    @patch("kiln_ai.tools.mcp_server_tool.get_agent_run_id", return_value=None)
    @patch("kiln_ai.tools.mcp_server_tool.MCPSessionManager")
    async def test_load_tool_properties_no_description(
        self, mock_session_manager, _mock_get_run_id
    ):
        """Test _load_tool_properties() handles missing description."""
        mock_session = AsyncMock()
        _configure_ephemeral_mcp_client_mock(mock_session_manager, mock_session)

        # Mock tool without description
        tool_def = Tool(name="test_tool", description=None, inputSchema={})
        tools_result = ListToolsResult(tools=[tool_def])
        mock_session.list_tools = AsyncMock(return_value=tools_result)

        server = ExternalToolServer(
            name="test_server",
            type=ToolServerType.remote_mcp,
            properties={
                "server_url": "https://example.com",
                "is_archived": False,
            },
        )
        tool = MCPServerTool(server, "test_tool")

        await tool._load_tool_properties()

        assert await tool.description() == "N/A"

    @pytest.mark.asyncio
    @patch("kiln_ai.tools.mcp_server_tool.get_agent_run_id", return_value=None)
    @patch("kiln_ai.tools.mcp_server_tool.MCPSessionManager")
    async def test_load_tool_properties_no_input_schema(
        self, mock_session_manager, _mock_get_run_id
    ):
        """Test _load_tool_properties() handles missing inputSchema."""
        mock_session = AsyncMock()
        _configure_ephemeral_mcp_client_mock(mock_session_manager, mock_session)

        # Mock tool without inputSchema - actually test with empty dict since None is not allowed
        tool_def = Tool(name="test_tool", description="Test tool", inputSchema={})
        tools_result = ListToolsResult(tools=[tool_def])
        mock_session.list_tools = AsyncMock(return_value=tools_result)

        server = ExternalToolServer(
            name="test_server",
            type=ToolServerType.remote_mcp,
            properties={
                "server_url": "https://example.com",
                "is_archived": False,
            },
        )
        tool = MCPServerTool(server, "test_tool")

        await tool._load_tool_properties()

        # Should be empty object for now, our JSON schema validation will fail if properties are missing
        assert tool._parameters_schema == {"type": "object", "properties": {}}

    @pytest.mark.asyncio
    @patch("kiln_ai.tools.mcp_server_tool.get_agent_run_id", return_value=None)
    @patch("kiln_ai.tools.mcp_server_tool.MCPSessionManager")
    async def test_output_schema(self, mock_session_manager, _mock_get_run_id):
        """Test output_schema() returns MCP outputSchema."""
        mock_session = AsyncMock()
        _configure_ephemeral_mcp_client_mock(mock_session_manager, mock_session)

        tool_schema = {"type": "object", "properties": {"status": {"type": "string"}}}
        tool_def = Tool(
            name="test_tool",
            description="Test tool",
            inputSchema={"type": "object", "properties": {}},
            outputSchema=tool_schema,
        )
        tools_result = ListToolsResult(tools=[tool_def])
        mock_session.list_tools = AsyncMock(return_value=tools_result)

        server = ExternalToolServer(
            name="test_server",
            type=ToolServerType.remote_mcp,
            properties={
                "server_url": "https://example.com",
                "is_archived": False,
            },
        )
        tool = MCPServerTool(server, "test_tool")

        result = await tool.output_schema()

        assert result == tool_schema

    @pytest.mark.asyncio
    async def test_toolcall_definition(self):
        """Test toolcall_definition() returns proper OpenAI format."""
        server = ExternalToolServer(
            name="test_server",
            type=ToolServerType.remote_mcp,
            properties={
                "server_url": "https://example.com",
                "is_archived": False,
            },
        )
        tool = MCPServerTool(server, "test_tool")

        # Update properties to test the definition
        tool._description = "Test tool description"
        tool._parameters_schema = {
            "type": "object",
            "properties": {
                "param1": {"type": "string", "description": "First parameter"}
            },
            "required": ["param1"],
        }
        # Mark tool as loaded to avoid triggering _load_tool_properties()
        from mcp.types import Tool as MCPTool

        tool._tool = MCPTool(
            name="test_tool", description="Test tool description", inputSchema={}
        )

        definition = await tool.toolcall_definition()

        expected = {
            "type": "function",
            "function": {
                "name": "test_tool",
                "description": "Test tool description",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "param1": {"type": "string", "description": "First parameter"}
                    },
                    "required": ["param1"],
                },
            },
        }

        assert definition == expected


class TestMCPServerToolIntegration:
    """Integration tests for MCPServerTool using real services."""

    @pytest.fixture
    def echo_server(self, mcp_echo_http_url):
        """An echo server reachable over streamable HTTP."""
        return ExternalToolServer(
            name="echo_http",
            type=ToolServerType.remote_mcp,
            description="Echo MCP server over streamable HTTP",
            properties={
                "server_url": mcp_echo_http_url,
                "is_archived": False,
            },
        )

    @pytest.fixture
    async def agent_run_context(self):
        """A tool call needs an agent run context, so set one for the test.

        A tool call opens a session that the manager caches against the run id,
        so the session needs an explicit cleanup. Without it the session outlives
        the test and its transport fails to close with the event loop.
        """
        from kiln_ai.run_context import clear_agent_run_id, set_agent_run_id

        session_id = "test_run_mcp_integration"
        set_agent_run_id(session_id)
        try:
            yield session_id
        finally:
            try:
                await MCPSessionManager.shared().cleanup_session(session_id)
            finally:
                clear_agent_run_id()

    async def test_call_tool_success(self, echo_server, agent_run_context):
        """Test successful call_tool execution."""
        tool = MCPServerTool(echo_server, "echo")

        test_message = "Hello, world!"
        result = await tool._call_tool(message=test_message)

        # First block should be TextContent
        assert len(result.content) > 0
        text_content = result.content[0]
        assert isinstance(text_content, TextContent)
        assert (
            text_content.text == "Tool echo: " + test_message
        )  # 'Tool echo: Hello, world!'

    async def test_tool_run(self, echo_server, agent_run_context):
        tool = MCPServerTool(echo_server, "echo")
        test_message = "Hello, world!"

        run_result = await tool.run(message=test_message)
        assert run_result.output == "Tool echo: " + test_message
        assert run_result.is_error is False

    async def test_get_tool(self, echo_server):
        tool = MCPServerTool(echo_server, "echo")
        mcp_tool = await tool._get_tool("echo")
        assert mcp_tool.name == "echo"


class TestMCPServerToolAgentRunContext:
    """Unit tests for MCPServerTool with agent run context."""

    @pytest.fixture
    def clear_context(self):
        """Clear the agent run context before each test."""
        from kiln_ai.run_context import clear_agent_run_id

        clear_agent_run_id()
        yield
        clear_agent_run_id()

    @pytest.mark.asyncio
    @patch("kiln_ai.tools.mcp_server_tool.MCPSessionManager")
    async def test_call_tool_with_session_context(
        self, mock_session_manager, clear_context
    ):
        """Test that _call_tool uses get_or_create_session when run ID is set."""
        from kiln_ai.run_context import set_agent_run_id

        # Set a run context
        run_id = "test_run_123"
        set_agent_run_id(run_id)

        # Mock get_or_create_session as an async function
        mock_session = AsyncMock()
        mock_session_manager.shared.return_value.get_or_create_session = AsyncMock(
            return_value=mock_session
        )

        result_content = [TextContent(type="text", text="Test result")]
        call_result = CallToolResult(content=result_content, isError=False)  # type: ignore
        mock_session.call_tool.return_value = call_result

        server = ExternalToolServer(
            name="test_server",
            type=ToolServerType.remote_mcp,
            properties={
                "server_url": "https://example.com",
                "is_archived": False,
            },
        )
        tool = MCPServerTool(server, "test_tool")

        await tool._call_tool(param1="value1")

        # Verify get_or_create_session was called
        mock_session_manager.shared.return_value.get_or_create_session.assert_called_once_with(
            server, run_id
        )
        # Verify call_tool was called on the cached session
        mock_session.call_tool.assert_called_once_with(
            name="test_tool", arguments={"param1": "value1"}
        )

    @pytest.mark.asyncio
    @patch("kiln_ai.tools.mcp_server_tool.MCPSessionManager")
    async def test_call_tool_without_session_context_raises(
        self, mock_session_manager, clear_context
    ):
        """Test that _call_tool raises RuntimeError when called without a run ID."""
        server = ExternalToolServer(
            name="test_server",
            type=ToolServerType.remote_mcp,
            properties={
                "server_url": "https://example.com",
                "is_archived": False,
            },
        )
        tool = MCPServerTool(server, "test_tool")

        with pytest.raises(
            RuntimeError, match="MCP tool call attempted without an agent run context"
        ):
            await tool._call_tool(param1="value1")

        # Verify get_or_create_session was NOT called
        mock_session_manager.shared.return_value.get_or_create_session.assert_not_called()

    @pytest.mark.asyncio
    @patch("kiln_ai.tools.mcp_server_tool.MCPSessionManager")
    async def test_get_tool_with_session_context(
        self, mock_session_manager, clear_context
    ):
        """Test that _get_tool uses cached session when run ID is set."""
        from kiln_ai.run_context import set_agent_run_id

        # Set a run context
        run_id = "test_run_123"
        set_agent_run_id(run_id)

        # Mock get_or_create_session as an async function
        mock_session = AsyncMock()
        mock_session_manager.shared.return_value.get_or_create_session = AsyncMock(
            return_value=mock_session
        )

        # Mock tools list
        target_tool = Tool(
            name="target_tool",
            description="Target tool description",
            inputSchema={"type": "object", "properties": {"param": {"type": "string"}}},
        )
        tools_result = ListToolsResult(tools=[target_tool])
        mock_session.list_tools = AsyncMock(return_value=tools_result)

        server = ExternalToolServer(
            name="test_server",
            type=ToolServerType.remote_mcp,
            properties={
                "server_url": "https://example.com",
                "is_archived": False,
            },
        )
        tool = MCPServerTool(server, "target_tool")

        result = await tool._get_tool("target_tool")

        # Verify get_or_create_session was called
        mock_session_manager.shared.return_value.get_or_create_session.assert_called_once_with(
            server, run_id
        )
        # Verify list_tools was called on the cached session
        mock_session.list_tools.assert_called_once()
        assert result == target_tool

    @pytest.mark.asyncio
    @patch("kiln_ai.tools.mcp_server_tool.MCPSessionManager")
    async def test_get_tool_without_session_context(
        self, mock_session_manager, clear_context
    ):
        """Test that _get_tool falls back to ephemeral session when no session ID."""
        # Mock mcp_client (ephemeral session)
        mock_session = AsyncMock()
        _configure_ephemeral_mcp_client_mock(mock_session_manager, mock_session)

        # Mock tools list
        target_tool = Tool(
            name="target_tool",
            description="Target tool description",
            inputSchema={"type": "object", "properties": {"param": {"type": "string"}}},
        )
        tools_result = ListToolsResult(tools=[target_tool])
        mock_session.list_tools = AsyncMock(return_value=tools_result)

        server = ExternalToolServer(
            name="test_server",
            type=ToolServerType.remote_mcp,
            properties={
                "server_url": "https://example.com",
                "is_archived": False,
            },
        )
        tool = MCPServerTool(server, "target_tool")

        await tool._get_tool("target_tool")

        # Verify get_or_create_session was NOT called
        mock_session_manager.shared.return_value.get_or_create_session.assert_not_called()
        # Verify mcp_client was used (ephemeral session)
        mock_session_manager.shared.return_value.mcp_client.assert_called_once_with(
            server
        )
