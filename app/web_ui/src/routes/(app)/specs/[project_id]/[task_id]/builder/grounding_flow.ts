// Grounding a build's planned cases in its OpenEnv server: the request the
// ground_cases stream takes, the frames it sends back, how they fold into the
// grounded cases and the drops the builder shows, and how a single-turn build
// runs grounded cases as its inputs.

import type { components } from "$lib/api_schema"
import type { ModelChoice } from "$lib/eval/default_judge"
import type { OpenEnvReset } from "$lib/types"
import { KilnError } from "$lib/utils/error_handlers"
import { sse_data_payloads } from "$lib/utils/sse"
import { is_unchecked_drop, type GroundingDrop } from "./batch_plan_guidance"
import type {
  CachedGroundedCases,
  SyntheticUserCaseWire,
} from "./builder_draft"

export type { GroundingDrop } from "./batch_plan_guidance"

export type GroundCaseApi = components["schemas"]["GroundCaseApi"]
export type GroundCasesRequest = components["schemas"]["GroundCasesRequest"]

// The ground_cases stream's frames (eval_builder_models.py). One frame per
// finished case, in finishing order, between grounding_started and
// grounding_finished; grounding_failed ends the stream in place of the last.
export type GroundingFrame =
  | { type: "grounding_started"; total: number }
  | {
      type: "case_grounded"
      case_index: number
      scenario_index: number
      status: "grounded"
      openenv_reset: OpenEnvReset
      // Multi-turn: the filled-in simulated user. Null on single-turn.
      seed_prompt: string | null
      synthetic_user_info: string | null
      // Single-turn: the task input the grounding agent wrote. Null on
      // multi-turn.
      input: string | null
      judge_guidance: string
    }
  | {
      type: "case_dropped"
      case_index: number
      scenario_index: number
      drop_reason: string
      drop_detail: string
    }
  | {
      type: "grounding_finished"
      grounded: number
      dropped: number
      usage_complete: boolean
    }
  | {
      type: "grounding_failed"
      code: "openenv_unreachable" | "grounding_error" | "internal_error"
      message: string
      // Class name of the exception behind the failure.
      error_type?: string | null
    }

// The grounding step failed on an error that wasn't a case's fault.
export class GroundingFailedError extends KilnError {
  readonly error_type: string | null

  constructor(message: string, code: string, error_type: string | null) {
    super(message, null, code)
    this.error_type = error_type
  }
}

export type GroundingProgress = {
  total: number
  checked: number
  dropped: number
  // The dropped cases Kiln couldn't finish checking (see is_unchecked_drop).
  unchecked: number
}

export type GroundingOutcome = {
  // The cases that fit, in request order, each with its filled-in simulated
  // user, the episode it runs in and its judge guidance.
  grounded: SyntheticUserCaseWire[]
  // The cases that didn't, in request order.
  drops: GroundingDrop[]
}

// The plan row each case was generated from. kiln_server's salvage can drop
// cases, so a case's position need not be its plan row; scenario_index is.
function plan_row(case_wire: SyntheticUserCaseWire, position: number): number {
  return case_wire.scenario_index ?? position
}

// A single-turn build's cases before grounding: one per plan row, with no
// drafted message. The grounding agent writes each input from the row.
export function plan_row_cases(
  plan_prompts: string[],
): SyntheticUserCaseWire[] {
  return plan_prompts.map((_, i) => ({
    seed_prompt: "",
    synthetic_user_info: "",
    scenario_index: i,
  }))
}

// The request's cases: each case with the plan text it came from, which the
// grounding agent reads as the scenario to keep testing. A single-turn case
// sends only that: the grounding agent writes its input.
export function grounding_request_cases(
  cases: SyntheticUserCaseWire[],
  plan_prompts: string[],
  single_turn: boolean = false,
): GroundCaseApi[] {
  return cases.map((c, i) => {
    const row = plan_row(c, i)
    if (single_turn) {
      return { scenario_index: row, scenario: plan_prompts[row]?.trim() ?? "" }
    }
    return {
      scenario_index: row,
      // The route requires a scenario. A case whose row is missing from the
      // plan can't happen with a plan the cases were generated from, and the
      // seed message is the closest stand-in if it ever does.
      scenario: plan_prompts[row]?.trim() || c.seed_prompt,
      seed_prompt: c.seed_prompt,
      synthetic_user_info: c.synthetic_user_info,
    }
  })
}

