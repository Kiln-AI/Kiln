// PostHog analytics for the eval builder. Every event carries enums, counts,
// ids, booleans and size buckets only: no scenario text, drop details, error
// messages, eval descriptions or model output.
import posthog from "posthog-js"
import type { TraceClaims } from "./claim_evidence"
import { drops_action, stops_after_grounding } from "./grounding_flow"

// ── The pipeline streams' frames (eval_builder_models.py) ─────────────────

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
    }

// ── Event names and props ─────────────────────────────────────────────────

export type BuilderStepName =
  | "describe"
  | "clarify"
  | "refine"
  | "generate"
  | "review"
  | "save"
  | "done"

export type FailureRole = PipelineRole | "grounding" | "other"
export type InputSizeBucket = "<32k" | "32-128k" | "128-512k" | ">512k"
// The drops screen the user is shown: none, Continue leading with Refine Plan
// beside it, Refine Plan leading, or Refine Plan only.
export type RefineShown =
  | "none"
  | "continue_first"
  | "refine_first"
  | "refine_only"
export type DriveOutcome = "completed" | "aborted" | "failed"
export type DropsChoice = "refine_plan" | "continue" | "back_to_plan"
export type DropsScreen = "grounding_stop" | "review_start"
export type StopChoice = "rerun_batch" | "continue_with_n"

// Time from a screen appearing to the user acting on it, without the time the
// tab was hidden; hidden_ms is that hidden time.
export type WaitTiming = { wait_ms: number; hidden_ms: number }

export type DriveModels = {
  agent_model_id: string | null
  agent_provider: string | null
  su_model_id: string | null
  su_provider: string | null
  judge_model_id: string | null
  judge_provider: string | null
}

type ClaimsBuildProps = {
  duration_ms: number
  num_selected: number
  num_errored: number
  num_no_verdict: number
}

type CalibrationProps = { is_multi_turn: boolean }

export type EbEventProps = {
  eval_v2_builder_opened: { is_multi_turn: boolean }
  eval_v2_step_entered: {
    step: BuilderStepName
    is_multi_turn: boolean
    prev_step: BuilderStepName | null
    // Time spent on prev_step, visible only.
    prev_step_ms: number | null
    prev_step_hidden_ms: number | null
  }
  eval_v2_refine_stray_edits_dropped: { fields: string[] }
  eval_v2_plan_generated: {
    is_multi_turn: boolean
    num_items: number
    duration_ms: number
  }
  eval_v2_judge_author_failure: {
    reason: "timeout" | "request_failed" | "invalid_authored_prompt"
  }
  eval_v2_judge_prompt_sanitized: { site: "author" | "calibration_refine" }
  eval_v2_su_cases_reused: { num_cases: number; grounded?: boolean }
  eval_v2_minted_inputs_reused: { num_inputs: number }
  eval_v2_grounding_failed: {
    status?: number
    code?: string
    error_type?: string | null
  }
  eval_v2_grounding_finished: {
    num_cases: number
    num_grounded: number
    num_dropped: number
    duration_ms: number
  }
  eval_v2_grounding_dropped: {
    num_cases: number
    num_dropped: number
    reasons: Record<string, number>
    refine_shown: RefineShown
  }
  eval_v2_drops_action: {
    choice: DropsChoice
    screen: DropsScreen
    num_dropped: number
    num_cases: number
  } & WaitTiming
  eval_v2_drive_top_off: { num_missing: number }
  eval_v2_drive_started: {
    drive_id: string
    multi_turn: boolean
    num_cases: number
    is_top_off: boolean
    turns: number | null
    drive_concurrency: number | null
    review_concurrency: number | null
  } & DriveModels
  eval_v2_pipeline_case_failed: {
    drive_id: string
    stage: PipelineStage
    code: string
    error_type: string | null
    role: FailureRole
    http_status: number | null
    finish_reason: string | null
    input_size_bucket: InputSizeBucket | null
  }
  eval_v2_pipeline_batch_failed: { drive_id: string; code: string }
  eval_v2_pipeline_batch_aborted: { drive_id: string; stage: PipelineStage }
  eval_v2_drive_finished: {
    drive_id: string
    multi_turn: boolean
    outcome: DriveOutcome
    // Whether batch_started arrived: false when the request failed first.
    started: boolean
    user_cancelled: boolean
    num_planned: number
    num_succeeded: number
    num_case_failed: number
    num_failed_by_stage: Partial<Record<PipelineStage, number>>
    num_failed_by_role: Partial<Record<FailureRole, number>>
    duration_ms: number
    total_turns: number | null
    timing: Partial<Record<PipelineRole, RoleTiming>> | null
  }
  eval_v2_stop_action: {
    drive_id: string | null
    choice: StopChoice
    num_succeeded: number
    num_planned: number
  } & WaitTiming
  eval_v2_claims_build_completed: ClaimsBuildProps
  eval_v2_judge_calibration_converged: CalibrationProps & { rounds: number }
  eval_v2_judge_calibration_feedback_declined: CalibrationProps & {
    round: number
    num_changes: number
  }
  eval_v2_judge_calibration_round_started: CalibrationProps & {
    round: number
    num_disagreements: number
  }
  eval_v2_judge_calibration_round_completed: CalibrationProps & {
    round: number
    num_flips: number
    num_judged: number
    num_failed: number
  }
  eval_v2_judge_calibration_refine_failed: CalibrationProps & {
    round: number
    reason: string
  }
  eval_v2_judge_calibration_opted_out: CalibrationProps & {
    rounds: number
    num_disagreements: number
    refine_error_shown: boolean
  }
  eval_v2_save_success: {
    is_multi_turn: boolean
    num_cases: number
    duration_ms: number
  }
  eval_v2_save_error: { is_multi_turn: boolean; error_code?: number }
  eval_v2_create_manually_clicked: Record<string, never>
}

