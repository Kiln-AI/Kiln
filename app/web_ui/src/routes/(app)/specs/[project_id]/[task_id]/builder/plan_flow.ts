// Step 4 plan-flow state logic, extracted pure so the stop screen and the
// preparing-review gate are unit-testable: the stop banner's wording, the
// three-tier destructive-action confirms, the gate's resolved counting, and
// the abort checks between a plan's lookups.

import type { ClaimsBuildState } from "./claim_evidence"

// The model lanes a drive spends through, checked before anything runs.
// Multi-turn preflights run config + synthetic-user driver + judge;
// single-turn preflights run config + input generator + judge. Lane order
// IS blame order: the target run config is the likeliest culprit and the
// one the user can fix in-app.
export type PreflightLane =
  | "run config"
  | "synthetic-user driver"
  | "input generator"
  | "judge"

export type PreflightOutcome = {
  lane: PreflightLane
  ok: boolean
  // The failure diagnosis (the route's unwrapped root provider error).
  message?: string | null
  // The lane's model ("gpt_4o via openrouter") — kept for telemetry;
  // Kiln-chosen lanes don't render it.
  model?: string | null
  // The lane's provider display name ("OpenRouter") — the one specific,
  // factual thing the generic lanes DO render: which key the step needs.
  provider?: string | null
}

export type PreflightFailure = {
  lane: PreflightLane
  message: string
  model: string | null
  provider: string | null
}

// The unified stop outcome: a drive that ended short of the approved plan.
// survivors = judged conversations; failed = post-retry case failures plus
// upstream salvage drops.
export type DriveStop = {
  survivors: number
  failed: number
  dominant_error: string | null
  // Set when a config-scoped failure aborted the whole batch server-side
  // (the batch_aborted frame) — the banner then leads with the abort
  // diagnosis instead of per-case counts.
  aborted_error?: string | null
  // Set when a lane failed its pre-drive check: NOTHING ran — no cases
  // generated, no spend. The banner leads with the lane's diagnosis.
  preflight?: PreflightFailure | null
}

// ── Target run config ─────────────────────────────────────────────────────

// The run config a build evaluates: the one the entry page chose, else the
// task's default, else the first config. A choice that no longer resolves
// (the config was deleted while the wizard was open) picks nothing: running
// the default instead would build eval data for an agent this eval does not
// describe. is_fallback marks the first-config case, which the page names.
export function pick_target_run_config<C extends { id?: string | null }>(
  run_configs: C[],
  target_run_config_id: string | null,
  default_run_config_id: string | null | undefined,
): { config: C; is_fallback: boolean } | null {
  if (target_run_config_id) {
    const chosen = run_configs.find((c) => c.id === target_run_config_id)
    return chosen ? { config: chosen, is_fallback: false } : null
  }
  const default_match = run_configs.find((c) => c.id === default_run_config_id)
  if (default_match) return { config: default_match, is_fallback: false }
  return run_configs.length > 0
    ? { config: run_configs[0], is_fallback: true }
    : null
}

// ── Cases lost upstream ───────────────────────────────────────────────────

// Which cached case lists a re-drive must throw away because the current
// batch lost cases upstream: every slot is filled, yet the batch is short of
// what it set out to drive (kiln_server's salvage dropped some). Retrying
// with the same list would replace the batch with the same shortfall forever;
// only a fresh generation can supply the missing scenarios. A cache is
// dropped only when it holds the batch's own cases (the same list), so a set
// cached since is kept. Dropping the grounded set drops the generated cases it came from too.
export function stale_case_caches<T>(args: {
  batch_cases: T[] | null
  built_slots: readonly unknown[]
  planned_cases: number
  generated_cases: T[] | null
  grounded_cases: T[] | null
}): { generated: boolean; grounded: boolean } {
  const { batch_cases, built_slots } = args
  const lost_upstream =
    batch_cases !== null &&
    built_slots.length > 0 &&
    built_slots.every((s) => s !== null) &&
    batch_cases.length < args.planned_cases
  if (!lost_upstream) return { generated: false, grounded: false }
  const grounded = args.grounded_cases === batch_cases
  return {
    grounded,
    generated: grounded || args.generated_cases === batch_cases,
  }
}