// The model the grounding agent runs on (Generation Settings' Test Case
// Model), at its thinking level (null runs it at the model's default).
export type GroundingModel = ModelChoice & { thinking_level?: string | null }

// The ground_cases request body. A blank Data Guide is sent as null, so the
// grounding agent reads no guide rather than an empty one; so is a blank
// example input.
export function ground_cases_request(args: {
  target_run_config_id: string
  grounding_model: GroundingModel
  specification: string
  cases: GroundCaseApi[]
  data_guide: string
  example_input?: string | null
}): GroundCasesRequest {
  return {
    ...args,
    data_guide: args.data_guide.trim() || null,
    example_input: args.example_input?.trim() || null,
  }
}

export type GroundingState = {
  total: number
  grounded: Record<number, SyntheticUserCaseWire>
  drops: Record<number, GroundingDrop>
  finished: boolean
}

export function initial_grounding_state(total: number): GroundingState {
  return { total, grounded: {}, drops: {}, finished: false }
}

// A frame naming a case the request never sent. Ignoring it would shrink the
// batch without a word, so the step fails instead.
function unknown_case(case_index: number): KilnError {
  return new KilnError(
    `Checking cases against your OpenEnv server returned a result for case ${case_index}, which was not sent.`,
  )
}

// Folds one frame into the state. A grounded case keeps everything the drive
// already knows about it, names its plan row as the request resolved it, and
// takes the frame's simulated user, episode and guidance. grounding_failed
// throws: the step fails, and no case is dropped for an error that isn't the
// case's fault.
export function apply_grounding_frame(
  state: GroundingState,
  frame: GroundingFrame,
  cases: SyntheticUserCaseWire[],
  request_cases: GroundCaseApi[],
): GroundingState {
  switch (frame.type) {
    case "grounding_started":
      return { ...state, total: frame.total }
    case "case_grounded": {
      const original = cases[frame.case_index]
      const request_case = request_cases[frame.case_index]
      if (!original || !request_case) throw unknown_case(frame.case_index)
      return {
        ...state,
        grounded: {
          ...state.grounded,
          [frame.case_index]: {
            ...original,
            scenario_index: request_case.scenario_index,
            // A single-turn case keeps its input where a multi-turn case
            // keeps its opening message: both are what the drive sends first.
            seed_prompt: frame.input ?? frame.seed_prompt ?? "",
            synthetic_user_info: frame.synthetic_user_info ?? "",
            openenv_reset: frame.openenv_reset,
            judge_guidance: frame.judge_guidance,
          },
        },
      }
    }
    case "case_dropped": {
      const request_case = request_cases[frame.case_index]
      if (!request_case) throw unknown_case(frame.case_index)
      return {
        ...state,
        drops: {
          ...state.drops,
          [frame.case_index]: {
            scenario_index: request_case.scenario_index,
            scenario: request_case.scenario,
            drop_detail: frame.drop_detail,
            drop_reason: frame.drop_reason,
          },
        },
      }
    }
    case "grounding_finished":
      return { ...state, finished: true }
    case "grounding_failed":
      throw new GroundingFailedError(
        frame.message,
        frame.code,
        frame.error_type ?? null,
      )
  }
}

export function grounding_progress(state: GroundingState): GroundingProgress {
  const grounded = Object.keys(state.grounded).length
  const drops = Object.values(state.drops)
  return {
    total: state.total,
    checked: grounded + drops.length,
    dropped: drops.length,
    unchecked: drops.filter(is_unchecked_drop).length,
  }
}

function in_request_order<T>(by_index: Record<number, T>): T[] {
  return Object.keys(by_index)
    .map(Number)
    .sort((a, b) => a - b)
    .map((i) => by_index[i])
}

export function grounding_outcome(state: GroundingState): GroundingOutcome {
  return {
    grounded: in_request_order(state.grounded),
    drops: in_request_order(state.drops),
  }
}

