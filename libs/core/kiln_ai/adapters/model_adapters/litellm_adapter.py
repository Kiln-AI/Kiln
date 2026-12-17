import asyncio
import copy
import inspect
import json
import logging
import math
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Tuple

import jsonschema
import litellm
from litellm.types.utils import (
    ChatCompletionMessageToolCall,
    ChoiceLogprobs,
    Choices,
    ModelResponse,
)
from litellm.types.utils import Message as LiteLLMMessage
from litellm.types.utils import Usage as LiteLlmUsage
from openai.types.chat.chat_completion_message_tool_call_param import (
    ChatCompletionMessageToolCallParam,
)

import kiln_ai.datamodel as datamodel
from kiln_ai.adapters.chat import ChatCompletionMessageIncludingLiteLLM
from kiln_ai.adapters.chat.chat_formatter import chat_message_to_dict
from kiln_ai.adapters.errors import (
    EMPTY_RESPONSE_ERROR_MESSAGE,
    KilnRunError,
    record_usage_before_cancel,
    take_usage_before_cancel,
)
from kiln_ai.adapters.litellm_utils.litellm_streaming import StreamingCompletion
from kiln_ai.adapters.litellm_utils.tool_calls import (
    MISSING_TOOL_NAME_ERROR,
    function_tool_calls,
    response_function_tool_calls,
)
from kiln_ai.adapters.ml_model_list import (
    KilnModelProvider,
    ModelProviderName,
    StructuredOutputMode,
)
from kiln_ai.adapters.model_adapters.adapter_stream import (
    AdapterStream,
    raise_for_empty_model_response,
)
from kiln_ai.adapters.model_adapters.base_adapter import (
    AdapterConfig,
    BaseAdapter,
    MessageUsage,
    RunOutput,
    Usage,
)
from kiln_ai.adapters.model_adapters.litellm_config import LiteLlmConfig
from kiln_ai.adapters.ollama_tools import ensure_ollama_tags_fresh
from kiln_ai.adapters.retry_classification import is_run_ending_tool_error
from kiln_ai.datamodel.datamodel_enums import InputType
from kiln_ai.datamodel.json_schema import (
    close_object_schemas,
    strip_numeric_bounds,
    validate_tool_parameters_schema,
)
from kiln_ai.datamodel.run_config import (
    KilnAgentRunConfigProperties,
    as_kiln_agent_run_config,
)
from kiln_ai.tools.base_tool import (
    KilnToolInterface,
    ToolCallContext,
    ToolCallDefinition,
    ToolCallError,
)
from kiln_ai.tools.kiln_task_tool import KilnTaskToolResult
from kiln_ai.utils.exhaustive_error import raise_exhaustive_enum_error
from kiln_ai.utils.litellm import get_litellm_provider_info
from kiln_ai.utils.open_ai_types import (
    PROVIDER_REASONING_FIELDS,
    ChatCompletionAssistantMessageParamWrapper,
    ChatCompletionMessageParam,
    ChatCompletionToolMessageParamWrapper,
    ProviderReasoning,
    sanitize_messages_for_provider,
)

MAX_CALLS_PER_TURN = 10
MAX_TOOL_CALLS_PER_TURN = 100
# OpenRouter model id suffixes that pick the provider by price or throughput
OPENROUTER_ROUTING_SUFFIXES = (":floor", ":nitro")

# Cerebras validates assistant messages strictly and rejects the reasoning fields
# LiteLLM attaches to responses from reasoning models, so prior assistant turns are
# sent back without them.
CEREBRAS_UNSUPPORTED_ASSISTANT_FIELDS = frozenset(
    {"reasoning_content", "provider_specific_fields"}
)


def strip_assistant_fields_for_cerebras(messages: Iterable[Any]) -> list[Any]:
    """Return a copy of ``messages`` with ``CEREBRAS_UNSUPPORTED_ASSISTANT_FIELDS``
    removed from assistant entries. LiteLLM ``Message`` objects are converted to
    dicts the same way LiteLLM does before the request is sent."""
    stripped: list[Any] = []
    for message in messages:
        if isinstance(message, LiteLLMMessage):
            message = message.model_dump(exclude_none=True)
        if isinstance(message, dict) and message.get("role") == "assistant":
            message = {
                k: v
                for k, v in message.items()
                if k not in CEREBRAS_UNSUPPORTED_ASSISTANT_FIELDS
            }
        stripped.append(message)
    return stripped