// ── Conversation length ───────────────────────────────────────────────────

// The range the multi-turn drive route accepts for its turn count
// (multiturn_sdg_api's `turns` field is ge=1, le=20). Mirrored here so the
// stepper and every restored value stay inside what the route will take.
export const MIN_TURNS_PER_CASE = 1
export const MAX_TURNS_PER_CASE = 20

// The turn count a drive actually runs at. A saved draft can carry a value
// from an older range (or no number at all), so every reader goes through
// this instead of trusting the stored one — that way the quote, the request,
// and the stamp can never describe a length the route would reject. A
// non-numeric value falls back to the minimum, matching the stepper's own
// blank-entry behavior.
export function clamp_turns_per_case(turns: number): number {
  if (!Number.isFinite(turns)) return MIN_TURNS_PER_CASE
  return Math.min(
    MAX_TURNS_PER_CASE,
    Math.max(MIN_TURNS_PER_CASE, Math.round(turns)),
  )
}

// The length a restored draft starts at. The clamp above exists to pull a
// number from an older range back inside today's bounds, so only a genuine
// number is worth clamping: a draft with no value on record — or one whose
// stored value isn't a finite number at all — has expressed no choice, and
// restoring it as the clamp's minimum would quietly hand the user a
// one-turn run they never picked. Those restore the default instead.
export function restore_turns_per_case(
  stored: number | null | undefined,
  fallback: number,
): number {
  if (typeof stored !== "number" || !Number.isFinite(stored)) return fallback
  return clamp_turns_per_case(stored)
}

// ── Judge thinking level ──────────────────────────────────────────────────

// Whether the judge model's details rule out a thinking level, so it must fall
// back to the model's default. Unknown details (the model list still loading,
// or the model missing from it) rule nothing out: a level restored from a draft
// has to survive until there is a list to check it against.
export function judge_thinking_level_refused(
  level: string | null,
  details: { available_thinking_levels?: Record<string, string> | null } | null,
): boolean {
  if (level === null || details === null) return false
  return !Object.values(details.available_thinking_levels ?? {}).includes(level)
}

// The judge's starting thinking level when its model offers it. A judge that
// reasons more grades more reliably, and the models' own defaults are often
// medium, which tends to give bare verdicts.
export const JUDGE_PREFERRED_THINKING_LEVEL = "high"

// The level a lane starts on: `preferred` when the model offers it, else the
// model's default. Null when the model has no levels or no default.
export function starting_thinking_level(
  details: {
    available_thinking_levels?: Record<string, string> | null
    default_thinking_level?: string | null
  } | null,
  preferred: string | null = null,
): string | null {
  if (details === null) return null
  const offered = Object.values(details.available_thinking_levels ?? {})
  if (preferred !== null && offered.includes(preferred)) return preferred
  return details.default_thinking_level ?? null
}

// The level the judge dropdown shows, prefilled like the run page's: a blank
// level takes the starting level (see starting_thinking_level), and so does
// one the model doesn't offer.
// `keep_blank` holds a blank the user already committed for this same model:
// the committed level is part of the grounded cases' cache key, so turning a
// committed blank into the default would ground every case again.
export function prefilled_judge_thinking_level(
  level: string | null,
  details: {
    available_thinking_levels?: Record<string, string> | null
    default_thinking_level?: string | null
  } | null,
  keep_blank: boolean,
  preferred: string | null = null,
): string | null {
  if (details === null) return level
  const fallback = starting_thinking_level(details, preferred)
  if (judge_thinking_level_refused(level, details)) return fallback
  if (level === null && !keep_blank) return fallback
  return level
}

// ── Top-off drive planning ────────────────────────────────────────────────
//
// A retry after a partial drive must fill the batch, not replace it: the
// completed cases are paid results, and re-driving them re-bills every one
// while the previous batch's chains are deleted as superseded. The drive
// plan below decides, before anything is spent, whether the next drive can
// TOP OFF the current batch — drive only the missing slots, into the SAME
// batch tag, so the new results land beside the kept ones and review/save
// read one whole batch — or must start fresh (replace semantics).