// Reads the ground_cases stream to its end. A stream that closes without
// grounding_finished (the server went away mid-run) throws rather than
// passing off a partial set as the whole batch.
export async function read_grounding_stream(
  reader: ReadableStreamDefaultReader<Uint8Array>,
  args: {
    cases: SyntheticUserCaseWire[]
    request_cases: GroundCaseApi[]
    on_progress: (progress: GroundingProgress) => void
  },
): Promise<GroundingOutcome> {
  let state = initial_grounding_state(args.cases.length)
  for await (const payload of sse_data_payloads(reader)) {
    if (payload === "complete") break
    let frame: GroundingFrame
    try {
      frame = JSON.parse(payload) as GroundingFrame
    } catch {
      continue
    }
    state = apply_grounding_frame(state, frame, args.cases, args.request_cases)
    args.on_progress(grounding_progress(state))
  }
  if (!state.finished) {
    throw new KilnError(
      "Checking cases against your OpenEnv server stopped before it finished.",
    )
  }
  return grounding_outcome(state)
}

// The drops the review's notice lists: those of the grounded set the batch
// under review was driven from, until the notice has been closed once. Null
// when there is nothing to tell.
export function dropped_notice_drops(
  cache: CachedGroundedCases | null,
  driven_prompts_json: string | null,
): GroundingDrop[] | null {
  if (!cache || cache.drops_notice_seen) return null
  if (driven_prompts_json === null) return null
  if (cache.prompts_json !== driven_prompts_json) return null
  return cache.drops.length > 0 ? cache.drops : null
}

// What a grounded batch's items are called in the drops messages.
export type PlannedNoun = "conversation" | "input"

// Which way the review start screen leans after drops. Up to 25% dropped,
// Continue leads. Above that, Refine Plan leads and Continue says how many it
// keeps. At half or more, too little is left to make a useful eval, so Refine
// Plan is the only way on.
export type DropsAction = "continue_first" | "refine_first" | "refine_only"

const REFINE_FIRST_SHARE = 0.25
const REFINE_ONLY_SHARE = 0.5

export function drops_action(dropped: number, planned: number): DropsAction {
  if (planned <= 0) return "refine_only"
  const share = dropped / planned
  if (share >= REFINE_ONLY_SHARE) return "refine_only"
  if (share > REFINE_FIRST_SHARE) return "refine_first"
  return "continue_first"
}

// The Dropped Cases dialog's verdict on the share dropped, from the same rule
// the review start screen and the refine screen follow.
export function dropped_cases_verdict(
  dropped: number,
  planned: number,
): string {
  switch (drops_action(dropped, planned)) {
    case "continue_first":
      return "That's a small share of the plan, so what's left still makes a useful eval."
    case "refine_first":
      return "That's more than a quarter of the plan, so refining it is recommended. Kiln will plan around what didn't fit."
    case "refine_only":
      return "That's half the plan or more, too little for a useful eval. Refine the plan, and Kiln will plan around what didn't fit."
  }
}

// The Dropped Cases dialog's account of the drops: the ones that didn't fit the
// server, and the ones Kiln couldn't finish checking, which Refine Plan may plan
// again as they are (dropped_cases_section).
export function dropped_cases_summary(
  planned: number,
  dropped: number,
  unchecked: number,
  noun: PlannedNoun,
): string {
  const count = (n: number) => `${n} ${noun}${n === 1 ? "" : "s"}`
  const unfit = dropped - unchecked
  const sentences = [`The plan had ${count(planned)}.`]
  if (unfit > 0) {
    sentences.push(
      `${unfit} didn't fit your OpenEnv server: ${unfit === 1 ? "it" : "they"} needed data the server doesn't have, or tested something that didn't hold true there.`,
    )
  }
  if (unchecked > 0) {
    const them = unchecked === 1 ? "it" : "them"
    const as_they_are = unchecked === 1 ? "as it is" : "as they are"
    const reasons = `for reasons unrelated to the ${noun}s`
    sentences.push(
      unfit > 0
        ? `Kiln couldn't finish checking ${unchecked} other${unchecked === 1 ? "" : "s"}, ${reasons}, so Refine Plan can plan ${them} again ${as_they_are}.`
        : `Kiln couldn't finish checking ${unchecked} of them, ${reasons}. Refine Plan can plan ${them} again ${as_they_are}.`,
    )
  }
  return sentences.join(" ")
}

