import { writable, get } from "svelte/store"
import { client } from "$lib/api_client"
import type { Eval } from "$lib/types"
import type { TagCounts } from "./tag_store"

export const eval_tag_store_by_task_id = writable<Record<string, TagCounts>>({})

const loading_eval_tags = writable<Record<string, boolean>>({})

/** How many of the task's evals use each tag. Archived evals are left out. */
export function count_eval_tags(evals: Eval[]): TagCounts {
  const counts: TagCounts = {}
  for (const evaluator of evals) {
    if (evaluator.status === "archived") continue
    for (const tag of evaluator.tags ?? []) {
      counts[tag] = (counts[tag] || 0) + 1
    }
  }
  return counts
}

/** Replace a task's counts with ones computed from evals the caller already loaded. */
export function set_eval_tags(task_id: string, evals: Eval[]) {
  eval_tag_store_by_task_id.set({
    ...get(eval_tag_store_by_task_id),
    [task_id]: count_eval_tags(evals),
  })
}

/** Drop a task's counts, so the next load_eval_tags fetches them again. */
export function invalidate_eval_tags(task_id: string) {
  const { [task_id]: _, ...rest } = get(eval_tag_store_by_task_id)
  eval_tag_store_by_task_id.set(rest)
}

export async function load_eval_tags(
  project_id: string,
  task_id: string,
): Promise<TagCounts> {
  const existing = get(eval_tag_store_by_task_id)[task_id]
  if (existing) {
    return existing
  }
  if (get(loading_eval_tags)[task_id]) {
    return {}
  }
  loading_eval_tags.set({ ...get(loading_eval_tags), [task_id]: true })
  try {
    const { data, error } = await client.GET(
      "/api/projects/{project_id}/tasks/{task_id}/evals",
      { params: { path: { project_id, task_id } } },
    )
    if (error) {
      throw error
    }
    set_eval_tags(task_id, data.evals)
    return get(eval_tag_store_by_task_id)[task_id] ?? {}
  } catch (error: unknown) {
    // Suggestions are optional: the picker still accepts typed tags without them.
    console.error("Error loading eval tags", error)
    return {}
  } finally {
    loading_eval_tags.set({ ...get(loading_eval_tags), [task_id]: false })
  }
}