export type DrivePlan<T> = {
  // What this drive sends the pipeline: every item on a fresh drive, only
  // the missing slots' items on a top-off.
  items: T[]
  // Maps the stream's case_index (a position in `items`) back to its slot
  // in the batch. Identity on a fresh drive.
  slot_of_stream_index: number[]
  // The batch tag to drive into: the current batch's tag on a top-off
  // (retried cases join the same box); null lets the server mint one.
  batch_tag: string | null
  // Tags superseded by this drive. A top-off never lists its own batch —
  // deleting the batch being topped off would destroy the paid successes
  // being kept.
  replace_batch_tags: string[]
  top_off: boolean
}

export function missing_slot_indices<R>(
  slots: readonly (R | null)[],
): number[] {
  return slots.flatMap((s, i) => (s === null ? [i] : []))
}

export function plan_drive<T, R>(args: {
  // The item list resolved for this attempt (cases or inputs).
  items: T[]
  // The current batch's item list, or null when no batch exists.
  batch_items: T[] | null
  // The current batch's per-slot results (null = missing).
  built_slots: readonly (R | null)[]
  batch_tag: string | null
  undeleted_batch_tags: string[]
}): DrivePlan<T> {
  const missing = missing_slot_indices(args.built_slots)
  // Top-off requires an existing batch with something to keep AND something
  // to fill, driven from byte-identical items — a changed plan or spec
  // resolves different items, and mixing them into the old batch would put
  // results the user never planned together under one tag. The slot/item
  // length agreement is a hard requirement: a divergence would map missing
  // slots onto the wrong (or no) items.
  const can_top_off =
    args.batch_tag !== null &&
    args.batch_items !== null &&
    args.built_slots.length === args.batch_items.length &&
    missing.length > 0 &&
    missing.length < args.built_slots.length &&
    JSON.stringify(args.items) === JSON.stringify(args.batch_items)
  if (!can_top_off) {
    return {
      items: args.items,
      slot_of_stream_index: args.items.map((_, i) => i),
      batch_tag: null,
      replace_batch_tags: [...args.undeleted_batch_tags],
      top_off: false,
    }
  }
  return {
    items: missing.map((i) => args.items[i]),
    slot_of_stream_index: missing,
    batch_tag: args.batch_tag,
    replace_batch_tags: args.undeleted_batch_tags.filter(
      (t) => t !== args.batch_tag,
    ),
    top_off: true,
  }
}

// Records a slot's driven case in the batch's save list, which holds each slot
// once, in the order slots were first driven. A top-off can drive a slot again
// (its earlier conversation drove but was never judged); the new conversation
// is a new run, and review grades that run, so it replaces the slot's entry.
export function record_driven_case<C>(
  cases: C[],
  position_of_slot: Map<number, number>,
  slot: number,
  driven: C,
): { cases: C[]; position_of_slot: Map<number, number> } {
  const position = position_of_slot.get(slot)
  if (position !== undefined) {
    const replaced = [...cases]
    replaced[position] = driven
    return { cases: replaced, position_of_slot }
  }
  return {
    cases: [...cases, driven],
    position_of_slot: new Map(position_of_slot).set(slot, cases.length),
  }
}

// Whether the current batch was produced under the same drive settings this
// attempt would run with. A changed judge — or, on multi-turn, a changed
// synthetic-user model or conversation-length ceiling — forces a fresh batch
// instead of a top-off: one review may not mix two judges' verdicts, and the
// saved drive stamp must describe the settings every conversation in the
// batch ran under. `su` and `turns` are omitted entirely on the single-turn
// arm, which has neither a synthetic-user lane nor conversations to length.
export function drive_lanes_unchanged(args: {
  judge: unknown
  batch_judge: unknown | null
  su?: unknown
  batch_su?: unknown | null
  turns?: number
  batch_turns?: number | null
}): boolean {
  if (args.batch_judge === null) return false
  if (JSON.stringify(args.judge) !== JSON.stringify(args.batch_judge)) {
    return false
  }
  if (args.su !== undefined) {
    if (args.batch_su === null || args.batch_su === undefined) return false
    if (JSON.stringify(args.su) !== JSON.stringify(args.batch_su)) return false
  }
  if (args.turns !== undefined) {
    // `turns` is a ceiling, so a batch legitimately holds conversations of
    // several lengths — the synthetic user can end one early. What has to
    // match is the ceiling they all ran under, which is what the stamp
    // records. Comparing the conversations' observed lengths instead would
    // wrongly reject a top-off onto any batch where a conversation ended
    // early.
    if (args.batch_turns === null || args.batch_turns === undefined) {
      return false
    }
    if (args.turns !== args.batch_turns) return false
  }
  return true
}