// Whether grounding ends the build before anything runs or is judged: nothing
// fit, or so much dropped that Refine Plan is the only way on, which would
// discard the kept cases' runs and judgments.
export function stops_after_grounding(
  grounded: number,
  dropped: number,
  planned: number,
): boolean {
  return grounded === 0 || drops_action(dropped, planned) === "refine_only"
}

// The refine screen's one sentence: none of the plan fit, or too little of it
// for a useful eval. Refine Plan passes what didn't fit to the planner.
// Whether the drops leave nothing usable. `fit` is how many cases fit, when
// known: on a multi-turn build case generation can lose some of the plan before
// grounding, so every checked case can drop while `dropped` is under `planned`.
function nothing_usable(
  dropped: number,
  planned: number,
  fit: number | null,
): boolean {
  return dropped >= planned || fit === 0
}

// The refine screen's title. A case Kiln couldn't finish checking wasn't shown
// not to fit, so with any of those the title doesn't say the plan didn't fit.
export function drops_refine_title(
  dropped: number,
  planned: number,
  fit: number | null = null,
  unchecked: number = 0,
): string {
  const none = nothing_usable(dropped, planned, fit)
  if (unchecked === 0) {
    return none ? "None of the Plan Fit" : "Most of the Plan Didn't Fit"
  }
  return none ? "None of the Plan Can Be Used" : "Too Much of the Plan Dropped"
}

// The refine screen's text: how much dropped, split into the cases that didn't
// fit and the ones Kiln couldn't finish checking (see is_unchecked_drop).
export function drops_refine_text(
  dropped: number,
  planned: number,
  noun: PlannedNoun,
  fit: number | null = null,
  unchecked: number = 0,
): string {
  if (unchecked > 0) {
    return drops_refine_text_with_unchecked(
      dropped,
      planned,
      noun,
      fit,
      unchecked,
    )
  }
  const counted =
    dropped >= planned
      ? planned === 1
        ? `The planned ${noun} didn't fit your OpenEnv server.`
        : `None of the ${planned} planned ${noun}s fit your OpenEnv server.`
      : fit === 0
        ? dropped === 1
          ? `The ${noun} Kiln checked didn't fit your OpenEnv server.`
          : `None of the ${dropped} ${noun}s Kiln checked fit your OpenEnv server.`
        : `${dropped} of ${planned} planned ${noun}s didn't fit your OpenEnv server, too many for a useful eval.`
  return `${counted} Refine the plan, and Kiln will plan around what didn't fit.`
}

function drops_refine_text_with_unchecked(
  dropped: number,
  planned: number,
  noun: PlannedNoun,
  fit: number | null,
  unchecked: number,
): string {
  const nouns = (n: number) => `${noun}${n === 1 ? "" : "s"}`
  const unfit = dropped - unchecked
  // With nothing usable, the count is the plan, or the cases generated from it
  // when case generation lost some before grounding.
  const pool = dropped >= planned ? planned : dropped
  const pool_label = dropped >= planned ? "planned" : "generated"
  const opening = nothing_usable(dropped, planned, fit)
    ? pool === 1
      ? `The ${pool_label} ${noun} can't be used`
      : `None of the ${pool} ${pool_label} ${nouns(pool)} can be used`
    : `${dropped} of ${planned} planned ${nouns(planned)} dropped, too many for a useful eval`
  const breakdown =
    unfit > 0
      ? `${unfit} didn't fit your OpenEnv server, and Kiln couldn't finish checking ${unchecked}`
      : `Kiln couldn't finish checking ${dropped === 1 ? "it" : "them"}`
  const closing =
    unfit > 0
      ? "Refine the plan, and Kiln will plan around what didn't fit."
      : `Refine the plan to try ${dropped === 1 ? "it" : "them"} again.`
  return `${opening}: ${breakdown}. ${closing}`
}

// The OpenEnv server a batch's cases were grounded in, or null for an
// ungrounded batch. Every case of a grounded batch names the same server: the
// build has one, and the save refuses cases that disagree with it.
export function grounded_server_id<
  T extends { openenv_reset?: OpenEnvReset | null },
