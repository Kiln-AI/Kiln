import type { RouteId } from "$app/types"

/**
 * The pages to mount again when a link leads to the same page with another ID.
 *
 * SvelteKit keeps a page mounted then. These would keep what they read once, a
 * filled in form or an open dialog for the first ID, and save or delete with the
 * second. An ID can also be in a search parameter, so those are listed too.
 *
 * A search parameter that only fills in a form isn't listed: with another
 * `prompt_id`, say, the form for a new run config stays as it is.
 */
const MOUNTED_FOR_EACH_ID: Partial<Record<RouteId, string[]>> = {
  "/(app)/docs/library/[project_id]/[document_id]": [],
  "/(app)/fine_tune/[project_id]/[task_id]/create_finetune": [],
  "/(app)/generate/[project_id]/[task_id]/data_guide": [],
  "/(app)/generate/[project_id]/[task_id]/data_guide/refine": [],
  "/(app)/generate/[project_id]/[task_id]/data_guide_setup": [],
  "/(app)/generate/[project_id]/[task_id]/data_guide_setup_copilot": [],
  "/(app)/generate/[project_id]/[task_id]/data_guide_setup_copilot/[job_id]":
    [],
  "/(app)/generate/[project_id]/[task_id]/synth": [],
  "/(app)/prompts/[project_id]/[task_id]/edit_base_prompt": [],
  "/(app)/prompts/[project_id]/[task_id]/saved/[prompt_id]": [],
  "/(app)/run_configs/[project_id]/[task_id]": [],
  "/(app)/run_configs/[project_id]/[task_id]/create": [],
  "/(app)/settings/clone_task/[project_id]/[task_id]": [],
  "/(app)/settings/edit_task/[project_id]/[task_id]": [],
  "/(app)/skills/[project_id]/clone/[skill_id]": [],
  "/(app)/specs/[project_id]/[task_id]/builder": [],
  "/(app)/specs/[project_id]/[task_id]/compare": [],
  "/(app)/specs/[project_id]/[task_id]/select_template": [],
  "/(app)/specs/[project_id]/[task_id]/spec_builder": [],
  "/(app)/specs/[project_id]/[task_id]/[spec_id]": [],
  "/(app)/specs/[project_id]/[task_id]/[spec_id]/[eval_id]": [],
  "/(app)/specs/[project_id]/[task_id]/[spec_id]/[eval_id]/compare_run_configs":
    [],
  "/(app)/specs/[project_id]/[task_id]/[spec_id]/[eval_id]/create_eval_config":
    [],
  "/(app)/specs/[project_id]/[task_id]/[spec_id]/[eval_id]/create_eval_config/[eval_config_type]":
    [],
  "/(app)/tools/[project_id]/add_tool_to_task": ["tool_id"],
  "/(app)/tools/[project_id]/add_tools/code_tool": [],
  "/(app)/tools/[project_id]/code_tools/[code_tool_id]": [],
  "/(app)/tools/[project_id]/create_task_from_tool": ["tool_id"],
  "/(app)/tools/[project_id]/edit_tool_server/[tool_server_id]": [],
  "/(app)/tools/[project_id]/openenv_servers/[openenv_server_id]": [],
  "/(app)/tools/[project_id]/tool_servers/[tool_server_id]": [],
}

type Page = {
  route: { id: string | null }
  params: Record<string, string | undefined>
  url: URL
}

/** Changes when the page has to be mounted again, and is empty for other pages. */
export function page_key({ route, params, url }: Page): string {
  const search_params = MOUNTED_FOR_EACH_ID[route.id as RouteId]
  if (!search_params) return ""
  const ids = Object.keys(params).filter((name) => name.endsWith("_id"))
  return [
    ...ids.map((name) => params[name]),
    ...search_params.map((name) => url.searchParams.get(name)),
  ].join("/")
}
