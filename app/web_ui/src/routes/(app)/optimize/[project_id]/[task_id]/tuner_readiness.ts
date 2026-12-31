import type { Eval, Spec, Task, TaskRunConfig } from "$lib/types"
import type { EvalJudgesTarget } from "$lib/utils/link_builder"

export type EvalStep =
  | "ready"
  | "no_active_eval"
  | "no_judge" // none of the active evals has a default judge
  | "unknown" // the evals didn't load

export type TunerReadiness = {
  /** The run config the tuner starts from: the default, else the newest. */
  start_from: { name: string; is_default: boolean } | null
} & EvalReadiness

type EvalReadiness =
  | { evals: Exclude<EvalStep, "no_judge">; needs_judge: null }
  /** `needs_judge` is the first eval the tuner would use. */
  | { evals: "no_judge"; needs_judge: EvalJudgesTarget }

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
    ...(evals && specs
      ? eval_readiness(evals, specs)
      : { evals: "unknown", needs_judge: null }),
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

function eval_readiness(evals: Eval[], specs: Spec[]): EvalReadiness {
  const spec_by_eval = new Map(specs.map((spec) => [spec.eval_id, spec]))
  const active = evals.filter(({ id }) => {
    const status = spec_by_eval.get(id ?? null)?.status
    return status === undefined || status === "active"
  })
  const [first] = active
  if (!first) {
    return { evals: "no_active_eval", needs_judge: null }
  }
  if (active.some(({ current_config_id }) => current_config_id)) {
    return { evals: "ready", needs_judge: null }
  }
  return {
    evals: "no_judge",
    needs_judge: {
      eval_id: String(first.id),
      spec_id: spec_by_eval.get(first.id ?? null)?.id ?? null,
      template: first.template,
    },
  }
}
