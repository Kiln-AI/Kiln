from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Dict

from pydantic import BaseModel, Field
from typing_extensions import NotRequired, TypedDict

from kiln_ai.datamodel.json_schema import validate_schema_dict
from kiln_ai.datamodel.tool_id import KilnBuiltInToolId, ToolId
from kiln_ai.utils.usage import MessageUsage


class ToolFunction(TypedDict):
    """Typed dict for the function definition within a tool call definition."""

    name: str
    description: str
    parameters: Dict[str, Any]
    strict: NotRequired[bool]


class ToolCallDefinition(TypedDict):
    """Typed dict for OpenAI-compatible tool call definitions."""

    type: str  # Must be "function"
    function: ToolFunction


@dataclass
class ToolCallContext:
    """Context passed to tools when they are called, containing information from the calling task."""

    """Used for Kiln Tasks as Tools, to know if the tool call should save the task run it invoked to that task's Dataset."""
    allow_saving: bool = True

    """Used for Kiln Tasks as Tools: the calling run's `AdapterConfig.automatic_prompt_caching`, which the run of the invoked task follows."""
    automatic_prompt_caching: bool = False

    """The code-eval judge score schema (allow_float_scores=False) as a JSON string.

    Set only by the code-eval pump so the llm_judge tool can resolve through the
    generic tool path yet still see the eval's schema at call time. Ignored by every
    other caller and tool."""
    eval_output_schema: str | None = None


class ToolCallError(Exception):
    """An expected tool failure the model can recover from.

    Raise it from ``run()`` with a message written for the model. The adapter
    sends the message to the model, as-is, as an error result for that call,
    and the run continues.

    ``kiln_ai.sandbox.tools_surface.ToolCallError`` is a different class, for
    sandboxed code tools. Only this class gets its message passed through.
    """


class ToolCallResult(BaseModel):
    output: str
    is_error: bool = Field(
        default=False,
        description="Whether the tool call returned an error. When True, output contains the error text for model consumption.",
    )
    error_message: str | None = Field(
        default=None,
        description="Human-readable error message, set when is_error is True.",
    )
    timed_out: bool = Field(
        default=False,
        description="Whether the error was the tool hitting its execution time limit. Carried structurally so callers can classify timeouts without parsing output text.",
    )
    usage: MessageUsage | None = Field(
        default=None,
        description="Token usage and cost of the model calls the tool made while running, such as the sub-task run of a Kiln task tool. When the model of a run calls the tool, the model adapter adds it to the usage of that run. None for tools that call no model or report no usage.",
    )


class KilnToolInterface(ABC):
    """
    Abstract interface defining the core API that all Kiln tools must implement.
    This ensures consistency across all tool implementations.
    """

    @abstractmethod
    async def run(
        self, context: ToolCallContext | None = None, **kwargs
    ) -> ToolCallResult:
        """Execute the tool with the given parameters and calling context if provided.

        Raise ToolCallError with a message written for the model to return that
        message to the model as an error result; the run continues. Errors that
        ``kiln_ai.adapters.retry_classification.is_run_ending_tool_error``
        accepts (such as a provider rate limit or timeout, or an OpenEnv
        error that ends the session) propagate and fail the run, so
        a caller can retry the run or report the real cause. Any other
        exception is logged, and the model gets a generic error for that call.
        """
        pass

    @abstractmethod
    async def toolcall_definition(self) -> ToolCallDefinition:
        """Return the OpenAI-compatible tool definition for this tool."""
        pass

    @abstractmethod
    async def id(self) -> ToolId:
        """Return a unique identifier for this tool."""
        pass

    @abstractmethod
    async def name(self) -> str:
        """Return the tool name (function name) of this tool."""
        pass

    @abstractmethod
    async def description(self) -> str:
        """Return a description of what this tool does."""
        pass


class UnmanagedKilnTool(KilnToolInterface):
    """
    Helper for tools passed via ``AdapterConfig.unmanaged_tools`` (SDK-injected, not from the
    Kiln tool registry). Use a :class:`~kiln_ai.datamodel.tool_id.ToolId` with prefix
    ``kiln_unmanaged::<id>`` (see :func:`~kiln_ai.datamodel.tool_id.build_kiln_unmanaged_tool_id`).
    Subclass and override :meth:`run` for in-adapter execution when ``return_on_tool_call`` is
    False; default :meth:`run` raises (use ``return_on_tool_call`` and resume with tool results
    in ``prior_trace``, or provide a subclass that implements :meth:`run`).
    """

    def __init__(
        self,
        tool_id: ToolId,
        name: str,
        description: str,
        parameters_schema: Dict[str, Any],
    ):
        validate_schema_dict(parameters_schema)
        self._tool_id = tool_id
        self._name = name
        self._description = description
        self._parameters_schema = parameters_schema

    async def id(self) -> ToolId:
        return self._tool_id

    async def name(self) -> str:
        return self._name

    async def description(self) -> str:
        return self._description

    async def toolcall_definition(self) -> ToolCallDefinition:
        return {
            "type": "function",
            "function": {
                "name": await self.name(),
                "description": await self.description(),
                "parameters": self._parameters_schema,
            },
        }

    async def run(
        self, context: ToolCallContext | None = None, **kwargs
    ) -> ToolCallResult:
        raise RuntimeError(
            "This tool is supplied as an unmanaged KilnTool for API tool definitions only; "
            "the Kiln adapter does not execute it when return_on_tool_call is True."
        )


class KilnTool(KilnToolInterface):
    """
    Base helper class that provides common functionality for tool implementations.
    Subclasses only need to implement run() and provide tool configuration.
    """

    def __init__(
        self,
        tool_id: KilnBuiltInToolId,
        name: str,
        description: str,
        parameters_schema: Dict[str, Any],
    ):
        self._id = tool_id
        self._name = name
        self._description = description
        validate_schema_dict(parameters_schema)
        self._parameters_schema = parameters_schema

    async def id(self) -> KilnBuiltInToolId:
        return self._id

    async def name(self) -> str:
        return self._name

    async def description(self) -> str:
        return self._description

    async def toolcall_definition(self) -> ToolCallDefinition:
        """Generate OpenAI-compatible tool definition."""
        return {
            "type": "function",
            "function": {
                "name": await self.name(),
                "description": await self.description(),
                "parameters": self._parameters_schema,
            },
        }

    @abstractmethod
    async def run(
        self, context: ToolCallContext | None = None, **kwargs
    ) -> ToolCallResult:
        """Subclasses must implement the actual tool logic."""
        pass
