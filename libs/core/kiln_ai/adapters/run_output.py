from dataclasses import dataclass
from typing import Dict

from litellm.types.utils import ChoiceLogprobs

from kiln_ai.utils.open_ai_types import (
    ChatCompletionMessageParam,
    trace_has_pending_client_tool_calls,
)


@dataclass
class RunOutput:
    output: Dict | str
    intermediate_outputs: Dict[str, str] | None
    output_logprobs: ChoiceLogprobs | None = None
    trace: list[ChatCompletionMessageParam] | None = None
    # The run config's max_output_tokens when the final reply stopped at it, so
    # output that fails to parse can be reported as hitting the limit.
    max_output_tokens_reached: int | None = None

    @property
    def is_toolcall_pending(self) -> bool:
        """True if the trace ends with an assistant message awaiting client tool execution."""
        return trace_has_pending_client_tool_calls(self.trace)
