import type {
  ExternalToolApiDescription,
  ToolApiDescription,
  ToolSetApiDescription,
  ToolSetType,
} from "$lib/types"
import { writable } from "svelte/store"
import { tool_link } from "$lib/utils/link_builder"
import { indexedDBStore } from "./index_db_store"
import { LLM_JUDGE_TOOL_ID } from "$lib/utils/built_in_tool_ids"
import { openenv_tool_name } from "$lib/utils/openenv"
import { arrays_equal } from "$lib/utils/collections"

type ToolsStore = {
  selected_tool_ids_by_task_id: Record<string, string[]>
}

// Which sandboxed-code allowlist a tool picker is editing, if any. "none" is every
// picker that selects agent tools.
export type SandboxCodeContext = "none" | "code_tool" | "code_eval"

// Tools the server marks as needing a code judge's score schema. `llm_judge` errors
// without one, so it is offered in the code-eval picker alone — a narrowing within
// the sandbox_code set that the set type cannot express on its own.
// Module-private on purpose: pickers must go through
// is_tool_selectable_in_context() rather than matching ids themselves.
const CODE_EVAL_ONLY_TOOL_IDS = [LLM_JUDGE_TOOL_ID]

// Whether a picker in `context` may offer a tool, given the set that carries it.
//
// The coarse rule is the server's: a "sandbox_code" set holds tools that only
// user-authored sandboxed code can call, so no agent picker may offer them. Keying
// on the set type rather than on tool ids means renaming a KilnBuiltInToolId cannot
// silently leak these back into every picker.
export function is_tool_selectable_in_context(
  tool_id: string,
  tool_set_type: ToolSetType,
  context: SandboxCodeContext,
): boolean {
  if (tool_set_type !== "sandbox_code") {
    return true
  }
  if (context === "none") {
    return false
  }
  if (CODE_EVAL_ONLY_TOOL_IDS.includes(tool_id)) {
    return context === "code_eval"
  }
  return true
}

const tools_store_key = "tools_store"
export const { store: tools_store, initialized: tools_store_initialized } =
  indexedDBStore<ToolsStore>(tools_store_key, {
    selected_tool_ids_by_task_id: {},
  })

export const selected_tool_for_task =
  writable<ExternalToolApiDescription | null>(null)

export function get_tools_property_info(
  tool_ids: string[],
  project_id: string,
  available_tools: Record<string, ToolSetApiDescription[]>,
): { value: string | string[]; links: (string | null)[] | undefined } {
  const project_tools = available_tools[project_id]
  if (!project_tools) {
    return { value: "Loading...", links: undefined }
  }
  if (tool_ids.length > 0) {
    const tool_names = get_tool_names_from_ids(tool_ids, project_tools)
    return {
      value: tool_names,
      links: tool_ids.map((id) => tool_link(project_id, id)),
    }
  } else {
    return { value: "None", links: undefined }
  }
}

export function get_tool_server_name(
  available_tools: Record<string, ToolSetApiDescription[]>,
  project_id: string,
  tool_id: string | null | undefined,
): string | null {
  if (!tool_id) {
    return null
  }
  const project_tools = available_tools[project_id]
  if (!project_tools) {
    return null
  }
  for (const tool_set of project_tools) {
    if (tool_set.tools.some((tool) => tool.id === tool_id)) {
      return tool_set.set_name
    }
  }
  return null
}

export function get_tool_names_from_ids(
  tool_ids: string[],
  project_tools: ToolSetApiDescription[],
): string[] {
  if (!project_tools) {
    return tool_ids // Return IDs if we don't have the tools loaded for some reason
  }

  const duplicates = duplicate_tool_names(project_tools)
  const all_tools = project_tools.flatMap((tool_set) => tool_set.tools)
  const tool_map = new Map(
    all_tools.map((tool) => [tool.id, tool_display_name(tool, duplicates)]),
  )

  // A tool missing from the project falls back to its id, except an offline
  // OpenEnv's tool, whose id carries its tool name.
  return tool_ids.map((id) => tool_map.get(id) || openenv_tool_name(id) || id)
}

