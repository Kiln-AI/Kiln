import type {
  ComparisonCell,
  ComparisonRow,
  EvalOutputScore,
  EvalScoreTarget,
  TaskOutputRatingType,
} from "$lib/types"
import { assertNever } from "$lib/utils/exhaustive"
import { format_score } from "./score_format"

export type TargetType = EvalScoreTarget["type"]

/**
 * The steps a target is shown and edited in: a whole percent of cases, or a
 * tenth of a star. Whole numbers, so they compare exactly.
 */
export type TargetUnits = number

const UNITS_PER_POINT: Record<TargetType, number> = {
  min_pass_rate: 100,
  min_mean_score: 10,
}

/** Allows for float error, by as much as the server does. */
const SCORE_EPSILON = 1e-9

/** What a target on this score is on, or null when the score can't have one. */
export function target_type_for(
  score: Pick<EvalOutputScore, "type" | "direction">,
): TargetType | null {
  if (score.direction !== "higher_is_better") return null
  switch (score.type) {
    case "pass_fail":
    case "pass_fail_critical":
      return "min_pass_rate"
    case "five_star":
      return "min_mean_score"
    case "custom":
      return null
    default:
      return assertNever(score.type)
  }
}

function is_in_range(target_type: TargetType, value: number): boolean {
  switch (target_type) {
    case "min_pass_rate":
      return value > 0 && value <= 1
    case "min_mean_score":
      return value > 1 && value <= 5
    default:
      return assertNever(target_type)
  }
}

/**
 * The target stored on a score, or null when it has none or this version can't
 * read it. Project files are shared between app versions, so a newer one may
 * have set it. Reads the same targets as the server.
 */
export function known_target(
  score: Pick<EvalOutputScore, "type" | "direction" | "target">,
): EvalScoreTarget | null {
  const type = target_type_for(score)
  if (!type || !score.target || Object.keys(score.target).length !== 2) {
    return null
  }
  const { type: stored_type, value } = score.target
  if (stored_type !== type || typeof value !== "number") return null
  return is_in_range(type, value) ? { type, value } : null
}

export function target_state(
  score: Pick<EvalOutputScore, "type" | "direction" | "target">,
): "none" | "known" | "unreadable" {
  if (!score.target) return "none"
  return known_target(score) ? "known" : "unreadable"
}

/** Cases that must pass to meet a pass rate target. Gives the server's count. */
export function required_passes(target_value: number, n_cases: number): number {
  return Math.ceil(target_value * n_cases - SCORE_EPSILON)
}

export function target_units(target: EvalScoreTarget): TargetUnits {
  return Math.round(target.value * UNITS_PER_POINT[target.type])
}

export function target_from_units(
  type: TargetType,
  units: TargetUnits,
): EvalScoreTarget {
  return { type, value: units / UNITS_PER_POINT[type] }
}

/** "90" or "4.0". The text that parse_target_units reads. */
export function format_target_units(
  type: TargetType,
  units: TargetUnits,
): string {
  switch (type) {
    case "min_pass_rate":
      return String(units)
    case "min_mean_score":
      return (units / UNITS_PER_POINT[type]).toFixed(1)
    default:
      return assertNever(type)
  }
}

/** Null when the text isn't a number in the steps of the type. Any range is read. */
export function parse_target_units(
  type: TargetType,
  text: string,
): TargetUnits | null {
  const typed = text.trim()
  switch (type) {
    case "min_pass_rate":
      return /^\d+$/.test(typed) ? Number(typed) : null
    case "min_mean_score":
      return /^\d+(\.\d?)?$/.test(typed)
        ? Math.round(Number(typed) * UNITS_PER_POINT[type])
        : null
    default:
      return assertNever(type)
  }
}

/** "90%" or "4.0" */
function target_value_text(target: EvalScoreTarget): string {
  const value = format_target_units(target.type, target_units(target))
  return target.type === "min_pass_rate" ? `${value}%` : value
}

export const TARGET_MEASURES: Record<TargetType, string> = {
  min_pass_rate: "Minimum pass rate",
  min_mean_score: "Minimum mean score",
}

/** "Minimum pass rate 90%" or "Minimum mean score 4.0" */
export function target_label(target: EvalScoreTarget): string {
  return `${TARGET_MEASURES[target.type]} ${target_value_text(target)}`
}

/** "Under 90% target" or "Under 4.0 target" */
export function under_target_text(target: EvalScoreTarget): string {
  return `Under ${target_value_text(target)} target`
}

function test_cases(n: number): string {
  return `${n} test-set case${n === 1 ? "" : "s"}`
}

/** What a target asks of a run on the whole test set. Empty without a test set. */
export function target_helper_text(
  target: EvalScoreTarget | null,
  n_test_cases: number | null,
): string {
  if (!target) {
    return "No target. Drag the slider or pick a value to set one."
  }
  if (!n_test_cases) return ""
  switch (target.type) {
    case "min_pass_rate": {
      const n_required = required_passes(target.value, n_test_cases)
      if (n_required < n_test_cases) {
        return `At least ${n_required} of the ${test_cases(n_test_cases)} must pass.`
      }
      return n_test_cases === 1
        ? "The 1 test-set case must pass."
        : `All ${test_cases(n_test_cases)} must pass.`
    }
    case "min_mean_score":
      return `The mean of the ${test_cases(n_test_cases)} must be at least ${target_value_text(target)}.`
    default:
      return assertNever(target.type)
  }
}

/** A cell's result against its target. Empty when the cell has no verdict. */
export function target_cell_text(
  row: ComparisonRow,
  cell: ComparisonCell,
): string {
  const { target, score_type } = row
  const { level, under_target } = cell
  if (!target || !level || under_target === null) return ""
  return `${target_label(target)}. ${result_text(target, score_type, level)}`
}

function result_text(
  target: EvalScoreTarget,
  score_type: TaskOutputRatingType,
  level: NonNullable<ComparisonCell["level"]>,
): string {
  switch (target.type) {
    case "min_pass_rate": {
      const n_passed = Math.round(level.value * level.n)
      const n_required = required_passes(target.value, level.n)
      return `${n_passed} of ${test_cases(level.n)} passed; ${n_required} ${n_required === 1 ? "is" : "are"} needed.`
    }
    case "min_mean_score":
      return `The mean of the ${test_cases(level.n)} is ${format_score(score_type, level.value)}.`
    default:
      return assertNever(target.type)
  }
}

/** Whether a candidate is under target. An incomplete result has no verdict. */
export function candidate_under_target(
  row: ComparisonRow,
  candidate_ids: string[],
): boolean {
  return candidate_ids.some((id) => row.cells[id]?.under_target === true)
}

/**
 * How far the candidate furthest under the target is below it, as a share of
 * the score's scale, so that pass rates and stars compare. 0 when none is under.
 */
export function target_gap(
  row: ComparisonRow,
  candidate_ids: string[],
): number {
  const { target } = row
  if (!target) return 0
  const scale_width = target.type === "min_pass_rate" ? 1 : 4
  const gaps = candidate_ids.map((id) => {
    const cell = row.cells[id]
    return cell?.under_target && cell.level
      ? (target.value - cell.level.value) / scale_width
      : 0
  })
  return Math.max(0, ...gaps)
}
