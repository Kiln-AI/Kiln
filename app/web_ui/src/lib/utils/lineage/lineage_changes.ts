import type { KilnAgentRunConfigProperties, TaskRunConfig } from "$lib/types"
import { sets_equal } from "$lib/utils/collections"
import { inputTransformsEqual } from "$lib/utils/run_config_formatters"
import { split_tool_and_skill_ids } from "$lib/stores/tools_store"

export type ChangeKind = "prompt" | "tools" | "skills" | "model" | "settings"
export const CHANGE_KINDS: readonly ChangeKind[] = [
  "prompt",
  "tools",
  "skills",
  "model",
  "settings",
]

export type SettingField =
  | "temperature"
  | "top_p"
  | "thinking_level"
  | "max_output_tokens"
  | "seed"
  | "frequency_penalty"
  | "presence_penalty"
  | "structured_output_mode"
  | "input_transform"

export const SETTING_FIELDS: readonly SettingField[] = [
  "temperature",
  "top_p",
  "thinking_level",
  "max_output_tokens",
  "seed",
  "frequency_penalty",
  "presence_penalty",
  "structured_output_mode",
  "input_transform",
]

/**
 * The kinds of change from `parent` to `child`, in CHANGE_KINDS order. An MCP
 * run config has only its tool to compare, so any difference involving one
 * counts as a model change.
 */
export function detect_changes(
  parent: TaskRunConfig,
  child: TaskRunConfig,
): ChangeKind[] {
  const a = parent.run_config_properties
  const b = child.run_config_properties
  if (a.type === "kiln_agent" && b.type === "kiln_agent") {
    return agent_changes(a, b)
  }
  if (a.type === "mcp" && b.type === "mcp") {
    return a.tool_reference.tool_id === b.tool_reference.tool_id
      ? []
      : ["model"]
  }
  return ["model"]
}

export function changed_setting_fields(
  parent: KilnAgentRunConfigProperties,
  child: KilnAgentRunConfigProperties,
): SettingField[] {
  const changed: Record<SettingField, boolean> = {
    temperature: parent.temperature !== child.temperature,
    top_p: parent.top_p !== child.top_p,
    thinking_level: optional_differs(
      parent.thinking_level,
      child.thinking_level,
    ),
    max_output_tokens: optional_differs(
      parent.max_output_tokens,
      child.max_output_tokens,
    ),
    seed: optional_differs(parent.seed, child.seed),
    frequency_penalty: optional_differs(
      parent.frequency_penalty,
      child.frequency_penalty,
    ),
    presence_penalty: optional_differs(
      parent.presence_penalty,
      child.presence_penalty,
    ),
    structured_output_mode:
      parent.structured_output_mode !== child.structured_output_mode,
    input_transform: !inputTransformsEqual(
      parent.input_transform,
      child.input_transform,
    ),
  }
  return SETTING_FIELDS.filter((field) => changed[field])
}

// An unset optional setting can arrive as null or be left out.
function optional_differs<T>(
  a: T | null | undefined,
  b: T | null | undefined,
): boolean {
  return (a ?? null) !== (b ?? null)
}

function agent_changes(
  a: KilnAgentRunConfigProperties,
  b: KilnAgentRunConfigProperties,
): ChangeKind[] {
  const tools_a = split_tool_and_skill_ids(a.tools_config?.tools ?? [])
  const tools_b = split_tool_and_skill_ids(b.tools_config?.tools ?? [])
  const changed: Record<ChangeKind, boolean> = {
    prompt: a.prompt_id !== b.prompt_id,
    tools: !sets_equal(new Set(tools_a.tool_ids), new Set(tools_b.tool_ids)),
    skills: !sets_equal(new Set(tools_a.skill_ids), new Set(tools_b.skill_ids)),
    model:
      a.model_name !== b.model_name ||
      a.model_provider_name !== b.model_provider_name,
    settings: changed_setting_fields(a, b).length > 0,
  }
  return CHANGE_KINDS.filter((kind) => changed[kind])
}
