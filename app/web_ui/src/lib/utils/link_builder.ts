import type { Eval, ToolSetType } from "$lib/types"
import { assertNever } from "$lib/utils/exhaustive"

const FINE_TUNE_PROMPT_PREFIX = "fine_tune_prompt::"

export function prompt_link(
  project_id: string,
  task_id: string,
  prompt_id: string,
): string | undefined {
  if (!project_id || !task_id || !prompt_id) {
    return undefined
  }
  // Special case for fine-tuned prompts
  if (prompt_id.startsWith(FINE_TUNE_PROMPT_PREFIX)) {
    // Get the last component of the prompt ID. fine_tune_prompt::[project_id]::[task_id]::fine_tune_id
    const trimmed_prompt_id = prompt_id.replace(FINE_TUNE_PROMPT_PREFIX, "")
    const fine_tune_id =
      trimmed_prompt_id.split("::").pop() || trimmed_prompt_id
    return `/fine_tune/${project_id}/${task_id}/fine_tune/${encodeURIComponent(fine_tune_id)}`
  }
  // ID style prompt, link to saved
  return `/prompts/${project_id}/${task_id}/saved/${encodeURIComponent(prompt_id)}`
}

export function dataset_item_link(
  project_id: string,
  task_id: string,
  run_id: string,
): string | null {
  if (!project_id || !task_id || !run_id) {
    return null
  }
  return `/dataset/${project_id}/${task_id}/${run_id}/run`
}

function encode_path(...segments: string[]): string {
  return segments.map((segment) => `/${encodeURIComponent(segment)}`).join("")
}

/** `path` with the parameters that have a value. */
function with_query(
  path: string,
  params: Record<string, string | null | undefined>,
): string {
  const query = new URLSearchParams()
  for (const [name, value] of Object.entries(params)) {
    if (value) {
      query.set(name, value)
    }
  }
  const search = query.toString()
  return search ? `${path}?${search}` : path
}

export function run_configs_link(project_id: string, task_id: string): string {
  return `/run_configs${encode_path(project_id, task_id)}`
}

/** On Run Configs, this hash opens the dialog that creates a run config. */
export const CREATE_RUN_CONFIG_HASH = "#create"

export function create_run_config_dialog_link(
  project_id: string,
  task_id: string,
): string {
  return `${run_configs_link(project_id, task_id)}${CREATE_RUN_CONFIG_HASH}`
}

export function create_run_config_link(
  project_id: string,
  task_id: string,
  params: {
    model?: string | null
    prompt_id?: string | null
    skill_id?: string | null
  } = {},
): string {
  return with_query(`${run_configs_link(project_id, task_id)}/create`, params)
}

export function run_config_link(
  project_id: string,
  task_id: string,
  run_config_id: string,
): string {
  return `/run_configs${encode_path(project_id, task_id, run_config_id)}`
}

/** The first breadcrumb of every page that the sidebar nests under Run Configs. */
export function run_configs_breadcrumb(
  project_id: string,
  task_id: string | null,
): { label: string; href: string } {
  return {
    label: "Run Configs",
    // Without a current task, the link still opens a page that says so.
    href: run_configs_link(project_id, String(task_id)),
  }
}

export type EvalJudgesTarget = {
  eval_id: string
  /** Null for an eval without a spec. */
  spec_id: string | null
  template: Eval["template"]
}

/** The page where the default judge of an eval is chosen. */
export function eval_judges_link(
  project_id: string,
  task_id: string,
  { eval_id, spec_id, template }: EvalJudgesTarget,
): string {
  const eval_path = encode_path(
    project_id,
    task_id,
    spec_id ?? "legacy",
    eval_id,
  )
  // A RAG eval's default judge is chosen where its run configs are compared.
  const page = template === "rag" ? "compare_run_configs" : "eval_configs"
  return `/specs${eval_path}/${page}`
}

export function sub_agents_link(project_id: string): string {
  return `/sub_agents${encode_path(project_id)}`
}

export function add_sub_agent_link(
  project_id: string,
  params: {
    name?: string | null
    description?: string | null
    task_id?: string | null
    run_config_id?: string | null
  } = {},
): string {
  return with_query(`${sub_agents_link(project_id)}/add`, params)
}

export function sub_agent_link(
  project_id: string,
  tool_server_id: string,
): string {
  return `/sub_agents${encode_path(project_id, tool_server_id)}`
}

export function experiment_lineage_link(
  project_id: string,
  task_id: string,
  selected_id?: string | null,
): string {
  return with_query(
    `/optimize${encode_path(project_id, task_id)}/experiment_evolution`,
    { selected: selected_id },
  )
}

// The Compare page reads `models` with URLSearchParams and splits it on ",",
// with an empty entry for an empty column. Without `models` and `columns`, it
// opens with its own default selection.
export function compare_run_configs_link(
  project_id: string,
  task_id: string,
  run_config_ids: (string | null)[],
): string {
  const params = new URLSearchParams({ from: "run_configs" })
  if (run_config_ids.length > 0) {
    params.set("columns", String(run_config_ids.length))
    params.set("models", run_config_ids.map((id) => id ?? "").join(","))
  }
  return `/specs/${project_id}/${task_id}/compare?${params.toString()}`
}

export function tool_link(project_id: string, tool_id: string): string | null {
  if (!project_id || !tool_id) {
    return null
  }
  if (
    tool_id.startsWith("mcp::remote::") ||
    tool_id.startsWith("mcp::local::")
  ) {
    return `/tools/${project_id}/tool_servers/${tool_id.split("::")[2]}`
  } else if (tool_id.startsWith("kiln_task::")) {
    return sub_agent_link(project_id, tool_id.split("::")[1])
  } else if (tool_id.startsWith("kiln_tool::skill::")) {
    return `/skills/${project_id}/${tool_id.split("::")[2]}`
  } else if (tool_id.startsWith("kiln_tool::rag::")) {
    return `/docs/rag_configs/${project_id}/${tool_id.split("::")[2]}/rag_config`
  } else if (tool_id.startsWith("kiln_tool::code::")) {
    return `/tools/${project_id}/code_tools/${tool_id.split("::")[2]}`
  } else if (tool_id.startsWith("kiln_tool::")) {
    return `/tools/${project_id}`
  } else {
    return null
  }
}

export function tool_set_type_label(type: ToolSetType): string {
  switch (type) {
    case "code":
      return "Code Tool"
    case "mcp":
      return "MCP"
    case "openenv":
      return "OpenEnv"
    case "search":
      return "Search"
    case "kiln_task":
      return "Kiln Task"
    case "demo":
      return "Demo"
    case "skill":
      return "Skill"
    case "builtin":
      return "Built-in"
    case "sandbox_code":
      return "Sandbox Code"
    default:
      // Compile error here means a new ToolSetType needs a label above.
      return assertNever(type)
  }
}