def _copy_dict_items(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return copy.deepcopy([item for item in value if isinstance(item, dict)])


def restore_provider_reasoning(
    messages: Iterable[Any], litellm_model_id: str
) -> list[Any]:
    """Return a copy of ``messages`` where each saved assistant message whose
    ``provider_reasoning`` came from ``litellm_model_id`` carries that reasoning in
    the keys LiteLLM reads when building the provider request. Reasoning from another
    model is left out, since only the issuing provider accepts its signatures.
    LiteLLM ``Message`` objects pass through unchanged."""
    restored: list[Any] = []
    for message in messages:
        reasoning = (
            message.get("provider_reasoning") if isinstance(message, dict) else None
        )
        if reasoning and reasoning.get("model_id") == litellm_model_id:
            message = {
                **message,
                **{
                    key: reasoning[key]
                    for key in PROVIDER_REASONING_FIELDS
                    if reasoning.get(key)
                },
            }
        restored.append(message)
    return restored


logger = logging.getLogger(__name__)

_MODEL_ERROR_DETAIL_MAX_CHARS = 500


def _tool_error_message(
    tool_call_id: str, text: str
) -> ChatCompletionToolMessageParamWrapper:
    return ChatCompletionToolMessageParamWrapper(
        role="tool",
        tool_call_id=tool_call_id,
        content=text,
        is_error=True,
        error_message=text,
    )


def _truncate_for_model(text: str) -> str:
    if len(text) <= _MODEL_ERROR_DETAIL_MAX_CHARS:
        return text
    return text[:_MODEL_ERROR_DETAIL_MAX_CHARS] + "..."


async def _tool_arguments_schema_error(
    tool: KilnToolInterface, tool_name: str, arguments: Any
) -> str | None:
    """Why ``arguments`` fail the tool's parameters schema, or None if they pass.

    Raises RuntimeError naming the tool when its own schema can't be loaded or
    isn't a valid parameters schema; that is a tool bug the model can't fix.
    """
    try:
        definition = await tool.toolcall_definition()
        schema = definition["function"]["parameters"]
        validate_tool_parameters_schema(schema)
        jsonschema.Draft202012Validator(schema).validate(arguments)
    except jsonschema.ValidationError as e:
        if e.json_path == "$":
            return _truncate_for_model(e.message)
        return f"{_truncate_for_model(e.message)} (at {e.json_path})"
    except Exception as e:
        raise RuntimeError(
            f"Couldn't validate arguments for tool '{tool_name}' against its parameters schema: {e}"
        ) from e
    return None


def _non_strict_unless_set(definition: ToolCallDefinition) -> ToolCallDefinition:
    # OpenAI's Responses API (OpenAI models on OpenRouter, Responses-only models on
    # OpenAI) treats a function tool as strict unless told otherwise, and strict mode
    # makes every optional argument required, so the model invents values for them.
    function = copy.copy(definition["function"])
    function.setdefault("strict", False)
    tool = copy.copy(definition)
    tool["function"] = function
    return tool


def _tool_arguments_bind_error(
    tool: KilnToolInterface, arguments: dict[str, Any]
) -> str | None:
    """Why the tool's ``run`` can't take ``arguments`` (extra keys, or a key
    named "context"), or None if it can. The schema check allows these, since
    schemas don't forbid additional properties by default.

    "context" is rejected for every tool, because the adapter always passes
    the call context to ``run`` under that name."""
    if "context" in arguments:
        return "'context' is a reserved argument name"
    try:
        inspect.signature(tool.run).bind(None, **arguments)
    except TypeError as e:
        return _truncate_for_model(str(e))
    return None


def replace_unparseable_tool_arguments(messages: Iterable[Any]) -> list[Any]:
    """Return a copy of ``messages`` where assistant tool calls whose arguments
    aren't a JSON object have ``"{}"`` instead.

    The model is told about a call it made with unparseable arguments, and the
    trace keeps them, but some providers (e.g. Anthropic, Gemini) need every
    tool call in the history to be a JSON object and fail the next request
    otherwise. LiteLLM ``Message`` objects are only converted to dicts when one
    of their calls is replaced."""
    replaced: list[Any] = []
    for message in messages:
        if isinstance(message, LiteLLMMessage):
            dumped = message.model_dump(exclude_none=True)
            fixed = _with_object_tool_arguments(dumped)
            replaced.append(message if fixed is dumped else fixed)
        elif isinstance(message, dict):
            replaced.append(_with_object_tool_arguments(message))
        else:
            replaced.append(message)
    return replaced


def _with_object_tool_arguments(message: dict[str, Any]) -> dict[str, Any]:
    tool_calls = message.get("tool_calls")
    if message.get("role") != "assistant" or not tool_calls:
        return message
    if all(_is_json_object(_call_arguments(call)) for call in tool_calls):
        return message
    fixed_calls = []
    for call in tool_calls:
        if isinstance(call, dict) and not _is_json_object(_call_arguments(call)):
            call = {**call, "function": {**call.get("function", {}), "arguments": "{}"}}
        fixed_calls.append(call)
    return {**message, "tool_calls": fixed_calls}


def _call_arguments(call: Any) -> Any:
    if not isinstance(call, dict):
        return "{}"
    function = call.get("function")
    if not isinstance(function, dict):
        return "{}"
    return function.get("arguments")


def _is_json_object(arguments: Any) -> bool:
    if not isinstance(arguments, str):
        return False
    try:
        return isinstance(json.loads(arguments), dict)
    except json.JSONDecodeError:
        return False


def _validate_unmanaged_tools(tools: list[KilnToolInterface]) -> None:
    for i, tool in enumerate(tools):
        if not isinstance(tool, KilnToolInterface):
            raise TypeError(
                f"unmanaged_tools[{i}] must be a KilnToolInterface instance, got {type(tool).__name__}"
            )


@dataclass
class _RunRecords:
    """Per-call latency and usage of one run, keyed by index in its messages.

    Filled in place, so what was spent survives an exception or a cancellation.
    """

    latency: dict[int, int] = field(default_factory=dict)
    usage: dict[int, MessageUsage] = field(default_factory=dict)
    # Index of the first message this run added: earlier ones are seeded.
    first_new_message: int = 0

    def spent(
        self, messages: list[ChatCompletionMessageIncludingLiteLLM]
    ) -> MessageUsage:
        """This run's model calls plus the usage its tool calls reported."""
        total = MessageUsage()
        for call_usage in self.usage.values():
            total += call_usage
        new_messages = messages[self.first_new_message :]
        return total + MessageUsage.from_trace(
            [m for m in new_messages if isinstance(m, dict) and m.get("role") == "tool"]
        )


@dataclass
class ModelTurnResult:
    assistant_message: str
    all_messages: list[ChatCompletionMessageIncludingLiteLLM]
    model_response: ModelResponse | None
    model_choice: Choices | None
    usage: Usage
    interrupted_by_tool_calls: list[ChatCompletionMessageToolCall] | None = None
    message_latency: dict[int, int] | None = None
    message_usage: dict[int, MessageUsage] | None = None


class LiteLlmAdapter(BaseAdapter):
    def __init__(
        self,
        config: LiteLlmConfig,
        kiln_task: datamodel.Task,
        base_adapter_config: AdapterConfig | None = None,
    ):
        if not isinstance(config.run_config_properties, KilnAgentRunConfigProperties):
            raise ValueError("LiteLlmAdapter requires KilnAgentRunConfigProperties")
        self.config = config
        self._additional_body_options = config.additional_body_options
        self._api_base = config.base_url
        self._headers = config.default_headers
        self._litellm_model_id: str | None = None
        self._cached_available_tools: list[KilnToolInterface] | None = None

        super().__init__(
            task=kiln_task,
            run_config=config.run_config_properties,
            config=base_adapter_config,
        )

        unmanaged_tools = self.base_adapter_config.unmanaged_tools
        if unmanaged_tools:
            _validate_unmanaged_tools(unmanaged_tools)

    async def _run_model_turn(
        self,
        provider: KilnModelProvider,
        messages: list[ChatCompletionMessageIncludingLiteLLM],
        top_logprobs: int | None,
        skip_response_format: bool,
        message_latency: dict[int, int] | None = None,
        message_usage: dict[int, MessageUsage] | None = None,
    ) -> ModelTurnResult:
        """
        Call the model for a single top level turn: from user message to agent message.

        It may make handle iterations of tool calls between the user/agent message if needed.

        `messages` is the caller-owned list and is mutated in place (append/extend
        only — never rebound) so the partial trace survives any exception
        escaping this method. `message_latency` and `message_usage`, when
        given, are filled in place for the same reason.
        """

        usage = Usage()
        tool_calls_count = 0
        # Per-LLM-call latency / usage, keyed by index in the messages list.
        # Kept separate because we don't own the LiteLLM message objects.
        if message_latency is None:
            message_latency = {}
        if message_usage is None:
            message_usage = {}

        while tool_calls_count < MAX_TOOL_CALLS_PER_TURN:
            completion_kwargs = await self.build_completion_kwargs(
                provider,
                # Pass a copy, as acompletion mutates objects and breaks types.
                copy.deepcopy(messages),
                top_logprobs,
                skip_response_format,
            )

            # Make the completion call (timed)
            start = time.monotonic()
            model_response, response_choice = await self.acompletion_checking_response(
                **completion_kwargs
            )
            call_latency_ms = int((time.monotonic() - start) * 1000)

            # count the usage
            call_usage = self.usage_from_response(model_response)
            usage += call_usage
            usage.total_llm_latency_ms = (
                usage.total_llm_latency_ms or 0
            ) + call_latency_ms
            # Keyed by the index the reply takes once appended. Recorded before
            # the reply is checked: a refused or empty reply was still paid for.
            message_latency[len(messages)] = call_latency_ms
            message_usage[len(messages)] = call_usage

            # Extract content and tool calls
            if not hasattr(response_choice, "message"):
                raise ValueError("Response choice has no message")
            content = response_choice.message.content
            tool_calls = response_function_tool_calls(
                response_choice.message.tool_calls
            )
            if not content and not tool_calls:
                raise_for_empty_model_response(response_choice)

            # Add message to messages, so it can be used in the next turn
            messages.append(response_choice.message)

            # Process tool calls if any
            if tool_calls and len(tool_calls) > 0:
                # check if we should return control to caller
                if self.base_adapter_config.return_on_tool_call:
                    # filter out task_response tool (task_response tools are internal)
                    standard_tool_calls = [
                        tc for tc in tool_calls if tc.function.name != "task_response"
                    ]
                    has_task_response = any(
                        tc.function.name == "task_response" for tc in tool_calls
                    )
                    if standard_tool_calls and not has_task_response:
                        return ModelTurnResult(
                            # we don't have any content, we are waiting for toolcall output to come back from client
                            assistant_message="",
                            all_messages=messages,
                            model_response=model_response,
                            model_choice=response_choice,
                            usage=usage,
                            interrupted_by_tool_calls=standard_tool_calls,
                            message_latency=message_latency,
                            message_usage=message_usage,
                        )

                # otherwise: process tool calls internally until final output
                (
                    assistant_message_from_toolcall,
                    tool_call_messages,
                ) = await self.process_tool_calls(tool_calls)

                messages.extend(tool_call_messages)
                # A tool that called models (a sub-agent) reports that spend on
                # its tool message; it is part of what this run cost.
                usage += MessageUsage.from_trace(tool_call_messages)

                # If task_response tool was called, we're done
                if assistant_message_from_toolcall is not None:
                    return ModelTurnResult(
                        assistant_message=assistant_message_from_toolcall,
                        all_messages=messages,
                        model_response=model_response,
                        model_choice=response_choice,
                        usage=usage,
                        message_latency=message_latency,
                        message_usage=message_usage,
                    )

                # If there were tool calls, increment counter and continue
                if tool_call_messages:
                    tool_calls_count += 1
                    continue

            # If no tool calls, return the content as final output
            if content:
                return ModelTurnResult(
                    assistant_message=content,
                    all_messages=messages,
                    model_response=model_response,
                    model_choice=response_choice,
                    usage=usage,
                    message_latency=message_latency,
                    message_usage=message_usage,
                )

            # If we get here with no content and no tool calls, break
            raise RuntimeError(
                "Model returned neither content nor tool calls. It must return at least one of these."
            )

        raise RuntimeError(
            f"Too many tool calls ({tool_calls_count}). Stopping iteration to avoid using too many tokens."
        )

    async def _run(
        self,
        input: InputType,
        trace_ref: list[ChatCompletionMessageParam],
        prior_trace: list[ChatCompletionMessageParam] | None = None,
    ) -> tuple[RunOutput, Usage | None]:
        records = _RunRecords()
        # `trace_ref` holds LiteLLM `Message` objects until it is converted.
        messages: list[ChatCompletionMessageIncludingLiteLLM] = trace_ref  # type: ignore[assignment]
        try:
            return await self._run_turns(input, trace_ref, prior_trace, records)
        except KilnRunError as e:
            # A sub-agent's run-ending error passes through this run unchanged,
            # so a caller that recovers from it (a code tool) counts this run too.
            e.add_usage_before_failure(records.spent(messages))
            raise
        except asyncio.CancelledError as e:
            # A caller that stopped this run (a code tool's timeout) can still
            # count what it spent.
            record_usage_before_cancel(e, records.spent(messages))
            raise
        except Exception as e:
            # A caller (a parent run calling this one as a tool) counts what it
            # spent; the partial trace keeps the usage of each model call.
            raise self._run_error(
                e,
                lambda: (
                    self.all_messages_to_trace(messages, records.latency, records.usage)
                    if messages
                    else None
                ),
                records.spent(messages),
            ) from e

    async def _run_turns(
        self,
        input: InputType,
        trace_ref: list[ChatCompletionMessageParam],
        prior_trace: list[ChatCompletionMessageParam] | None,
        records: _RunRecords,
    ) -> tuple[RunOutput, Usage | None]:
        usage = Usage()
        message_latency = records.latency
        message_usage = records.usage

        provider = self.model_provider()
        if not provider.model_id:
            raise ValueError("Model ID is required for OpenAI compatible models")

        # build_chat_formatter returns MultiturnFormatter when prior_trace is set, else prompt-based formatter
        chat_formatter = self.build_chat_formatter(input, prior_trace)
        # `trace_ref` is typed as `ChatCompletionMessageParam` for the
        # caller's API surface, but internally we store LiteLLM `Message`
        # objects transiently (converted by `all_messages_to_trace` before
        # export). We widen the type alias once here so the internal
        # mutations don't each need their own suppression.
        messages_internal: list[ChatCompletionMessageIncludingLiteLLM] = trace_ref  # type: ignore[assignment]
        messages_internal.extend(copy.deepcopy(chat_formatter.initial_messages()))
        records.first_new_message = len(messages_internal)

        prior_output: str | None = None
        final_choice: Choices | None = None
        turns = 0

        # Same loop for both fresh runs and prior_trace continuation.
        # _run_model_turn has its own internal loop for tool calls (model calls tool -> we run it -> model continues).
        while True:
            turns += 1
            if turns > MAX_CALLS_PER_TURN:
                raise RuntimeError(
                    f"Too many turns ({turns}). Stopping iteration to avoid using too many tokens."
                )

            turn = chat_formatter.next_turn(prior_output)
            if turn is None:
                # No next turn, we're done
                break

            # Add messages from the turn to chat history
            for message in turn.messages:
                if message.content is None:
                    raise ValueError("Empty message content isn't allowed")
                messages_internal.append(chat_message_to_dict(message))  # type: ignore

            skip_response_format = not turn.final_call
            turn_result = await self._run_model_turn(
                provider,
                messages_internal,
                self.base_adapter_config.top_logprobs if turn.final_call else None,
                skip_response_format,
                message_latency,
                message_usage,
            )

            usage += turn_result.usage
            if turn_result.message_latency:
                message_latency.update(turn_result.message_latency)
            if turn_result.message_usage:
                message_usage.update(turn_result.message_usage)

            prior_output = turn_result.assistant_message
            # Update messages_internal in place from turn_result so trace_ref
            # stays in sync (required by the base adapter error-wrapping contract).
            messages_internal[:] = turn_result.all_messages
            final_choice = turn_result.model_choice

            # Check if we were interrupted by tool calls
            if turn_result.interrupted_by_tool_calls:
                trace = self.all_messages_to_trace(
                    messages_internal, message_latency, message_usage
                )
                intermediate_outputs = chat_formatter.intermediate_outputs()
                output = RunOutput(
                    output=prior_output or "",
                    intermediate_outputs=intermediate_outputs,
                    output_logprobs=None,
                    trace=trace,
                )
                return output, usage

            if not prior_output:
                raise RuntimeError("No assistant message/output returned from model")

        logprobs = self._extract_and_validate_logprobs(final_choice)

        # Save COT/reasoning if it exists. May be a message, or may be parsed by LiteLLM (or openrouter, or anyone upstream)
        intermediate_outputs = chat_formatter.intermediate_outputs()
        self._extract_reasoning_to_intermediate_outputs(
            final_choice, intermediate_outputs
        )

        if not isinstance(prior_output, str):
            raise RuntimeError(f"assistant message is not a string: {prior_output}")

        trace = self.all_messages_to_trace(
            messages_internal, message_latency, message_usage
        )
        output = RunOutput(
            output=prior_output,
            intermediate_outputs=intermediate_outputs,
            output_logprobs=logprobs,
            trace=trace,
        )

        return output, usage

    def _create_run_stream(
        self,
        input: InputType,
        prior_trace: list[ChatCompletionMessageParam] | None = None,
    ) -> AdapterStream:
        provider = self.model_provider()
        if not provider.model_id:
            raise ValueError("Model ID is required for OpenAI compatible models")

        chat_formatter = self.build_chat_formatter(input, prior_trace)
        initial_messages: list[ChatCompletionMessageIncludingLiteLLM] = copy.deepcopy(
            chat_formatter.initial_messages()
        )

        return AdapterStream(
            adapter=self,
            provider=provider,
            chat_formatter=chat_formatter,
            initial_messages=initial_messages,
            top_logprobs=self.base_adapter_config.top_logprobs,
        )

    def _extract_and_validate_logprobs(
        self, final_choice: Choices | None
    ) -> ChoiceLogprobs | None:
        """
        Extract logprobs from the final choice and validate they exist if required.
        """
        logprobs = None
        if (
            final_choice is not None
            and hasattr(final_choice, "logprobs")
            and isinstance(final_choice.logprobs, ChoiceLogprobs)
        ):
            logprobs = final_choice.logprobs

        # Check logprobs worked, if required
        if self.base_adapter_config.top_logprobs is not None and logprobs is None:
            raise RuntimeError("Logprobs were required, but no logprobs were returned.")

        return logprobs

    def _extract_reasoning_to_intermediate_outputs(
        self, final_choice: Choices | None, intermediate_outputs: Dict[str, Any]
    ) -> None:
        """Extract reasoning content from model choice and add to intermediate outputs if present."""
        if (
            final_choice is not None
            and hasattr(final_choice, "message")
            and hasattr(final_choice.message, "reasoning_content")
        ):
            reasoning_content = final_choice.message.reasoning_content
            if reasoning_content is not None:
                stripped_reasoning_content = reasoning_content.strip()
                if len(stripped_reasoning_content) > 0:
                    intermediate_outputs["reasoning"] = stripped_reasoning_content

    async def acompletion_checking_response(
        self, **kwargs: Any
    ) -> Tuple[ModelResponse, Choices]:
        if "reasoning_summary" in kwargs:
            # LiteLLM keeps only the last reasoning item of a non-streamed Responses
            # reply; the streamed reply carries all of them.
            stream = StreamingCompletion(**kwargs)
            async for _ in stream:
                pass
            response = stream.response
        else:
            response = await litellm.acompletion(**kwargs)

        if (
            not isinstance(response, ModelResponse)
            or not response.choices
            or len(response.choices) == 0
            or not isinstance(response.choices[0], Choices)
        ):
            raise RuntimeError(
                f"Expected ModelResponse with Choices, got {type(response)}."
            )
        return response, response.choices[0]

    def adapter_name(self) -> str:
        return "kiln_openai_compatible_adapter"

    async def response_format_options(self) -> dict[str, Any]:
        # Unstructured if task isn't structured
        if not self.has_structured_output():
            return {}

        run_config = as_kiln_agent_run_config(self.run_config)
        structured_output_mode: StructuredOutputMode = run_config.structured_output_mode

        match structured_output_mode:
            case StructuredOutputMode.json_mode:
                return {"response_format": {"type": "json_object"}}
            case StructuredOutputMode.json_schema:
                return self.json_schema_response_format()
            case StructuredOutputMode.function_calling_weak:
                return self.tool_call_params(strict=False)
            case StructuredOutputMode.function_calling:
                return self.tool_call_params(strict=True)
            case StructuredOutputMode.json_instructions:
                # JSON instructions dynamically injected in prompt, not the API response format. Do not ask for json_object (see option below).
                return {}
            case StructuredOutputMode.json_custom_instructions:
                # JSON instructions statically injected in system prompt, not the API response format. Do not ask for json_object (see option above).
                return {}
            case StructuredOutputMode.json_instruction_and_object:
                # We set response_format to json_object and also set json instructions in the prompt
                return {"response_format": {"type": "json_object"}}
            case StructuredOutputMode.default:
                provider_name = run_config.model_provider_name
                if provider_name == ModelProviderName.ollama:
                    # Ollama added json_schema to all models: https://ollama.com/blog/structured-outputs
                    return self.json_schema_response_format()
                elif provider_name == ModelProviderName.docker_model_runner:
                    # Docker Model Runner uses OpenAI-compatible API with JSON schema support
                    return self.json_schema_response_format()
                else:
                    # Default to function calling -- it's older than the other modes. Higher compatibility.
                    # Strict isn't widely supported yet, so we don't use it by default unless it's OpenAI.
                    strict = provider_name == ModelProviderName.openai
                    return self.tool_call_params(strict=strict)
            case StructuredOutputMode.unknown:
                # See above, but this case should never happen.
                raise ValueError("Structured output mode is unknown.")
            case _:
                raise_exhaustive_enum_error(structured_output_mode)  # type: ignore[arg-type]

    def json_schema_response_format(self) -> dict[str, Any]:
        output_schema = self.task.output_schema()
        if output_schema is None:
            raise ValueError(
                "Invalid output schema for this task. Cannot use JSON schema response format."
            )
        output_schema = close_object_schemas(output_schema, strict=True)
        # Strip numeric bounds (min/max/etc.) from integer/number nodes for the
        # json_schema wire format. Some providers (e.g. Claude via OpenRouter,
        # which maps onto Anthropic's newer output_config.format.schema API)
        # reject numeric bounds on integer/number types and return HTTP 400.
        # The valid ranges are still enforced by the prompt + post-hoc
        # validation, so this only affects the schema sent over the wire.
        output_schema = strip_numeric_bounds(output_schema)
        return {
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "task_response",
                    "schema": output_schema,
                },
            }
        }

    def tool_call_params(self, strict: bool) -> dict[str, Any]:
        # Add additional_properties: false to the schema (OpenAI requires this for some models)
        output_schema = self.task.output_schema()
        if not isinstance(output_schema, dict):
            raise ValueError(
                "Invalid output schema for this task. Can not use tool calls."
            )
        output_schema = close_object_schemas(output_schema, strict=strict)

        function_params = {
            "name": "task_response",
            "parameters": output_schema,
        }
        # This should be on, but we allow setting function_calling_weak for APIs that don't support it.
        if strict:
            function_params["strict"] = True

        return {
            "tools": [
                {
                    "type": "function",
                    "function": function_params,
                }
            ],
            "tool_choice": {
                "type": "function",
                "function": {"name": "task_response"},
            },
        }

    def build_extra_body(self, provider: KilnModelProvider) -> dict[str, Any]:
        # Don't love having this logic here. But it's worth the usability improvement
        # so better to keep it than exclude it. Should figure out how I want to isolate
        # this sort of logic so it's config driven and can be overridden
        extra_body: dict[str, Any] = {}
        provider_options = {}

        run_config = as_kiln_agent_run_config(self.run_config)
        # For legacy config 'thinking_level' is not set, default to provider's default
        if "thinking_level" in run_config.model_fields_set:
            thinking_level = run_config.thinking_level
        else:
            thinking_level = provider.default_thinking_level

        # Skip if provider doesn't support thinking levels (stale configs may still have one set)
        if (
            thinking_level is not None
            and provider.available_thinking_levels is not None
        ):
            # Anthropic models in OpenRouter uses reasoning object. See https://openrouter.ai/docs/use-cases/reasoning-tokens
            if (
                provider.name == ModelProviderName.openrouter
                and provider.openrouter_reasoning_object
            ):
                extra_body["reasoning"] = {"effort": thinking_level}
            elif (
                provider.name == ModelProviderName.anthropic
                and thinking_level == "none"
            ):
                # Anthropic's native API has no reasoning_effort="none"; passing it makes
                # litellm map thinking to None and then crash. Omitting reasoning_effort
                # disables extended thinking, which also frees temperature from the
                # temperature=1 requirement that applies whenever thinking is enabled.
                pass
            else:
                extra_body["reasoning_effort"] = thinking_level
                # Opus 4.7/4.8 default thinking display to "omitted", returning empty
                # thinking text. Request the summary so reasoning is surfaced. litellm
                # still maps reasoning_effort to output_config.effort; this only adds the
                # display to the adaptive thinking object.
                if (
                    provider.name == ModelProviderName.anthropic
                    and provider.anthropic_summarized_thinking
                ):
                    extra_body["thinking"] = {
                        "type": "adaptive",
                        "display": "summarized",
                    }

        if provider.require_openrouter_reasoning:
            # https://openrouter.ai/docs/use-cases/reasoning-tokens
            extra_body["reasoning"] = {
                "exclude": False,
            }

        if provider.gemini_reasoning_enabled:
            extra_body["reasoning"] = {
                "enabled": True,
            }

        if provider.name == ModelProviderName.openrouter:
            # Ask OpenRouter to include usage in the response (cost)
            extra_body["usage"] = {"include": True}

            # Set a default provider order for more deterministic routing.
            # OpenRouter will ignore providers that don't support the model.
            # Special cases below (like R1) can override this order.
            # allow_fallbacks is true by default, but we can override it here.
            # Skipped for ids with an OpenRouter routing suffix (:floor, :nitro): an
            # explicit order would override the price/throughput sorting they ask for.
            model_id = provider.model_id
            has_routing_suffix = isinstance(model_id, str) and model_id.endswith(
                OPENROUTER_ROUTING_SUFFIXES
            )
            if not has_routing_suffix:
                provider_options["order"] = [
                    "fireworks",
                    "parasail",
                    "together",
                    "deepinfra",
                    "novita",
                    "groq",
                    "amazon-bedrock",
                    "azure",
                    "nebius",
                ]

        if provider.anthropic_extended_thinking and "thinking" not in extra_body:
            extra_body["thinking"] = {"type": "enabled", "budget_tokens": 4000}

        if provider.r1_openrouter_options:
            # Require providers that support the reasoning parameter
            provider_options["require_parameters"] = True
            # Prefer R1 providers with reasonable perf/quants
            provider_options["order"] = ["fireworks", "together"]
            # R1 providers with unreasonable quants
            provider_options["ignore"] = ["deepinfra"]

        # Only set of this request is to get logprobs.
        if (
            provider.logprobs_openrouter_options
            and self.base_adapter_config.top_logprobs is not None
        ):
            # Don't let OpenRouter choose a provider that doesn't support logprobs.
            provider_options["require_parameters"] = True
            # DeepInfra silently fails to return logprobs consistently.
            provider_options["ignore"] = ["deepinfra"]

        if provider.openrouter_skip_required_parameters:
            # Oddball case, R1 14/8/1.5B fail with this param, even though they support thinking params.
            provider_options["require_parameters"] = False

        # Siliconflow uses a bool flag for thinking, for some models
        if provider.siliconflow_enable_thinking is not None:
            extra_body["enable_thinking"] = provider.siliconflow_enable_thinking

        if provider.name == ModelProviderName.openai:
            # Responses stores requests for 30 days by default; Kiln opts out on both endpoints.
            extra_body["store"] = False

        if (
            provider.openai_reasoning_summary is not None
            and self.config.openai_reasoning_summaries
        ):
            # LiteLLM sends calls carrying reasoning_summary to /v1/responses as reasoning.summary.
            extra_body["reasoning_summary"] = provider.openai_reasoning_summary

        if len(provider_options) > 0:
            extra_body["provider"] = provider_options

        return extra_body

    def litellm_model_id(self) -> str:
        # The model ID is an interesting combination of format and url endpoint.
        # It specifics the provider URL/host, but this is overridden if you manually set an api url
        if self._litellm_model_id:
            return self._litellm_model_id

        litellm_provider_info = get_litellm_provider_info(self.model_provider())
        if litellm_provider_info.is_custom and self._api_base is None:
            raise ValueError(
                "Explicit Base URL is required for OpenAI compatible APIs (custom models, ollama, fine tunes, and custom registry models)"
            )

        self._litellm_model_id = litellm_provider_info.litellm_model_id
        return self._litellm_model_id

    def _allowed_openai_params_for_completion_kwargs(
        self, completion_kwargs: dict[str, Any]
    ) -> list[str]:
        """
        LiteLLM drops params it thinks are not supported by the model when drop_params is True. Sometimes it is wrong
        and we know it is supported, so we whitelist them here and pass that as an allowed_openai_params parameter.
        """
        # callers could have set allowed_openai_params in the additional_body_options, so we need to check for that
        explicit_allowed_params: Any | list = completion_kwargs.get(
            "allowed_openai_params", []
        )
        if not isinstance(explicit_allowed_params, list):
            raise ValueError(
                f"Unexpected allowed_openai_params format: {explicit_allowed_params} - expected list, got {type(explicit_allowed_params)}"
            )
        explicit_allowed_params_validated = [
            param for param in explicit_allowed_params if isinstance(param, str)
        ]
        invalid_count = len(explicit_allowed_params) - len(
            explicit_allowed_params_validated
        )
        if invalid_count > 0:
            raise ValueError(
                f"Unexpected allowed_openai_params format: {explicit_allowed_params} - {invalid_count} items are not strings"
            )

        # these are our own logic
        automatic_allowed_params: list[str] = []
        if "tools" in completion_kwargs:
            automatic_allowed_params.append("tools")
        if "tool_choice" in completion_kwargs:
            automatic_allowed_params.append("tool_choice")

        return list(set(explicit_allowed_params_validated + automatic_allowed_params))

    async def build_completion_kwargs(
        self,
        provider: KilnModelProvider,
        messages: list[ChatCompletionMessageIncludingLiteLLM],
        top_logprobs: int | None,
        skip_response_format: bool = False,
    ) -> dict[str, Any]:
        run_config = as_kiln_agent_run_config(self.run_config)
        extra_body = self.build_extra_body(provider)
        await ensure_ollama_tags_fresh(provider.name)

        # Merge all parameters into a single kwargs dict for litellm
        completion_kwargs = {
            "model": self.litellm_model_id(),
            "messages": messages,
            "api_base": self._api_base,
            "headers": self._headers,
            "temperature": run_config.temperature,
            "top_p": run_config.top_p,
            # This drops params that are not supported by the model. Only openai params like top_p, temperature -- not litellm params like model, etc.
            # Not all models and providers support all openai params (for example, o3 doesn't support top_p)
            # Better to ignore them than to fail the model call.
            # https://docs.litellm.ai/docs/completion/input
            "drop_params": True,
            **extra_body,
            **self._additional_body_options,
        }

        if (
            self.base_adapter_config.automatic_prompt_caching
            and provider.name != ModelProviderName.openai
        ):
            # Mark the last message for cache control. Litellm's AnthropicCacheControlHook
            # handles provider-specific injection. Providers auto-cache matching prefixes,
            # so marking the last message is sufficient for multi-turn conversations.
            #
            # OpenAI caches a shared prefix on its own, so it gets no marker. For GPT-5.6+
            # LiteLLM turns the marker into OpenAI's explicit cache mode plus a breakpoint,
            # and a call it bridges to /v1/responses (tools with reasoning on) keeps the
            # mode but loses the breakpoint. Explicit mode with no breakpoint neither reads
            # nor writes the cache, so every call pays full input price. LiteLLM 1.106.0
            # keeps the breakpoint on the bridge (specs/research/openai-responses-api/
            # litellm-responses-support/request-mapping.md); check again after that upgrade.
            completion_kwargs["cache_control_injection_points"] = [
                {"location": "message", "index": -1}
            ]

        tool_calls = await self.litellm_tools()
        has_tools = len(tool_calls) > 0
        if has_tools:
            completion_kwargs["tools"] = tool_calls
            completion_kwargs["tool_choice"] = "auto"

        # Special condition for Claude Opus 4.1 and Sonnet 4.5, where we can only specify top_p or temp, not both.
        # Remove default values (1.0) prioritizing anything the user customized, then error with helpful message if they are both custom.
        if provider.temp_top_p_exclusive:
            if "top_p" in completion_kwargs and completion_kwargs["top_p"] == 1.0:
                del completion_kwargs["top_p"]
            if (
                "temperature" in completion_kwargs
                and completion_kwargs["temperature"] == 1.0
            ):
                del completion_kwargs["temperature"]
            if "top_p" in completion_kwargs and "temperature" in completion_kwargs:
                raise ValueError(
                    "top_p and temperature can not both have custom values for this model. This is a restriction from the model provider. Please set only one of them to a custom value (not 1.0)."
                )

        if not skip_response_format:
            # Response format: json_schema, json_instructions, json_mode, function_calling, etc
            response_format_options = await self.response_format_options()

            # Check for a conflict between tools and response format using tools
            # We could reconsider this. Model could be able to choose between a final answer or a tool call on any turn. However, good models for tools tend to also support json_schea, so do we need to support both? If we do, merge them, and consider auto vs forced when merging (only forced for final, auto for merged).
            if has_tools and "tools" in response_format_options:
                raise ValueError(
                    "Function calling/tools can't be used as the JSON response format if you're also using tools. Please select a different structured output mode."
                )

            completion_kwargs.update(response_format_options)

        if top_logprobs is not None:
            completion_kwargs["logprobs"] = True
            completion_kwargs["top_logprobs"] = top_logprobs

        # any params listed in this list will be passed to the model regardless of LiteLLM's own validation
        allowed_openai_params = self._allowed_openai_params_for_completion_kwargs(
            completion_kwargs
        )
        if provider.litellm_allowed_openai_params:
            allowed_openai_params = list(
                set(allowed_openai_params + provider.litellm_allowed_openai_params)
            )
        if len(allowed_openai_params) > 0:
            completion_kwargs["allowed_openai_params"] = allowed_openai_params

        provider_messages = replace_unparseable_tool_arguments(
            sanitize_messages_for_provider(
                restore_provider_reasoning(messages, self.litellm_model_id())
            )
        )
        if provider.name == ModelProviderName.cerebras:
            provider_messages = strip_assistant_fields_for_cerebras(provider_messages)
        completion_kwargs["messages"] = provider_messages

        return completion_kwargs

    def usage_from_response(self, response: ModelResponse) -> MessageUsage:
        litellm_usage = response.get("usage", None)

        # LiteLLM isn't consistent in how it returns the cost.
        cost = response._hidden_params.get("response_cost", None)
        if cost is None and litellm_usage:
            cost = litellm_usage.get("cost", None)

        usage = MessageUsage(cost_complete=False)

        if not litellm_usage and cost is None:
            return usage

        if litellm_usage and isinstance(litellm_usage, LiteLlmUsage):
            usage.input_tokens = litellm_usage.get("prompt_tokens", None)
            usage.output_tokens = litellm_usage.get("completion_tokens", None)
            usage.total_tokens = litellm_usage.get("total_tokens", None)
            prompt_details = litellm_usage.get("prompt_tokens_details", None)
            if prompt_details and hasattr(prompt_details, "cached_tokens"):
                usage.cached_tokens = prompt_details.cached_tokens
            elif prompt_details:
                logger.warning(
                    f"prompt_tokens_details has unexpected type {type(prompt_details)}, cached_tokens not extracted"
                )
        else:
            logger.warning(
                f"Unexpected usage format from litellm: {litellm_usage}. Expected Usage object, got {type(litellm_usage)}"
            )

        if (
            isinstance(cost, (int, float))
            and not isinstance(cost, bool)
            and math.isfinite(cost)
            and cost >= 0
        ):
            usage.cost = float(cost)
            usage.cost_complete = True
        elif cost is not None:
            # None is allowed, but no other types are expected
            logger.warning(
                f"Unexpected cost format from litellm: {cost}. Expected a finite nonnegative price, got {type(cost)}"
            )

        return usage

    async def cached_available_tools(self) -> list[KilnToolInterface]:
        if self._cached_available_tools is None:
            self._cached_available_tools = await self.available_tools()
        return self._cached_available_tools

    async def _tools_for_execution(self) -> list[KilnToolInterface]:
        """Registry-resolved tools plus :attr:`AdapterConfig.unmanaged_tools` (same order as ``litellm_tools``)."""
        registry = await self.cached_available_tools()
        unmanaged = self.base_adapter_config.unmanaged_tools or []
        return registry + unmanaged

    async def litellm_tools(self) -> list[ToolCallDefinition]:
        available_tools = await self.cached_available_tools()

        registry_defs = [await tool.toolcall_definition() for tool in available_tools]
        unmanaged = self.base_adapter_config.unmanaged_tools
        unmanaged_defs = (
            [await t.toolcall_definition() for t in unmanaged] if unmanaged else []
        )

        merged = registry_defs + unmanaged_defs
        seen_names: set[str] = set()
        for d in merged:
            name = d["function"]["name"]
            if name in seen_names:
                raise ValueError(
                    f"Duplicate tool name {name!r}: unmanaged and registry tools must have unique names."
                )
            seen_names.add(name)

        return [_non_strict_unless_set(d) for d in merged]

    async def process_tool_calls(
        self, tool_calls: list[ChatCompletionMessageToolCall] | None
    ) -> tuple[str | None, list[ChatCompletionToolMessageParamWrapper]]:
        """Run the model's tool calls concurrently.

        Returns the ``task_response`` arguments (if the model called it) and one
        tool message per other call. A call that fails (unknown tool, bad
        arguments, or the tool raising) yields an error tool message instead of
        an exception, so the model can recover and the run continues. Errors
        that ``is_run_ending_tool_error`` accepts still raise, so a caller can
        retry the run or report the real cause.
        """
        if tool_calls is None:
            return None, []

        assistant_output_from_toolcall: str | None = None
        tool_call_response_messages: list[ChatCompletionToolMessageParamWrapper] = []
        standard_tool_calls: list[ChatCompletionMessageToolCall] = []

        for tool_call in tool_calls:
            # Kiln "task_response" tool is used for returning structured output via tool calls.
            if tool_call.function.name == "task_response":
                assistant_output_from_toolcall = tool_call.function.arguments
            else:
                standard_tool_calls.append(tool_call)

        # Rejected before any tool runs: the results would be discarded, and a
        # paid sub-agent call would be on no record.
        if assistant_output_from_toolcall is not None and standard_tool_calls:
            raise RuntimeError(
                "Model asked for impossible combination: task_response tool call and other tool calls were both provided in the same turn. This is not supported as it means the model asked us to both return task_response results (ending the turn) and run new tools calls to send back to the model. If the model makes this mistake often, try a difference structured data model like JSON schema, where this is impossible."
            )

        if standard_tool_calls:
            tools_by_name = {
                await tool.name(): tool for tool in await self._tools_for_execution()
            }
            # What each call spent, for a cancellation that stops the batch:
            # gather() then returns no results and re-raises at most one call's
            # CancelledError (on Python 3.10, a new one).
            finished: list[ChatCompletionToolMessageParamWrapper] = []
            stopped: list[MessageUsage] = []

            async def run_one(
                tool_call: ChatCompletionMessageToolCall,
            ) -> ChatCompletionToolMessageParamWrapper:
                try:
                    message = await self._run_tool_call(tool_call, tools_by_name)
                except asyncio.CancelledError as cancelled:
                    spent = take_usage_before_cancel(cancelled)
                    if spent is not None:
                        stopped.append(spent)
                    raise
                finished.append(message)
                return message

            try:
                tool_call_response_messages = list(
                    await asyncio.gather(
                        *(run_one(tool_call) for tool_call in standard_tool_calls)
                    )
                )
            except asyncio.CancelledError as cancelled:
                spent = MessageUsage.from_trace(finished)
                for usage in stopped:
                    spent += usage
                if not spent.is_empty():
                    record_usage_before_cancel(cancelled, spent)
                raise

        return assistant_output_from_toolcall, tool_call_response_messages

    async def _run_tool_call(
        self,
        tool_call: ChatCompletionMessageToolCall,
        tools_by_name: dict[str, KilnToolInterface],
    ) -> ChatCompletionToolMessageParamWrapper:
        """Run one tool call and return its tool message.

        Mistakes in the model's call and exceptions from ``tool.run()`` become
        error messages. These still raise: cancellation (only ``Exception`` is
        caught), a broken tool definition, and errors that must fail the run
        (``is_run_ending_tool_error``).
        """
        tool_name = tool_call.function.name or ""
        tool = tools_by_name.get(tool_name)
        if tool is None:
            available = ", ".join(tools_by_name) or "none"
            return _tool_error_message(
                tool_call.id,
                f"Error: no tool named '{tool_name}'. Available tools: {available}.",
            )

        arguments = tool_call.function.arguments
        try:
            parsed_args = json.loads(arguments)
        except (json.JSONDecodeError, TypeError):
            return _tool_error_message(
                tool_call.id,
                f"Error: arguments for '{tool_name}' are not valid JSON: "
                f"{_truncate_for_model(str(arguments))}. Call it again with a JSON object.",
            )

        schema_error = await _tool_arguments_schema_error(tool, tool_name, parsed_args)
        if schema_error is not None:
            return _tool_error_message(
                tool_call.id,
                f"Error: arguments for '{tool_name}' don't match its schema: "
                f"{schema_error}. Call it again with corrected arguments.",
            )

        bind_error = _tool_arguments_bind_error(tool, parsed_args)
        if bind_error is not None:
            return _tool_error_message(
                tool_call.id,
                f"Error: '{tool_name}' doesn't accept these arguments: "
                f"{bind_error}. Call it again with only the arguments in its schema.",
            )

        context = ToolCallContext(allow_saving=self.base_adapter_config.allow_saving)
        try:
            result = await tool.run(context, **parsed_args)
        except ToolCallError as e:
            return _tool_error_message(
                tool_call.id,
                str(e) or f"Error: tool '{tool_name}' couldn't complete this call.",
            )
        except Exception as e:
            if is_run_ending_tool_error(e):
                raise
            logger.exception(
                f"Tool '{tool_name}' raised an unexpected exception. Returning an error result to the model."
            )
            # The exception text can hold internals (paths, hosts, secrets), and
            # this message is shown to the model and saved in the trace.
            error_message = _tool_error_message(
                tool_call.id,
                f"Error: tool '{tool_name}' failed unexpectedly and couldn't complete this call.",
            )
            # A tool that is itself a model run (a Kiln task tool) can fail after
            # it spent; that spend is part of what this run cost.
            spent = e.usage_before_failure() if isinstance(e, KilnRunError) else None
            if spent is not None:
                error_message["usage"] = spent
            return error_message

        tool_message = ChatCompletionToolMessageParamWrapper(
            role="tool",
            tool_call_id=tool_call.id,
            content=result.output,
            kiln_task_tool_data=result.kiln_task_tool_data
            if isinstance(result, KilnTaskToolResult)
            else None,
            is_error=result.is_error if result.is_error else None,
            error_message=result.error_message if result.error_message else None,
        )
        if result.usage is not None:
            tool_message["usage"] = result.usage
        return tool_message

    def litellm_message_to_trace_message(
        self,
        raw_message: LiteLLMMessage,
        latency_ms: int | None = None,
        usage: MessageUsage | None = None,
    ) -> ChatCompletionAssistantMessageParamWrapper:
        """
        Convert a LiteLLM Message object to an OpenAI compatible message, our ChatCompletionAssistantMessageParamWrapper
        """
        message: ChatCompletionAssistantMessageParamWrapper = {
            "role": "assistant",
        }
        if raw_message.role != "assistant":
            raise ValueError(
                "Model returned a message with a role other than assistant. This is not supported."
            )

        if hasattr(raw_message, "content"):
            message["content"] = raw_message.content
        if hasattr(raw_message, "reasoning_content"):
            message["reasoning_content"] = raw_message.reasoning_content
        provider_reasoning = self._provider_reasoning(raw_message)
        if provider_reasoning is not None:
            message["provider_reasoning"] = provider_reasoning
        if hasattr(raw_message, "tool_calls"):
            # Convert ChatCompletionMessageToolCall to ChatCompletionMessageToolCallParam
            open_ai_tool_calls: List[ChatCompletionMessageToolCallParam] = []
            for litellm_tool_call in function_tool_calls(raw_message.tool_calls):
                # Optional in the SDK for streaming responses, but should never be None at this point.
                if litellm_tool_call.function.name is None:
                    raise ValueError(MISSING_TOOL_NAME_ERROR)
                open_ai_tool_calls.append(
                    ChatCompletionMessageToolCallParam(
                        id=litellm_tool_call.id,
                        type="function",
                        function={
                            "name": litellm_tool_call.function.name,
                            "arguments": litellm_tool_call.function.arguments,
                        },
                    )
                )
            if len(open_ai_tool_calls) > 0:
                message["tool_calls"] = open_ai_tool_calls

        if latency_ms is not None:
            message["latency_ms"] = latency_ms

        if usage is not None:
            message["usage"] = usage

        if not message.get("content") and not message.get("tool_calls"):
            raise ValueError(EMPTY_RESPONSE_ERROR_MESSAGE)

        return message

    def _provider_reasoning(
        self, raw_message: LiteLLMMessage
    ) -> ProviderReasoning | None:
        """The signed or encrypted reasoning on ``raw_message``, or None when it has
        none. OpenRouter's ``reasoning_details`` arrive in LiteLLM's
        ``provider_specific_fields``; the other lists are attributes of the message."""
        provider_fields = getattr(raw_message, "provider_specific_fields", None)
        thinking_blocks = _copy_dict_items(
            getattr(raw_message, "thinking_blocks", None)
        )
        reasoning_details = _copy_dict_items(
            provider_fields.get("reasoning_details")
            if isinstance(provider_fields, dict)
            else None
        )
        reasoning_items = _copy_dict_items(
            getattr(raw_message, "reasoning_items", None)
        )
        if not (thinking_blocks or reasoning_details or reasoning_items):
            return None

        reasoning: ProviderReasoning = {"model_id": self.litellm_model_id()}
        if thinking_blocks:
            reasoning["thinking_blocks"] = thinking_blocks
        if reasoning_details:
            reasoning["reasoning_details"] = reasoning_details
        if reasoning_items:
            reasoning["reasoning_items"] = reasoning_items
        return reasoning

    def all_messages_to_trace(
        self,
        messages: list[ChatCompletionMessageIncludingLiteLLM],
        message_latency: dict[int, int] | None = None,
        message_usage: dict[int, MessageUsage] | None = None,
    ) -> list[ChatCompletionMessageParam]:
        """
        Internally we allow LiteLLM Message objects, but for trace we need OpenAI compatible types. Replace LiteLLM Message objects with OpenAI compatible types.

        Non-LiteLLM dict messages pass through unchanged. Any per-message
        ``usage``/``latency_ms`` already attached to those dicts (e.g. from a
        seeded prior trace) is preserved.
        """
        trace: list[ChatCompletionMessageParam] = []
        for i, message in enumerate(messages):
            if isinstance(message, LiteLLMMessage):
                latency_ms = message_latency.get(i) if message_latency else None
                usage = message_usage.get(i) if message_usage else None
                trace.append(
                    self.litellm_message_to_trace_message(message, latency_ms, usage)
                )
            else:
                trace.append(message)
        return trace

    def _messages_to_trace(
        self,
        messages: list[ChatCompletionMessageParam],
    ) -> list[ChatCompletionMessageParam]:
        """Override: the `messages` list may transiently contain LiteLLM
        Message objects. Normalize to API-safe shapes for export on error.
        """
        return self.all_messages_to_trace(messages)  # type: ignore[arg-type]
