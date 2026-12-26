import type { Eval, Spec, Task, TaskRunConfig } from "$lib/types"

export type EvalStep =
  | "ready"
  | "no_active_eval"
  | "no_judge" // none of the active evals has a default judge
  | "unknown" // the evals didn't load

export type TunerReadiness = {
  /** The run config the tuner starts from: the default, else the newest. */
  start_from: { name: string; is_default: boolean } | null
  evals: EvalStep
}

/**
 * What Harness Tuner finds when it starts on this task. `evals` and `specs` are
 * null when they didn't load.
 *
 * Harness Tuner decides with its own `choose_baseline_rc` and `measurable_evals`
 * (`setup.py`). A rule that changes there must change here.
 */
export function tuner_readiness(
  task: Task,
  run_configs: TaskRunConfig[],
  evals: Eval[] | null,
  specs: Spec[] | null,
): TunerReadiness {
  return {
    start_from: start_from(task, run_configs),
    evals: evals && specs ? eval_step(evals, specs) : "unknown",
  }
}

function start_from(
  task: Task,
  run_configs: TaskRunConfig[],
): TunerReadiness["start_from"] {
  const default_id = task.default_run_config_id
  const default_config = default_id
    ? run_configs.find(({ id }) => id === default_id)
    : undefined
  if (default_config) {
    return { name: default_config.name, is_default: true }
  }
  const [newest] = [...run_configs].sort(newest_first)
  return newest ? { name: newest.name, is_default: false } : null
}

function newest_first(a: TaskRunConfig, b: TaskRunConfig): number {
  return created_ms(b) - created_ms(a) || ((a.id ?? "") < (b.id ?? "") ? 1 : -1)
}

// The dates have their writers' UTC offsets, so their text doesn't sort by time.
function created_ms({ created_at }: TaskRunConfig): number {
  return created_at ? Date.parse(created_at) : 0
}

function eval_step(evals: Eval[], specs: Spec[]): EvalStep {
  const status_by_eval = new Map(
    specs.map(({ eval_id, status }) => [eval_id, status]),
  )
  const active = evals.filter(({ id }) => {
    const status = status_by_eval.get(id ?? null)
    return status === undefined || status === "active"
  })
  if (active.length === 0) {
    return "no_active_eval"
  }
  return active.some(({ current_config_id }) => current_config_id)
    ? "ready"
    : "no_judge"
}
