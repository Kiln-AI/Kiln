import { get, type Readable } from "svelte/store"
import { client } from "$lib/api_client"
import type { Eval, Spec } from "$lib/types"
import { create_latest_loader, type LoadState } from "./latest_loader"

export type TaskEvalsStore = {
  evals: Readable<LoadState<Eval[]>>
  /** The evals' specs, which have the priority of older evals. */
  specs: Readable<LoadState<Spec[]>>
  /** Does nothing once they're loaded, so it can also retry. */
  load_evals: () => Promise<void>
  load_specs: () => Promise<void>
}

/** A task's evals, and their specs. Neither waits for the other. */
export function create_task_evals(
  project_id: string,
  task_id: string,
): TaskEvalsStore {
  const evals = create_latest_loader<Eval[]>()
  const specs = create_latest_loader<Spec[]>()
  const params = { path: { project_id, task_id } }

  async function get_evals(signal: AbortSignal): Promise<Eval[]> {
    const { data, error } = await client.GET(
      "/api/projects/{project_id}/tasks/{task_id}/evals",
      { params, signal },
    )
    if (error) throw error
    return data.evals
  }

  async function get_specs(signal: AbortSignal): Promise<Spec[]> {
    const { data, error } = await client.GET(
      "/api/projects/{project_id}/tasks/{task_id}/specs",
      { params, signal },
    )
    if (error) throw error
    return data
  }

  return {
    evals: { subscribe: evals.subscribe },
    specs: { subscribe: specs.subscribe },
    async load_evals() {
      if (!get(evals).data) await evals.load(get_evals)
    },
    async load_specs() {
      if (!get(specs).data) await specs.load(get_specs)
    },
  }
}
