import type { EvalRunWithTrace, Trace } from "$lib/types"

export const TRACE_MISSING_MESSAGE =
  "Trace unavailable. It may have been deleted or not included in an import."

/**
 * Whether the run that was scored could not be loaded. A run that loads always
 * has a string output, so null means its trace is gone. Its input can still be
 * there, because that also comes from the dataset item.
 */
export function is_trace_missing(result: EvalRunWithTrace): boolean {
  return !!result.eval_run.scored_run_id && result.output == null
}

/** The run's conversation, or null when it has none that ChatTrace can draw. */
export function parse_conversation(result: EvalRunWithTrace): Trace | null {
  if (!result.task_run_trace) return null
  try {
    const raw: unknown = JSON.parse(result.task_run_trace)
    return is_renderable_trace(raw) ? raw : null
  } catch {
    return null
  }
}

// The roles ChatTrace understands: it draws user and assistant bubbles and
// filters the rest. Any other role would silently speak as the assistant.
const RENDERABLE_ROLES: ReadonlySet<string> = new Set([
  "user",
  "assistant",
  "system",
  "developer",
  "tool",
])

// ChatTrace only renders string message content, and only as user and
// assistant bubbles (it filters system, developer and tool roles). So a trace
// counts as renderable only if every element is a message object with a role
// ChatTrace knows, every user/assistant content is a string or absent, every
// tool call carries the id and function name ChatTrace dereferences, and at
// least one user or assistant message exists. Anything else — a stored array
// that is not a message list, content-part lists it would show as an empty
// message, a role it would mislabel as the assistant, a tool call it would
// throw on mid-render, a trace with no bubbles to show — falls back to the
// flat view instead of throwing or rendering a lossy cell.
function is_renderable_trace(raw: unknown): raw is Trace {
  if (!Array.isArray(raw)) {
    return false
  }
  let has_bubble = false
  for (const message of raw) {
    if (typeof message !== "object" || message === null) {
      return false
    }
    const role = (message as { role?: unknown }).role
    if (typeof role !== "string" || !RENDERABLE_ROLES.has(role)) {
      return false
    }
    if (role === "user" || role === "assistant") {
      const content = (message as { content?: unknown }).content
      if (
        content !== undefined &&
        content !== null &&
        typeof content !== "string"
      ) {
        return false
      }
      has_bubble = true
    }
    const tool_calls = (message as { tool_calls?: unknown }).tool_calls
    if (tool_calls && !are_renderable_tool_calls(tool_calls)) {
      return false
    }
  }
  return has_bubble
}

// ChatTrace reads `id` and `function.name` off every tool call without
// guarding either, so a malformed one throws while the dialog is opening.
// Tool results are safe: ChatTrace type-checks `tool_call_id` before use.
function are_renderable_tool_calls(tool_calls: unknown): boolean {
  if (!Array.isArray(tool_calls)) {
    return false
  }
  for (const tool_call of tool_calls) {
    if (typeof tool_call !== "object" || tool_call === null) {
      return false
    }
    if (typeof (tool_call as { id?: unknown }).id !== "string") {
      return false
    }
    const fn = (tool_call as { function?: unknown }).function
    if (typeof fn !== "object" || fn === null) {
      return false
    }
    if (typeof (fn as { name?: unknown }).name !== "string") {
      return false
    }
  }
  return true
}
