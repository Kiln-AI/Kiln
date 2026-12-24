import type { JobRecord } from "$lib/stores/jobs_api"
import type {
  ChangedCase,
  ChangedCaseCounts,
  EvalRunWithTrace,
} from "$lib/types"

/** A set of 12 cases that both ran in full: 6 got better and 1 got worse. */
export function case_counts(
  split: ChangedCaseCounts["split"],
  overrides: Partial<ChangedCaseCounts> = {},
): ChangedCaseCounts {
  return {
    split,
    dataset_size: 12,
    n_baseline: 12,
    n_candidate: 12,
    n_baseline_to_run: 0,
    n_candidate_to_run: 0,
    n_paired: 12,
    n_better: 6,
    n_worse: 1,
    baseline: { value: 2 / 12, low: null, high: null, n: 12 },
    candidate: { value: 7 / 12, low: null, high: null, n: 12 },
    ...overrides,
  }
}

const NOTHING_PAIRED = {
  n_paired: 0,
  n_better: 0,
  n_worse: 0,
  baseline: null,
  candidate: null,
}
export const NEITHER_RAN: Partial<ChangedCaseCounts> = {
  ...NOTHING_PAIRED,
  n_baseline: 0,
  n_candidate: 0,
  n_baseline_to_run: 12,
  n_candidate_to_run: 12,
}
export const NONE_SCORED_ON_BOTH: Partial<ChangedCaseCounts> = {
  ...NOTHING_PAIRED,
  n_candidate: 0,
}
export const NO_CASES: Partial<ChangedCaseCounts> = {
  ...NOTHING_PAIRED,
  dataset_size: 0,
  n_baseline: 0,
  n_candidate: 0,
}
export const NOTHING_CHANGED: Partial<ChangedCaseCounts> = {
  n_better: 0,
  n_worse: 0,
}

export function changed_case(
  id: string,
  overrides: Partial<ChangedCase> = {},
): ChangedCase {
  return {
    item_source: "eval_input",
    item_id: id,
    input: `Input ${id}`,
    baseline_score: 0,
    candidate_score: 1,
    direction: "better",
    snippet: `Reasoning ${id}`,
    snippet_source: "judge_reasoning",
    baseline_eval_run_id: `${id}_base`,
    candidate_eval_run_id: `${id}_new`,
    ...overrides,
  }
}

/** A job for eval "tone" on the train set, for run config "base". */
export function eval_job(
  id: string,
  overrides: Partial<JobRecord> & { eval_params?: object } = {},
): JobRecord {
  const { eval_params, ...record } = overrides
  return {
    id,
    type: "eval",
    status: "running",
    created_at: "2026-01-01T10:00:00Z",
    updated_at: "2026-01-01T10:01:00Z",
    progress: { total: 12, success: 0, error: 0 },
    params: {
      project_id: "p",
      task_id: "t",
      eval_id: "tone",
      eval_config_id: "judge_tone",
      run_config_id: "base",
      split: "train",
      judge: true,
      ...eval_params,
    },
    ...record,
  } as JobRecord
}

export function eval_run_result(
  overrides: Partial<Omit<EvalRunWithTrace, "eval_run">> & {
    eval_run?: Partial<EvalRunWithTrace["eval_run"]>
  } = {},
): EvalRunWithTrace {
  const { eval_run, ...result } = overrides
  return {
    input: "Where is my parcel?",
    output: "On its way.",
    task_run_trace: JSON.stringify([
      { role: "user", content: "Where is my parcel?" },
      { role: "assistant", content: "On its way." },
    ]),
    has_judge_trace: false,
    subject_evidence_withheld: false,
    ...result,
    eval_run: {
      scored_run_id: "run",
      intermediate_outputs: { reasoning: "It gives no date." },
      ...eval_run,
    },
  } as EvalRunWithTrace
}