// Compact a batch's slots into the review list, preferring the live review
// entry where one exists for the same trace: claims built (or any later
// enrichment of) a kept case must survive a top-off's compaction — the
// slots hold each case as its drive produced it, not as review evolved it.
export function compact_batch_slots<T extends { trace_id: string }>(
  slots: readonly (T | null)[],
  current: readonly T[],
): T[] {
  const live = new Map(current.map((t) => [t.trace_id, t]))
  return slots
    .filter((t): t is T => t !== null)
    .map((t) => live.get(t.trace_id) ?? t)
}

// The one failure the banner reports, chosen in the given (blame) order —
// deterministic regardless of which lane's ping lost the race. All lanes
// are checked concurrently, so with several dead lanes the user fixes them
// front-to-back across re-drives.
export function first_preflight_failure(
  outcomes: PreflightOutcome[],
): PreflightFailure | null {
  const failed = outcomes.find((o) => !o.ok)
  if (!failed) return null
  return {
    lane: failed.lane,
    message: failed.message || "the model did not respond",
    model: failed.model ?? null,
    provider: failed.provider ?? null,
  }
}

// Dominant per-case error: the most frequent case_failed message.
// Config-class failures repeat identically, so the mode IS the diagnosis;
// ties resolve to the first seen. Blank messages are ignored.
export function dominant_failure_message(messages: string[]): string | null {
  const counts = new Map<string, number>()
  for (const m of messages) {
    if (!m) continue
    counts.set(m, (counts.get(m) ?? 0) + 1)
  }
  let best: string | null = null
  let best_count = 0
  for (const [m, c] of counts) {
    if (c > best_count) {
      best = m
      best_count = c
    }
  }
  return best
}

// The stop banner's message. Rendered via Warning's markdown+trusted mode
// so the all-failed variant can carry the run-page deeplink in-message —
// markdown links open in a new tab by component design, so the wizard tab
// (and the plan behind it) survive the detour. It never quotes the provider's
// error: that text is third-party content, shown in full in an Output behind
// the screen's Error Details link (drive_stop_error_details). The recovery
// sentence is its own PARAGRAPH (blank markdown line).
export function drive_stop_banner(
  stop: DriveStop,
  run_config_name: string | null,
  run_config_model: string | null = null,
): string {
  const config_clause = run_config_name
    ? ` (run config: ${run_config_name})`
    : ""
  // Counts alone, no noun for the unit of work: the same sentence is true
  // whether a run drove conversations or generated single inputs.
  const total = stop.survivors + stop.failed
  if (stop.preflight) {
    // A lane failed its pre-drive test call: nothing ran and nothing was
    // spent. All lanes show the raw error (the SDG precedent — generation
    // failures render getMessage() verbatim), with a parenthetical naming
    // what was tested: the run config (name + model) on the user's lane,
    // the model on the other lanes. Recovery is the banner family's
    // deeplink formula; the model lanes also state the one requirement
    // fact we know (which provider's key the step runs on).
    const f = stop.preflight
    if (f.lane === "run config") {
      const clause = run_config_name
        ? ` (run config: ${run_config_name}${
            run_config_model ? `, ${run_config_model}` : ""
          })`
        : ""
      return `Could not create your eval data. Your run config failed a test call${clause}.\n\nYou can [test your run config](/run), then start again.`
    }
    const subject =
      f.lane === "synthetic-user driver"
        ? "The model that plays the user"
        : f.lane === "input generator"
          ? "The input generation model"
          : "The judge model"
    const model_clause = f.model ? ` (${f.model})` : ""
    const requirement = f.provider
      ? `Creating your eval data requires your ${f.provider} API key. `
      : ""
    return `Could not create your eval data. ${subject} failed a test call${model_clause}.\n\n${requirement}You can [check your model providers](/settings/providers), then try again.`
  }
  if (stop.aborted_error) {
    // A config-scoped failure aborted the batch mid-drive: the run config
    // (name + model) IS the diagnosis, and cases judged before the abort
    // remain valid survivors.
    const abort_config = run_config_name
      ? ` (run config: ${run_config_name}${
          run_config_model ? `, ${run_config_model}` : ""
        })`
      : ""
    const recovery =
      stop.survivors > 0
        ? `${stop.survivors} of ${total} completed before the stop. Continue with those, or [test your run config](/run) and run the batch again.`
        : `You can [test your run config](/run), then run the batch again.`
    return `The run was stopped by an error${abort_config}.\n\n${recovery}`
  }
  if (stop.survivors === 0) {
    // Every case failed identically — a capability boundary of the run
    // config, not bad luck. Point at the one place it can be verified.
    return `All ${total} failed${config_clause}.\n\nYou can [test your run config](/run), then run the batch again.`
  }
  // The partial stop. It asks the question the screen exists to answer; what
  // failed, and whether it was retried, is in Error Details.
  return `${stop.failed} of ${total} failed. Continue with only ${stop.survivors}, or run this batch again?`
}

