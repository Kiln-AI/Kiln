import { writable, type Readable } from "svelte/store"
import {
  case_set_key,
  is_set_running,
  jobs_since,
  type CaseSet,
  type Launch,
  type Refusal,
} from "$lib/utils/compare/case_set_run"
import { server_message } from "$lib/utils/error_handlers"
import { job_exists, run_eval_job, type JobRecord } from "./jobs_api"
import { project_jobs } from "./jobs_store"

export type CaseSetRunsState = {
  jobs: JobRecord[]
  /** By `case_set_key`. */
  launches: Record<string, Launch>
}

export type CaseSetRunsStore = Readable<CaseSetRunsState> & {
  /** Report when these sets stop running, whoever started them. */
  watch: (sets: CaseSet[]) => void
  /** Does nothing for a set that's already running. */
  start: (set: CaseSet, run_config_ids: string[]) => Promise<void>
}

/**
 * Runs sets of a project's evals as background jobs, and calls `on_finished`
 * when a set it started or watches has no jobs left to wait for.
 */
export function create_case_set_runs(
  project_id: string,
  on_finished: (set: CaseSet) => void,
): CaseSetRunsStore {
  let state: CaseSetRunsState = { jobs: [], launches: {} }
  const watched = new Map<string, { set: CaseSet; running: boolean }>()
  const { subscribe, set: publish } = writable(state, () =>
    project_jobs(project_id).subscribe((jobs) => {
      apply({
        jobs: [...jobs.values()],
        launches: without_unlisted(state.launches, (id) => jobs.has(id)),
      })
      drop_lost_jobs()
    }),
  )

  /** A job that the server lost in a restart never gets into the job list. */
  async function drop_lost_jobs() {
    const ids = Object.values(state.launches).flatMap(
      (launch) => launch.unlisted_job_ids,
    )
    const lost = await Promise.all(ids.map(is_lost))
    if (!lost.includes(true)) return
    apply({
      ...state,
      launches: without_unlisted(
        state.launches,
        (id) => lost[ids.indexOf(id)] ?? false,
      ),
    })
  }

  function is_running(set: CaseSet): boolean {
    return is_set_running(set, state.jobs, state.launches[case_set_key(set)])
  }

  function apply(next: CaseSetRunsState) {
    const listed = new Set(state.jobs.map((job) => job.id))
    const new_jobs = next.jobs.filter((job) => !listed.has(job.id))
    state = next
    const finished: CaseSet[] = []
    for (const [key, entry] of watched) {
      const was_running = entry.running
      entry.running = is_running(entry.set)
      // A job whose request failed can have ended before it's first listed.
      const launch = state.launches[key]
      const has_new_job =
        !!launch && jobs_since(entry.set, new_jobs, launch).length > 0
      if (!entry.running && (was_running || has_new_job)) {
        finished.push(entry.set)
        forget_jobs(key)
      }
    }
    publish(state)
    finished.forEach((set) => on_finished(set))
  }

  /** So that a later run of the set doesn't add these to its progress. */
  function forget_jobs(key: string) {
    const launch = state.launches[key]
    if (!launch) return
    state = {
      ...state,
      launches: { ...state.launches, [key]: { ...launch, job_ids: [] } },
    }
  }

  function set_launch(set: CaseSet, launch: Launch) {
    apply({
      ...state,
      launches: { ...state.launches, [case_set_key(set)]: launch },
    })
  }

  return {
    subscribe,
    watch(sets) {
      for (const [key, { running }] of watched) {
        if (!running) watched.delete(key)
      }
      for (const set of sets) {
        watched.set(case_set_key(set), { set, running: is_running(set) })
      }
    },
    async start(set, run_config_ids) {
      if (is_running(set)) return
      watched.set(case_set_key(set), { set, running: true })
      const launch: Launch = {
        started_at: Date.now(),
        requesting: true,
        run_config_ids,
        job_ids: [],
        unlisted_job_ids: [],
        refusals: [],
      }
      set_launch(set, launch)

      const results = await Promise.all(
        run_config_ids.map((id) => request_job(set, id)),
      )
      const started = results.flatMap((result) =>
        "job_id" in result ? [result] : [],
      )
      if (
        started.length === 0 &&
        jobs_since(set, state.jobs, launch).length === 0
      ) {
        // Nothing ran, so there's nothing to report as finished.
        watched.set(case_set_key(set), { set, running: false })
      }
      const listed = new Set(state.jobs.map((job) => job.id))
      const job_ids = started.map(({ job_id }) => job_id)
      set_launch(set, {
        ...launch,
        requesting: false,
        run_config_ids: started.map(({ run_config_id }) => run_config_id),
        job_ids,
        unlisted_job_ids: job_ids.filter((id) => !listed.has(id)),
        refusals: results.flatMap((result) =>
          "message" in result ? [result] : [],
        ),
      })
    },
  }
}

async function request_job(
  set: CaseSet,
  run_config_id: string,
): Promise<{ run_config_id: string; job_id: string } | Refusal> {
  const { project_id, task_id, eval_id, eval_config_id, split } = set
  try {
    const { job_id } = await run_eval_job({
      project_id,
      task_id,
      eval_id,
      eval_config_id,
      run_config_id,
      split,
      judge: true,
    })
    return { run_config_id, job_id }
  } catch (e) {
    return { run_config_id, message: server_message(e) ?? "Unknown error." }
  }
}

function without_unlisted(
  launches: Record<string, Launch>,
  is_settled: (job_id: string) => boolean,
): Record<string, Launch> {
  return Object.fromEntries(
    Object.entries(launches).map(([key, launch]) => [
      key,
      {
        ...launch,
        unlisted_job_ids: launch.unlisted_job_ids.filter(
          (id) => !is_settled(id),
        ),
      },
    ]),
  )
}

async function is_lost(job_id: string): Promise<boolean> {
  try {
    return !(await job_exists(job_id))
  } catch {
    // Unknown while the server can't be reached. The job list changes when it's
    // back, which asks again.
    return false
  }
}
