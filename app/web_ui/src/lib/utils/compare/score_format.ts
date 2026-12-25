import type { TaskOutputRatingType } from "$lib/types"
import { assertNever } from "$lib/utils/exhaustive"

const LOWEST_STARS = 1
const HIGHEST_STARS = 5

/** `value` is a pass rate from 0 to 1, or a mean rating. */
export function format_score(
  score_type: TaskOutputRatingType,
  value: number,
): string {
  switch (score_type) {
    case "pass_fail":
    case "pass_fail_critical": {
      const percent = Math.round(value * 100)
      // 100% means every case passed.
      return `${percent === 100 && value < 1 ? 99 : percent}%`
    }
    case "five_star":
      return value.toFixed(1)
    case "custom":
      return value.toFixed(2)
    default:
      return assertNever(score_type)
  }
}

/** Where a score sits on its scale, from 0 to 1. */
export function score_position(
  score_type: TaskOutputRatingType,
  value: number,
): number {
  const position =
    score_type === "five_star"
      ? (value - LOWEST_STARS) / (HIGHEST_STARS - LOWEST_STARS)
      : value
  return Math.min(Math.max(position, 0), 1)
}