export type EbEventName = keyof EbEventProps

export type CaptureFn = (event: string, props: Record<string, unknown>) => void

// Captures eval builder events, each stamped with the builder session it
// belongs to, so re-runs and tabs can be told apart.
export class EbAnalytics {
  readonly session_id: string

  constructor(
    private readonly send: CaptureFn = (event, props) =>
      posthog.capture(event, props),
    new_id: () => string = random_id,
  ) {
    this.session_id = new_id()
  }

  // Never throws: analytics must not stop the button or flow that sends it.
  capture<E extends EbEventName>(event: E, props: EbEventProps[E]): void {
    try {
      this.send(event, { ...props, builder_session_id: this.session_id })
    } catch (e) {
      console.error(`Couldn't send ${event}`, e)
    }
  }
}

export function random_id(): string {
  return crypto.randomUUID()
}

// ── Helpers ────────────────────────────────────────────────────────────────

const KB = 1024

export function input_size_bucket(
  chars: number | null | undefined,
): InputSizeBucket | null {
  if (chars === null || chars === undefined) return null
  if (chars < 32 * KB) return "<32k"
  if (chars < 128 * KB) return "32-128k"
  if (chars < 512 * KB) return "128-512k"
  return ">512k"
}

export function failure_role(
  role: PipelineRole | null | undefined,
): FailureRole {
  return role ?? "other"
}

// How many drops had each reason, "unknown" for a drop without one.
export function drop_reason_counts(
  drops: { drop_reason?: string | null }[],
): Record<string, number> {
  const counts: Record<string, number> = {}
  for (const drop of drops) {
    const reason = drop.drop_reason || "unknown"
    counts[reason] = (counts[reason] ?? 0) + 1
  }
  return counts
}

// Which drops screen grounding leads to, by the rules the screens follow:
// a grounding that stops the build shows Refine Plan only.
export function refine_shown(
  grounded: number,
  dropped: number,
  planned: number,
): RefineShown {
  if (dropped === 0) return "none"
  if (stops_after_grounding(grounded, dropped, planned)) return "refine_only"
  return drops_action(dropped, planned)
}

// ── Visible time ──────────────────────────────────────────────────────────

export type ClockMark = { at_ms: number; hidden_ms: number }

// Tracks how long the tab has been hidden, so a wait can leave out time the
// user was away.
export class VisibilityClock {
  private hidden_total_ms = 0
  private hidden_since_ms: number | null = null

  constructor(
    private readonly now: () => number = Date.now,
    private readonly is_hidden: () => boolean = () =>
      typeof document !== "undefined" && document.visibilityState === "hidden",
  ) {}

  // Starts listening for visibility changes; returns the teardown.
  attach(target: Document): () => void {
    this.on_visibility_change()
    const listener = () => this.on_visibility_change()
    target.addEventListener("visibilitychange", listener)
    return () => target.removeEventListener("visibilitychange", listener)
  }

  on_visibility_change(): void {
    const hidden = this.is_hidden()
    if (hidden && this.hidden_since_ms === null) {
      this.hidden_since_ms = this.now()
    } else if (!hidden && this.hidden_since_ms !== null) {
      this.hidden_total_ms += this.now() - this.hidden_since_ms
      this.hidden_since_ms = null
    }
  }

  private hidden_ms(): number {
    const ongoing =
      this.hidden_since_ms === null ? 0 : this.now() - this.hidden_since_ms
    return this.hidden_total_ms + ongoing
  }