// The provider's error behind a stop, for the Error Details dialog, or null
// when there is none. The same precedence as drive_stop_banner: the preflight
// check's error, then the abort's, then the error behind most failures.
export function drive_stop_error_details(stop: DriveStop): string | null {
  if (stop.preflight) return stop.preflight.message || null
  if (stop.aborted_error) return stop.aborted_error
  return stop.dominant_error || null
}

// A stop that left usable work behind: some cases failed, the batch was never
// aborted, and nothing failed before the drive started. Only this kind can be
// told in one counted sentence plus a line of diagnosis, so only this kind
// gets the centred screen; the others carry the full provider text and a
// recovery deeplink, and their way out runs through the plan.
export function is_partial_stop(stop: DriveStop): boolean {
  return stop.survivors > 0 && !stop.aborted_error && !stop.preflight
}

// SDG's confirm formula for the destructive tier that carries real work.
// The review-progress clause applies only once the user accepted the
// results (was in review) — on the stop screen no review exists yet.
export function driven_data_confirm(
  action: string,
  survivors: number,
  include_review_progress: boolean,
): string {
  const progress_clause = include_review_progress
    ? " and your review progress"
    : ""
  return `You have ${survivors} completed eval input${
    survivors === 1 ? "" : "s"
  }${progress_clause}. ${action} will discard them. This cannot be undone.`
}

// Regenerating the plan ALWAYS confirms — a plan alone costs minutes to
// make. Three-tier wording: what you lose scales the message — plan only /
// plan + row deletions / driven results. The first two tiers are SDG's
// exact formulas, and take plan_noun — the word for the plan's rows, which
// the eval builder passes as "items" on both arms so the confirm matches the
// plan surface's own header. The driven tier names the ACTION instead: SDG's
// formula puts the subject in front of a verb ("... will discard them"),
// where a plural row noun reads as broken grammar.
export function new_plan_confirm(state: {
  has_driven_results: boolean
  survivors: number
  include_review_progress: boolean
  plan_edited: boolean
  plan_noun?: string
}): string {
  const plan_noun = state.plan_noun ?? "items"
  if (state.has_driven_results) {
    return driven_data_confirm(
      "A new batch plan",
      state.survivors,
      state.include_review_progress,
    )
  }
  return state.plan_edited
    ? `Are you sure you want to discard the current ${plan_noun}, including the ones you removed? This cannot be undone.`
    : `Are you sure you want to discard the current ${plan_noun}? This cannot be undone.`
}

// A single-turn build has no simulated users: its plan items are inputs, and
// its driven results are test runs.
function grounding_recheck(is_multi_turn: boolean): string {
  return is_multi_turn
    ? "Every item in the new plan gets a new simulated user and is checked against your OpenEnv server again."
    : "Every input in the new plan is checked against your OpenEnv server again."
}