>(cases: T[]): string | null {
  return (
    cases.find((c) => c.openenv_reset)?.openenv_reset?.openenv_server_id ?? null
  )
}

// A model lane as one string, for keying what depends on the exact model and,
// when one is set, the thinking level it runs at.
export function model_choice_key(
  choice: ModelChoice & { thinking_level?: string | null },
): string {
  const key = `${choice.model_provider}/${choice.model_name}`
  return choice.thinking_level ? `${key}@${choice.thinking_level}` : key
}

// A run config's tool set as one string, order-independent: the OpenEnv
// server lookup depends on which tools there are, not their order.
export function openenv_lookup_key(tool_ids: string[]): string {
  return JSON.stringify([...tool_ids].sort())
}

export type ResetArgumentRow = { path: string; value: string }

// A case's reset arguments as rows to read: nested keys by dotted path
// (`startup.acting_user`), strings as written, anything else as JSON.
export function flatten_reset_arguments(
  reset_kwargs: Record<string, unknown> | null | undefined,
): ResetArgumentRow[] {
  const rows: ResetArgumentRow[] = []
  const walk = (value: unknown, path: string) => {
    if (
      value !== null &&
      typeof value === "object" &&
      !Array.isArray(value) &&
      Object.keys(value).length > 0
    ) {
      for (const [key, child] of Object.entries(value)) {
        walk(child, path ? `${path}.${key}` : key)
      }
      return
    }
    rows.push({
      path,
      value: typeof value === "string" ? value : JSON.stringify(value),
    })
  }
  for (const [key, value] of Object.entries(reset_kwargs ?? {})) {
    walk(value, key)
  }
  return rows
}

// A grounded single-turn input's episode and the facts its judge reads, as
// the single_turn_pipeline request takes them.
export type SingleTurnGrounding = {
  openenv_reset: OpenEnvReset
  judge_guidance: string
}

// One input a single-turn drive runs: the task input, and where it runs when
// it was grounded in the build's OpenEnv server.
export type SingleTurnItem = {
  input: string
  grounding: SingleTurnGrounding | null
}

export function ungrounded_single_turn_items(
  inputs: string[],
): SingleTurnItem[] {
  return inputs.map((input) => ({ input, grounding: null }))
}

// A grounded case runs as a single-turn input: its opening message is the
// task input, run in the case's episode and judged against its guidance.
// Throws on a case the grounding stream didn't ground, which would run in no
// episode.
export function single_turn_items_from_cases(
  cases: SyntheticUserCaseWire[],
): SingleTurnItem[] {
  return cases.map((c, i) => {
    if (!c.openenv_reset || !c.judge_guidance) {
      throw new KilnError(`Case ${i} has no OpenEnv episode to run in.`)
    }
    return {
      input: c.seed_prompt,
      grounding: {
        openenv_reset: c.openenv_reset,
        judge_guidance: c.judge_guidance,
      },
    }
  })
}

// The single_turn_pipeline request's inputs and their groundings, which are
// omitted when no input is grounded.
/**
 * The model recorded as the author of a single-turn build's inputs: the
 * grounding model when the grounding agent wrote them, else the input
 * generator. The judge model is the fallback for a draft that has neither.
 */
export function single_turn_input_author(
  grounded: boolean,
  grounding_model: ModelChoice,
  input_generator: ModelChoice | null,
  judge_model: ModelChoice,
): { input_model_name: string; input_provider: string } {
  const author = grounded ? grounding_model : input_generator ?? judge_model
  return {
    input_model_name: author.model_name,
    input_provider: author.model_provider,
  }
}

export function single_turn_pipeline_inputs(items: SingleTurnItem[]): {
  inputs: string[]
  groundings: SingleTurnGrounding[] | null
} {
  const inputs = items.map((item) => item.input)
  if (items.every((item) => item.grounding === null)) {
    return { inputs, groundings: null }
  }
  return {
    inputs,
    groundings: items.map((item, i) => {
      if (item.grounding === null) {
        throw new KilnError(
          `Input ${i} isn't grounded, but other inputs in the batch are.`,
        )
      }
      return item.grounding
    }),
  }
}
