// The review-pipeline streams' frames (eval_builder_models.py), as the
// builder reads them off multi_turn_pipeline, single_turn_pipeline and
// judge_traces.
import type { TraceClaims } from "./claim_evidence"

export type PipelineStage = "drive" | "run" | "judge"
export type PipelineRole = "agent" | "synthetic_user" | "judge"

export type RoleTiming = {
  calls: number
  total_ms: number
  p50_ms: number
  p95_ms: number
}

// Events on the merged review-pipeline streams (multi_turn_pipeline,
// single_turn_pipeline and judge_traces), discriminated by `type`. Optional
// fields are ones a stream may leave out (judge_traces drives nothing).
export type PipelineFrame =
  | {
      type: "batch_started"
      batch_tag: string
      total_cases: number
      drive_concurrency?: number | null
      review_concurrency?: number | null
    }
  | {
      type: "turn_completed"
      case_index: number
      turns_completed: number
      total_turns: number
    }
  | { type: "case_driven"; case_index: number; leaf_run_id: string }
  | {
      type: "case_judged"
      case_index: number
      leaf_run_id: string
      raw_input: string
      raw_output: string
      judge_score: TraceClaims["judge_score"]
      judge_reasoning: string
      total_cost: number
      // The structured conversation behind raw_output, on either arm; the
      // trace modal renders it in the chat UI.
      trace?: TraceClaims["trace"]
    }
  | {
      type: "case_failed"
      case_index: number
      stage: PipelineStage
      code: string
      message: string
      // Exception class name behind a provider or unexpected failure. Null on
      // deterministic failures the code already names.
      error_type?: string | null
      // Whose model call failed. Null when the failure wasn't a model call.
      role?: PipelineRole | null
      http_status?: number | null
      // "length" means the model's output was cut off at the token limit.
      finish_reason?: string | null
      // Size of what the failing call was given.
      input_chars?: number | null
    }
  | {
      type: "batch_completed"
      judged: number
      failed: number
      batch_tag: string
      total_cost: number
      timing?: Partial<Record<PipelineRole, RoleTiming>>
      total_turns?: number
    }
  | { type: "batch_failed"; code: string; message: string }
  | {
      type: "batch_aborted"
      error: string
      stage: PipelineStage
      error_type?: string | null
      http_status?: number | null
      timing?: Partial<Record<PipelineRole, RoleTiming>>
      total_turns?: number
    }