// Tool names carried by more than one tool. Counted across every tool set it is
// given rather than within a set, because a Kiln task tool sharing a name with an
// MCP tool is exactly as ambiguous as two Kiln task tools sharing one.
export function duplicate_tool_names(
  tool_sets: ToolSetApiDescription[],
): Set<string> {
  const seen = new Set<string>()
  const duplicates = new Set<string>()
  for (const tool_set of tool_sets) {
    for (const tool of tool_set.tools) {
      if (seen.has(tool.name)) {
        duplicates.add(tool.name)
      }
      seen.add(tool.name)
    }
  }
  return duplicates
}

// What to call a tool wherever it is listed for a user.
//
// Nothing stops two Kiln task tools, code tools, search tools, or skills from
// carrying the same name and description -- duplicates are allowed within a
// project, and the Kiln task create form even defaults the name to the task's --
// which leaves them indistinguishable in a list or a picker. An ambiguous one is
// qualified by the id inside its tool id, the same id shown on its detail page
// and in that page's URL, so the user has something to match against.
//
// MCP tools never earn the qualifier: they are already grouped under their
// server, and their id's tail is the tool name itself, not an id.
export function tool_display_name(
  tool: ToolApiDescription,
  duplicate_names: Set<string>,
): string {
  if (!duplicate_names.has(tool.name)) {
    return tool.name
  }
  const qualifier_id = tool_qualifier_id(tool.id)
  return qualifier_id ? `${tool.name} (${qualifier_id})` : tool.name
}

// The persistent-object id inside a Kiln task, code, search, or skill tool id --
// the id that disambiguates same-named tools of these types. Null for every
// other type.
export function tool_qualifier_id(tool_id: string): string | null {
  for (const prefix of [
    KILN_TASK_TOOL_ID_PREFIX,
    CODE_TOOL_ID_PREFIX,
    RAG_TOOL_ID_PREFIX,
    SKILL_TOOL_ID_PREFIX,
  ]) {
    if (tool_id.startsWith(prefix)) {
      return tool_id.slice(prefix.length) || null
    }
  }
  return null
}

const KILN_TASK_TOOL_ID_PREFIX = "kiln_task::"
const CODE_TOOL_ID_PREFIX = "kiln_tool::code::"
const RAG_TOOL_ID_PREFIX = "kiln_tool::rag::"

// The tool server id inside a Kiln task tool id, or null for every other tool type.
export function kiln_task_tool_server_id(tool_id: string): string | null {
  if (!tool_id.startsWith(KILN_TASK_TOOL_ID_PREFIX)) {
    return null
  }
  return tool_id.slice(KILN_TASK_TOOL_ID_PREFIX.length) || null
}

const SKILL_TOOL_ID_PREFIX = "kiln_tool::skill::"

export function is_skill_tool_id(id: string): boolean {
  return id.startsWith(SKILL_TOOL_ID_PREFIX)
}

export function split_tool_and_skill_ids(ids: string[]): {
  tool_ids: string[]
  skill_ids: string[]
} {
  return {
    tool_ids: ids.filter((id) => !is_skill_tool_id(id)),
    skill_ids: ids.filter((id) => is_skill_tool_id(id)),
  }
}

// Whether a saved tool list selects these tools and skills. At run time the
// tools go to the model in their saved order and the skills follow, bundled
// as one tool (assemble_unique_agent_tools in base_adapter.py), so only the
// order within each group changes what the model sees. Where skills sit
// among tools in the saved list doesn't: a config written outside the UI can
// interleave them and still match.
export function tool_ids_match(
  saved_ids: string[],
  tool_ids: string[],
  skill_ids: string[],
): boolean {
  const saved = split_tool_and_skill_ids(saved_ids)
  return (
    arrays_equal(saved.tool_ids, tool_ids) &&
    arrays_equal(saved.skill_ids, skill_ids)
  )
}
