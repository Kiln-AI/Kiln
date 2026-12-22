import type { Confidence } from "./compare_rows"

/**
 * The only significance level the page offers, so that nobody can switch levels
 * until a result looks significant.
 */
export const OFFERED_LEVEL: Exclude<Confidence, "all"> = "medium"
/** A change is significant at `OFFERED_LEVEL` below this p value. */
export const OFFERED_LEVEL_P_VALUE = 0.1

/** What the page's Filter section is set to. */
export type EvalsFilter = {
  /** Null for every eval. */
  view_tag: string | null
  confidence: Confidence
}

/** What's picked in the Evals select. */
export type EvalsChoice = "changed" | "all" | `tag:${string}`

export const tag_choice = (tag: string): EvalsChoice => `tag:${tag}`

export function evals_choice(filter: EvalsFilter): EvalsChoice {
  if (filter.view_tag !== null) return tag_choice(filter.view_tag)
  return filter.confidence === "all" ? "all" : "changed"
}

/** The first tag starts with the offered level. The next ones keep what's set. */
export function pick_evals(
  filter: EvalsFilter,
  choice: EvalsChoice,
): EvalsFilter {
  if (choice === "all") return { view_tag: null, confidence: "all" }
  if (choice === "changed") {
    return { view_tag: null, confidence: OFFERED_LEVEL }
  }
  return {
    view_tag: choice.slice(tag_choice("").length),
    confidence: filter.view_tag === null ? OFFERED_LEVEL : filter.confidence,
  }
}
