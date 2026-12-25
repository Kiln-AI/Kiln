import type { Eval, EvalScoreTarget, TaskOutputRatingType } from "$lib/types"
import { score_display_name } from "$lib/utils/formatters"
import { string_to_json_key } from "$lib/utils/json_schema_editor/json_schema_templates"
import {
  format_target_units,
  known_target,
  parse_target_units,
  target_from_units,
  target_state,
  target_type_for,
  target_units,
  type TargetType,
  type TargetUnits,
} from "./target"

/** One score's target, while it's edited. */
export type TargetDraft = {
  score_key: string
  score_name: string
  score_type: TaskOutputRatingType
  target_type: TargetType
  /** Null when the score has no target, or has one this version can't read. */
  stored: EvalScoreTarget | null
  /** What happens to a stored target this version can't read. Null without one. */
  unreadable: "kept" | "replaced" | null
  /** The value as typed. Empty for no target. */
  text: string
  /** Whether the user has set the value, even to the one it showed already. */
  edited: boolean
}

type TargetScale = {
  min: TargetUnits
  max: TargetUnits
  error: string
  markers: { units: TargetUnits; label: string }[]
}

export const TARGET_SCALES: Record<TargetType, TargetScale> = {
  min_pass_rate: {
    min: 1,
    max: 100,
    error: "Enter a whole number from 1 to 100.",
    markers: [
      { units: 80, label: "Usually 80%" },
      { units: 95, label: "Almost always 95%" },
      { units: 100, label: "Must pass 100%" },
    ],
  },
  min_mean_score: {
    min: 11,
    max: 50,
    error: "Enter a number from 1.1 to 5.0, in steps of 0.1.",
    markers: [
      { units: 20, label: "2.0" },
      { units: 30, label: "3.0" },
      { units: 40, label: "4.0" },
      { units: 50, label: "5.0" },
    ],
  },
}

/** A draft for each score that can have a target, in the eval's order. */
export function start_target_drafts(
  output_scores: Eval["output_scores"],
): TargetDraft[] {
  return output_scores.flatMap((score) => {
    const target_type = target_type_for(score)
    if (!target_type) return []
    const stored = known_target(score)
    return {
      score_key: string_to_json_key(score.name),
      score_name: score_display_name(score),
      score_type: score.type,
      target_type,
      stored,
      unreadable: target_state(score) === "unreadable" ? "kept" : null,
      text: stored
        ? format_target_units(target_type, target_units(stored))
        : "",
      edited: false,
    }
  })
}

export function set_draft_text(draft: TargetDraft, text: string): TargetDraft {
  return {
    ...draft,
    text,
    edited: true,
    unreadable: draft.unreadable && "replaced",
  }
}

export function set_draft_units(
  draft: TargetDraft,
  units: TargetUnits,
): TargetDraft {
  return set_draft_text(draft, format_target_units(draft.target_type, units))
}

/** Null when there's no target, or the text isn't a number. */
export function draft_units(draft: TargetDraft): TargetUnits | null {
  return parse_target_units(draft.target_type, draft.text)
}

/**
 * A stored value between two steps shows rounded. It's kept until it's edited,
 * and from then on the draft has the value it shows.
 */
function has_stored_value(draft: TargetDraft): boolean {
  if (!draft.stored) return false
  if (!draft.edited) return true
  const units = draft_units(draft)
  return (
    units !== null &&
    target_from_units(draft.target_type, units).value === draft.stored.value
  )
}

/** What's wrong with the typed value. An empty one is no target, not an error. */
export function draft_error(draft: TargetDraft): string | null {
  // A stored value can show as one that can't be typed, such as 0%.
  if (draft.text.trim() === "" || has_stored_value(draft)) return null
  const { min, max, error } = TARGET_SCALES[draft.target_type]
  const units = draft_units(draft)
  return units !== null && units >= min && units <= max ? null : error
}

/** The target the draft would leave the score with. Null for none, or an error. */
export function draft_target(draft: TargetDraft): EvalScoreTarget | null {
  if (has_stored_value(draft)) return draft.stored
  const units = draft_units(draft)
  return units === null || draft_error(draft)
    ? null
    : target_from_units(draft.target_type, units)
}

function is_changed(draft: TargetDraft): boolean {
  if (draft.unreadable) return draft.unreadable === "replaced"
  return draft_target(draft) !== draft.stored
}

/** The new target of each score that changed, or null for one that lost it. */
export function target_changes(
  drafts: TargetDraft[],
): Record<string, EvalScoreTarget | null> {
  return Object.fromEntries(
    drafts
      .filter(is_changed)
      .map((draft) => [draft.score_key, draft_target(draft)]),
  )
}