  mark(): ClockMark {
    return { at_ms: this.now(), hidden_ms: this.hidden_ms() }
  }

  since(mark: ClockMark): WaitTiming {
    const hidden_ms = this.hidden_ms() - mark.hidden_ms
    const elapsed = this.now() - mark.at_ms
    return { wait_ms: Math.max(0, elapsed - hidden_ms), hidden_ms }
  }
}

// ── Drive tracking ────────────────────────────────────────────────────────

export type DriveSetup = {
  multi_turn: boolean
  num_cases: number
  num_planned: number
  is_top_off: boolean
  turns: number | null
  models: DriveModels
}

// One drive's analytics: started when the server's batch_started frame
// arrives, a case_failed event per failed case, and one drive_finished.
export class DriveTracker {
  readonly drive_id: string
  private readonly started_at_ms: number
  private started = false
  private finished = false
  private num_judged = 0
  private batch_failed = false
  private batch_aborted = false
  private batch_completed = false
  private readonly failed_by_stage: Partial<Record<PipelineStage, number>> = {}
  private readonly failed_by_role: Partial<Record<FailureRole, number>> = {}
  private num_case_failed = 0
  private total_turns: number | null = null
  private timing: Partial<Record<PipelineRole, RoleTiming>> | null = null

  constructor(
    private readonly analytics: EbAnalytics,
    private readonly setup: DriveSetup,
    private readonly now: () => number = Date.now,
    new_id: () => string = random_id,
  ) {
    this.drive_id = new_id()
    this.started_at_ms = now()
  }

  on_frame(frame: PipelineFrame): void {
    switch (frame.type) {
      case "batch_started":
        this.started = true
        this.analytics.capture("eval_v2_drive_started", {
          drive_id: this.drive_id,
          multi_turn: this.setup.multi_turn,
          num_cases: this.setup.num_cases,
          is_top_off: this.setup.is_top_off,
          turns: this.setup.turns,
          drive_concurrency: frame.drive_concurrency ?? null,
          review_concurrency: frame.review_concurrency ?? null,
          ...this.setup.models,
        })
        return
      case "case_judged":
        this.num_judged += 1
        return
      case "case_failed": {
        const role = failure_role(frame.role)
        this.num_case_failed += 1
        this.failed_by_stage[frame.stage] =
          (this.failed_by_stage[frame.stage] ?? 0) + 1
        this.failed_by_role[role] = (this.failed_by_role[role] ?? 0) + 1
        this.analytics.capture("eval_v2_pipeline_case_failed", {
          drive_id: this.drive_id,
          stage: frame.stage,
          code: frame.code,
          error_type: frame.error_type ?? null,
          role,
          http_status: frame.http_status ?? null,
          finish_reason: frame.finish_reason ?? null,
          input_size_bucket: input_size_bucket(frame.input_chars),
        })
        return
      }
      case "batch_failed":
        this.batch_failed = true
        this.analytics.capture("eval_v2_pipeline_batch_failed", {
          drive_id: this.drive_id,
          code: frame.code,
        })
        return
      case "batch_aborted":
        this.batch_aborted = true
        this.analytics.capture("eval_v2_pipeline_batch_aborted", {
          drive_id: this.drive_id,
          stage: frame.stage,
        })
        return
      case "batch_completed":
        this.batch_completed = true
        this.total_turns = frame.total_turns ?? null
        this.timing = frame.timing ?? null
        return
    }
  }

  // Sends drive_finished, once. `errored` is a failure outside the stream's
  // frames (a rejected request, a broken stream); `user_cancelled` is Back or
  // leaving the page.
  finish({
    errored,
    user_cancelled,
  }: {
    errored: boolean
    user_cancelled: boolean
  }): void {
    if (this.finished) return
    this.finished = true
    this.analytics.capture("eval_v2_drive_finished", {
      drive_id: this.drive_id,
      multi_turn: this.setup.multi_turn,
      outcome: this.outcome(errored, user_cancelled),
      started: this.started,
      user_cancelled,
      num_planned: this.setup.num_planned,
      num_succeeded: this.num_judged,
      num_case_failed: this.num_case_failed,
      num_failed_by_stage: { ...this.failed_by_stage },
      num_failed_by_role: { ...this.failed_by_role },
      duration_ms: Math.max(0, this.now() - this.started_at_ms),
      total_turns: this.total_turns,
      timing: this.timing,
    })
  }

  private outcome(errored: boolean, user_cancelled: boolean): DriveOutcome {
    if (this.batch_failed || errored) return "failed"
    if (this.batch_aborted || user_cancelled) return "aborted"
    return this.batch_completed ? "completed" : "failed"
  }
}
