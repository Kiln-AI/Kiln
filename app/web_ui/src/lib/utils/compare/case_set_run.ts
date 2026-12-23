import type { ChangedCaseCounts } from "$lib/types"
import { eval_job_params, type JobRecord } from "$lib/stores/jobs_api"
import { is_active, is_terminal } from "$lib/stores/job_status"
import type { EvalSplitName } from "$lib/utils/eval_splits"
import { plural } from "$lib/utils/plural"

/** One set of an eval, for the two run configs being compared. */
export type CaseSet = {
  project_id: string
  task_id: string
  eval_id: string
  eval_config_id: string
  baseline_id: string
  candidate_id: string
  split: EvalSplitName
}

/** What this page did to run a set, until the set stops running. */
export type Launch = {
  /** Compared with when jobs were created, on the same computer's clock. */
  started_at: number
  /** Its jobs are still being asked for. */
  requesting: boolean
  /** The run configs it runs on. */
  run_config_ids: string[]
  job_ids: string[]
  /** Those of `job_ids` that haven't shown up in the job list yet. */
  unlisted_job_ids: string[]
  /** Kept until the next launch. */
  refusals: Refusal[]
}

/** Why the server didn't start a run config's job. */
export type Refusal = { run_config_id: string; message: string }

export type CaseSetRun = {
  status: "idle" | "running" | "paused"
  n_done: number
  n_cases: number
  paused_job_ids: string[]
  /**
   * What went wrong on each run config. Once idle, only for those with cases
   * left to run.
   */
  errors: RunConfigErrors[]
}

/** What went wrong with one run config's job. */
export type RunConfigErrors = {
  run_config_id: string
  job_id: string
  /** Cases that failed. */
  n_cases: number
  /** Why the whole job stopped, if it did. */
  failure: string | null
}

export function case_set_key(set: CaseSet): string {
  return [
    set.eval_id,
    set.eval_config_id,
    set.baseline_id,
    set.candidate_id,
    set.split,
  ].join("::")
}

/** Whether a job scores the whole set for either of its run configs. */
function is_job_of(job: JobRecord, set: CaseSet): boolean {
  const params = eval_job_params(job)
  return (
    params !== null &&
    params.judge !== false &&
    !params.item_ids &&
    params.project_id === set.project_id &&
    params.task_id === set.task_id &&
    params.eval_id === set.eval_id &&
    params.eval_config_id === set.eval_config_id &&
    params.split === set.split &&
    [set.baseline_id, set.candidate_id].includes(params.run_config_id)
  )
}

const time = (value: string | null | undefined) =>
  new Date(value ?? 0).getTime()

export function is_set_running(
  set: CaseSet,
  jobs: JobRecord[],
  launch: Launch | undefined,
): boolean {
  return (
    (!!launch && is_starting(launch)) ||
    jobs.some((job) => is_active(job.status) && is_job_of(job, set))
  )
}

/** Whether some of its jobs can't be in the job list yet. */
function is_starting(launch: Launch): boolean {
  return launch.requesting || launch.unlisted_job_ids.length > 0
}

/**
 * The set's jobs that were created after a launch. Also has those whose request
 * failed in the browser after the server had accepted it.
 */
export function jobs_since(
  set: CaseSet,
  jobs: JobRecord[],
  launch: Launch,
): JobRecord[] {
  return jobs.filter(
    (job) => is_job_of(job, set) && time(job.created_at) > launch.started_at,
  )
}

/**
 * How a set's run is going, or how the last one went. Finds its jobs by what
 * they run, so it doesn't matter who started them.
 */
export function case_set_run(
  set: CaseSet,
  jobs: JobRecord[],
  launch: Launch | undefined,
  counts: ChangedCaseCounts,
): CaseSetRun {
  const own = jobs
    .filter((job) => is_job_of(job, set))
    .sort((a, b) => time(b.created_at) - time(a.created_at))
  const jobs_of = (run_config_id: string) =>
    own.filter((job) => job_run_config_id(job) === run_config_id)
  if (!is_set_running(set, jobs, launch)) {
    return last_run(jobs_of, set, counts)
  }

  const starting = launch && is_starting(launch) ? launch : null
  const active = own.filter((job) => is_active(job.status))
  // A run config's job can finish first, and run again for another comparison.
  const current = [set.baseline_id, set.candidate_id].flatMap(
    (id) =>
      jobs_of(id).find((job) => is_active(job.status)) ??
      jobs_of(id).find(
        (job) =>
          is_terminal(job.status) &&
          (launch?.job_ids.includes(job.id) || ran_alongside(job, active)),
      ) ??
      [],
  )
  const has_job = new Set(current.map(job_run_config_id))
  const n_without_job = (starting?.run_config_ids ?? []).filter(
    (id) => !has_job.has(id),
  ).length
  const going = current.filter((job) => is_active(job.status))
  const paused = going.filter((job) => job.status === "paused")
  return {
    status: !starting && paused.length === going.length ? "paused" : "running",
    n_done: sum(current, n_processed),
    n_cases:
      sum(current, (job) => job.progress?.total ?? counts.dataset_size) +
      n_without_job * counts.dataset_size,
    paused_job_ids: paused.map((job) => job.id),
    errors: job_errors(current),
  }
}