// The Refine Plan dialog's warning when it opens because planned items were
// dropped: from the review's notice, where the driven results and the review
// go with the plan, or from Step 4 when too much dropped and nothing was
// driven.
export function refine_after_drops_confirm(state: {
  is_multi_turn: boolean
  has_driven_results: boolean
  conversations: number
  plan_edited: boolean
  plan_noun?: string
}): string {
  const recheck = grounding_recheck(state.is_multi_turn)
  if (state.has_driven_results) {
    const result_noun = state.is_multi_turn
      ? "generated conversation"
      : "generated test run"
    const results = `${state.conversations} ${result_noun}${
      state.conversations === 1 ? "" : "s"
    }`
    return `Refining the plan discards your ${results} and any review progress. ${recheck} This cannot be undone.`
  }
  const plan_noun = state.plan_noun ?? "items"
  return `Are you sure you want to discard the current ${plan_noun}${
    state.plan_edited ? ", including the ones you removed" : ""
  }? ${recheck} This cannot be undone.`
}

// ── Abortable plan requests ──────────────────────────────────────────────

// Resolves to the work's value, or throws an AbortError when the signal
// aborted while it ran: a request with no signal of its own still can't let
// the flow that awaited it carry on after the user left.
export async function unless_aborted<T>(
  signal: AbortSignal,
  work: Promise<T>,
): Promise<T> {
  const value = await work
  throw_if_aborted(signal)
  return value
}

export function throw_if_aborted(signal: AbortSignal): void {
  if (signal.aborted) throw new DOMException("Aborted", "AbortError")
}

// What a multi-turn plan's guidance reads about the build's OpenEnv server:
// its id (null on a build without one) and its reset arguments brief.
export type PlanOpenEnvContext = {
  openenv_server_id: string | null
  reset_arguments_brief: string | null
}

// Looks up the target run config's tools, the OpenEnv server they reach and
// that server's reset arguments brief, in that order. None of the three
// lookups takes a signal, so each is checked against it as it settles; an
// abort throws an AbortError before the next one starts.
export async function load_plan_openenv_context(
  load: {
    tool_ids: () => Promise<string[] | null>
    openenv_server: (tool_ids: string[]) => Promise<string | null>
    reset_arguments_brief: (openenv_server_id: string) => Promise<string | null>
  },
  signal: AbortSignal,
): Promise<PlanOpenEnvContext> {
  throw_if_aborted(signal)
  const tool_ids = await unless_aborted(signal, load.tool_ids())
  const openenv_server_id =
    tool_ids === null
      ? null
      : await unless_aborted(signal, load.openenv_server(tool_ids))
  if (openenv_server_id === null) {
    return { openenv_server_id: null, reset_arguments_brief: null }
  }
  return {
    openenv_server_id,
    reset_arguments_brief: await unless_aborted(
      signal,
      load.reset_arguments_brief(openenv_server_id),
    ),
  }
}

// What the drive is about to spend, shown on the button that spends it. The
// multi-turn arm bills per TURN (every case is a whole conversation), so it
// states the multiplication rather than the case count alone; the single-turn
// arm runs the task once per input and counts those. A build on an OpenEnv
// server also runs the grounding agent on every case first, on the user's keys,
// and that can cost more than the run itself.
export function drive_cost_warning(args: {
  is_multi_turn: boolean
  count: number
  turns_per_case: number
  grounded: boolean
}): string {
  const grounding = args.grounded
    ? " Before that, an agent checks each case against your OpenEnv server's data, which takes many model calls per case."
    : ""
  if (!args.is_multi_turn) {
    const items = `This will run your task on ${args.count} item${
      args.count === 1 ? "" : "s"
    }`
    return args.grounded
      ? `${items}.${grounding} This may use considerable credits.`
      : `${items} and may use considerable credits.`
  }
  // Spelled out rather than "N x M": the multiplication told the reader the
  // arithmetic but not what was being multiplied. "Up to", because the turn
  // count is a cap the conversation can finish under, not a quota it fills.
  return `This will run ${args.count} conversation${
    args.count === 1 ? "" : "s"
  } of up to ${args.turns_per_case} turn${
    args.turns_per_case === 1 ? "" : "s"
  } each.${grounding} Running multi-turn data generation and evaluation can be expensive. Calculate your costs before proceeding.`
}

