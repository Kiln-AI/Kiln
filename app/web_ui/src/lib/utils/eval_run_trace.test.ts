import { describe, expect, it } from "vitest"
import { eval_run_result } from "$lib/utils/compare/__tests__/changed_cases_fixtures"
import { is_trace_missing, parse_conversation } from "./eval_run_trace"

const user = { role: "user", content: "Hi" }
const with_trace = (trace: unknown) =>
  eval_run_result({
    task_run_trace: typeof trace === "string" ? trace : JSON.stringify(trace),
  })

describe("parse_conversation", () => {
  it("returns a conversation, tool calls included", () => {
    const trace = [
      { role: "system", content: "Be kind." },
      user,
      {
        role: "assistant",
        content: null,
        tool_calls: [
          { id: "1", type: "function", function: { name: "f", arguments: "" } },
        ],
      },
      { role: "tool", tool_call_id: "1", content: "{}" },
    ]
    expect(parse_conversation(with_trace(trace))).toEqual(trace)
  })

  it.each([
    ["no trace", null],
    ["text that isn't JSON", "Hello"],
    ["JSON that isn't a list", { role: "user" }],
    ["a role the chat doesn't know", [user, { role: "critic", content: "" }]],
    ["content in parts", [{ role: "user", content: [{ type: "text" }] }]],
    [
      "a tool call without a name",
      [user, { role: "assistant", tool_calls: [{ id: "1" }] }],
    ],
    ["nothing to draw", [{ role: "system", content: "Be kind." }]],
  ])("returns null for %s", (_, trace) => {
    const result =
      trace === null
        ? eval_run_result({ task_run_trace: null })
        : with_trace(trace)
    expect(parse_conversation(result)).toBeNull()
  })
})

it("knows a trace is missing only when the scored run didn't load", () => {
  expect(is_trace_missing(eval_run_result({ output: null }))).toBe(true)
  expect(is_trace_missing(eval_run_result({ output: "" }))).toBe(false)
  expect(
    is_trace_missing(
      eval_run_result({ output: null, eval_run: { scored_run_id: null } }),
    ),
  ).toBe(false)
})