function job_run_config_id(job: JobRecord): string | undefined {
  return eval_job_params(job)?.run_config_id
}

/** The other run config's job, when it finished first. */
function ran_alongside(job: JobRecord, active: JobRecord[]): boolean {
  return active.some((other) => time(job.ended_at) > time(other.created_at))
}

function last_run(
  jobs_of: (run_config_id: string) => JobRecord[],
  set: CaseSet,
  counts: ChangedCaseCounts,
): CaseSetRun {
  const latest = [
    { id: set.baseline_id, n_to_run: counts.n_baseline_to_run },
    { id: set.candidate_id, n_to_run: counts.n_candidate_to_run },
  ].flatMap(({ id, n_to_run }) => (n_to_run > 0 ? jobs_of(id).slice(0, 1) : []))
  return {
    status: "idle",
    n_done: 0,
    n_cases: 0,
    paused_job_ids: [],
    errors: job_errors(latest),
  }
}

function n_processed(job: JobRecord): number {
  return (job.progress?.success ?? 0) + (job.progress?.error ?? 0)
}

function job_errors(jobs: JobRecord[]): RunConfigErrors[] {
  return jobs
    .map((job) => ({
      run_config_id: job_run_config_id(job) ?? "",
      job_id: job.id,
      n_cases: job.progress?.error ?? 0,
      failure:
        job.status === "failed" ? job.error?.error || "Unknown error." : null,
    }))
    .filter(({ n_cases, failure }) => n_cases > 0 || failure !== null)
}

function sum<T>(items: T[], value: (item: T) => number): number {
  return items.reduce((total, item) => total + value(item), 0)
}

function n_failed(errors: RunConfigErrors[]): number {
  return sum(errors, ({ n_cases }) => n_cases)
}

/** Each reason once, for whole jobs that stopped. */
function failures(errors: RunConfigErrors[]): string[] {
  return [...new Set(errors.flatMap(({ failure }) => failure ?? []))]
}

/** What went wrong with a set's run, one sentence or two for each problem. */
export function run_problems(errors: RunConfigErrors[]): string[] {
  const n = n_failed(errors)
  return [
    ...(n > 0 ? [`${plural(n, "case")} failed to run.`] : []),
    ...failures(errors).map((failure) => `The run stopped. ${failure}`),
  ]
}

/**
 * Why a run left a set with nothing to compare. `case_error` is why one of its
 * cases failed, once that's known.
 */
export function failed_run_text(
  errors: RunConfigErrors[],
  case_error: string | null,
  dataset_size: number,
  name_of: (run_config_id: string) => string,
): string {
  const [failure] = failures(errors)
  if (failure) return failure
  if (case_error) return case_error
  if (errors.some(({ n_cases }) => n_cases < dataset_size)) {
    return `${plural(n_failed(errors), "case")} failed to run.`
  }
  const names = errors.map((error) => name_of(error.run_config_id))
  const cases = dataset_size === 1 ? "Its 1 case" : `All ${dataset_size} cases`
  return `${cases} failed on ${names.join(" and ")}.`
}

/**
 * The refusals that still matter: of run configs with cases left to run, and
 * with no later job on the set.
 */
export function open_refusals(
  set: CaseSet,
  jobs: JobRecord[],
  launch: Launch | undefined,
  ids_to_run: string[],
): Refusal[] {
  if (!launch) return []
  const ran_since = jobs_since(set, jobs, launch).map(job_run_config_id)
  return launch.refusals.filter(
    ({ run_config_id }) =>
      ids_to_run.includes(run_config_id) && !ran_since.includes(run_config_id),
  )
}

/** Why the server didn't start some run configs' jobs. */
export function refusal_texts(
  refusals: Refusal[],
  name_of: (run_config_id: string) => string,
): string[] {
  const names_by_message = new Map<string, string[]>()
  for (const { run_config_id, message } of refusals) {
    names_by_message.set(message, [
      ...(names_by_message.get(message) ?? []),
      name_of(run_config_id),
    ])
  }
  return [...names_by_message].map(
    ([message, names]) => `Could not run ${names.join(" and ")}. ${message}`,
  )
}