// ── The preparing-review gate ────────────────────────────────────────────

// A trace holds the gate only while its claims could still change: "built"
// and "error" are both RESOLVED (errored builds keep their in-review
// error+retry card and must not hold the door).
export function is_claims_resolved(state: ClaimsBuildState): boolean {
  return state === "built" || state === "error"
}

// How many of the selected traces are resolved — the gate advances (and the
// "Preparing Review (N/M)" title counts up) when this reaches
// selected_indices.length.
export function resolved_selected_count(
  traces: { claims_state: ClaimsBuildState }[],
  selected_indices: number[],
): number {
  return selected_indices.filter((i) => {
    const t = traces[i]
    return t !== undefined && is_claims_resolved(t.claims_state)
  }).length
}

// The share of the batch that has to survive for continuing with the
// survivors to lead. Below it too much of the approved plan is missing for
// the survivors to be the better offer.
const STOP_CONTINUE_LEADS_AT = 0.9

// Which of the stop screen's two actions is the primary. Continuing with the
// survivors leads only when almost the whole batch made it; below that, and
// whenever nothing survived, re-running the batch is the action worth leading
// with. A stop that never drove anything (preflight) or that was cut short by
// a failing config (aborted_error) leads with re-running whatever survived,
// because the survivors are not the whole story.
export function stop_primary_action(stop: DriveStop): "continue" | "rerun" {
  if (stop.preflight || stop.aborted_error) {
    return "rerun"
  }
  const total = stop.survivors + stop.failed
  if (stop.survivors <= 0 || total <= 0) {
    return "rerun"
  }
  return stop.survivors / total >= STOP_CONTINUE_LEADS_AT ? "continue" : "rerun"
}

// One failed case, as the Error Details dialog groups it. `stage` is where it
// failed: the conversation (drive), the single-turn run, the judge, or writing
// the input. `case_number` is 1-based, or null when the failure isn't tied to
// a planned case.
export type CaseFailure = {
  stage: "drive" | "run" | "judge" | "inputs"
  message: string
  error_type: string | null
  case_number: number | null
}

// One distinct error within a stage, with the cases that hit it.
export type FailureError = {
  message: string
  case_numbers: number[]
}

// The failures at one stage, as one expandable row in Error Details.
export type FailureGroup = {
  title: string
  badge: string
  errors: FailureError[]
}

const STAGE_TITLES: Record<CaseFailure["stage"], string> = {
  drive: "Conversation Errors",
  run: "Run Errors",
  judge: "Judge Errors",
  inputs: "Input Errors",
}

function sorted_case_numbers(failures: CaseFailure[]): number[] {
  return failures
    .map((f) => f.case_number)
    .filter((n): n is number => n !== null)
    .sort((a, b) => a - b)
}

// Groups by `key`, most common first; ties keep the order first seen.
function group_by<T>(items: T[], key: (item: T) => string): T[][] {
  const groups = new Map<string, T[]>()
  for (const item of items) {
    const k = key(item)
    const list = groups.get(k)
    if (list) list.push(item)
    else groups.set(k, [item])
  }
  return [...groups.values()]
    .map((list, order) => ({ list, order }))
    .sort((a, b) => b.list.length - a.list.length || a.order - b.order)
    .map(({ list }) => list)
}

// The failures behind a stop, one group per stage, most common first. Within a
// stage, errors of the same type (or, untyped, the same message) are listed
// once, showing the first message. The badge counts the stage's failures; the
// batch size is on the stop screen.
export function group_case_failures(failures: CaseFailure[]): FailureGroup[] {
  return group_by(failures, (f) => f.stage).map((stage_failures) => ({
    title: STAGE_TITLES[stage_failures[0].stage],
    badge: `${stage_failures.length} ${stage_failures.length === 1 ? "failure" : "failures"}`,
    errors: group_by(
      stage_failures,
      (f) => f.error_type ?? `message:${f.message}`,
    ).map((list) => ({
      message: list[0].message,
      case_numbers: sorted_case_numbers(list),
    })),
  }))
}
