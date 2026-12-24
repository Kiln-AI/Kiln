import type {
  ChangedCase,
  ChangedCaseCounts,
  ComparisonRow,
  TaskOutputRatingType,
} from "$lib/types"
import type { EvalSplitName } from "$lib/utils/eval_splits"
import { plural } from "$lib/utils/plural"
import type { CaseSetRun } from "./case_set_run"
import type { Change } from "./compare_rows"
import { format_score } from "./score_format"

/** An eval's sets, in the order the page lists them. */
export const CASE_SETS: readonly EvalSplitName[] = ["train", "val", "test"]

export const CASE_SET_LABELS: Record<EvalSplitName, string> = {
  train: "Train",
  val: "Val",
  test: "Test",
}

/** A result that changed from the baseline's. */
export type ChangedResult = {
  row: ComparisonRow
  /** The row's name, with its score when the eval has several. */
  title: string
  candidate_id: string
  change: Exclude<Change, "none">
}

/** The two run configs being compared. */
export type SideNames = { baseline: string; candidate: string }

export type SetContents =
  | "changed"
  | "no_changes"
  | "not_run"
  /** Every case ran, but none was scored on both sides. */
  | "nothing_to_compare"
  /** The eval has no such set, or it's empty. */
  | "no_cases"

export function n_changed(counts: ChangedCaseCounts): number {
  return counts.n_better + counts.n_worse
}

export function set_contents(counts: ChangedCaseCounts): SetContents {
  if (counts.dataset_size === 0) return "no_cases"
  if (counts.n_paired === 0) {
    return counts.n_baseline_to_run === 0 && counts.n_candidate_to_run === 0
      ? "nothing_to_compare"
      : "not_run"
  }
  return n_changed(counts) > 0 ? "changed" : "no_changes"
}

/** What a set holds, or its run, for the dropdown that picks one. */
export function set_note(
  counts: ChangedCaseCounts,
  run_status: CaseSetRun["status"],
): string {
  if (run_status === "running") return "Running"
  if (run_status === "paused") return "Paused"
  switch (set_contents(counts)) {
    case "changed":
      return `${n_changed(counts)} changed`
    case "no_changes":
      return "No changes"
    case "not_run":
      return "Not run"
    case "nothing_to_compare":
      return "Nothing to compare"
    case "no_cases":
      return "No cases"
  }
}

/** What to show for a set. "running" is also for a run that's paused. */
export type CaseSetView = "loading" | "running" | SetContents

/** `is_outdated` is for counts from before a run that has finished since. */
export function case_set_view(
  counts: ChangedCaseCounts | null,
  run: CaseSetRun | null,
  is_outdated: boolean,
): CaseSetView {
  if (!counts || !run || is_outdated) return "loading"
  const contents = set_contents(counts)
  if (contents === "no_cases") return contents
  return run.status === "idle" ? contents : "running"
}

export type CaseSetNotice = {
  title: string
  description: string | null
  is_error: boolean
}

/**
 * What to say in place of a set's cases, when there are none to list.
 * `failure` is why its last run left it without results.
 */
export function case_set_notice(
  view: CaseSetView,
  counts: ChangedCaseCounts,
  names: SideNames,
  failure: string | null,
): CaseSetNotice | null {
  const set = `"${counts.split}"`
  const notice = (title: string, description: string | null = null) => ({
    title,
    description,
    is_error: false,
  })
  switch (view) {
    case "no_cases":
      return notice(`This eval has no ${set} cases`)
    case "nothing_to_compare":
      return notice(
        `The ${set} set has no cases to compare`,
        nothing_to_compare_text(counts, names),
      )
    case "not_run":
      return failure === null
        ? notice(`The ${set} set has not been run`, not_run_text(counts, names))
        : {
            title: `The ${set} set could not be run`,
            description: failure,
            is_error: true,
          }
    case "no_changes":
      return notice(`No cases changed on the ${set} set`, unlisted_text(counts))
    default:
      return null
  }
}

function is_pass_fail(score_type: TaskOutputRatingType): boolean {
  return score_type === "pass_fail" || score_type === "pass_fail_critical"
}

function n_passed(level: { value: number; n: number }): number {
  return Math.round(level.value * level.n)
}

/** "on the test set, from 1 of 8 to 6 of 8", to go after what happened. */
export function result_text(
  row: ComparisonRow,
  baseline_id: string,
  candidate_id: string,
): string {
  const before = row.cells[baseline_id]?.level
  const after = row.cells[candidate_id]?.level
  if (!before || !after) return "on the test set"
  const text = (level: { value: number; n: number }) =>
    is_pass_fail(row.score_type)
      ? `${n_passed(level)} of ${level.n}`
      : format_score(row.score_type, level.value)
  return `on the test set, from ${text(before)} to ${text(after)}`
}

/** How each run config did on the cases both have a score for. */
export function score_text(
  counts: ChangedCaseCounts,
  score_type: TaskOutputRatingType,
  names: SideNames,
): string {
  return [
    { name: names.baseline, level: counts.baseline },
    { name: names.candidate, level: counts.candidate },
  ]
    .flatMap(({ name, level }) => {
      if (!level) return []
      return is_pass_fail(score_type)
        ? `${name} passed ${n_passed(level)} of ${level.n}.`
        : `${name} averaged ${format_score(score_type, level.value)}.`
    })
    .join(" ")
}

export function not_run_text(
  counts: ChangedCaseCounts,
  names: SideNames,
): string {
  const without_results = [
    ...(counts.n_baseline === 0 ? [names.baseline] : []),
    ...(counts.n_candidate === 0 ? [names.candidate] : []),
  ]
  if (without_results.length === 0) {
    return `${names.baseline} and ${names.candidate} have no results on the same cases.`
  }
  const have = without_results.length === 1 ? "has" : "have"
  const cases = plural(counts.dataset_size, "case")
  return `${without_results.join(" and ")} ${have} no results on its ${cases}.`
}

export function nothing_to_compare_text(
  counts: ChangedCaseCounts,
  names: SideNames,
): string {
  const { baseline, candidate } = names
  return counts.dataset_size === 1
    ? `Its 1 case was run, but it wasn't scored for both ${baseline} and ${candidate}.`
    : `All ${counts.dataset_size} cases were run, but none was scored for both ${baseline} and ${candidate}.`
}

/** The cases that aren't in the list. Empty when they all are. */
export function unlisted_text(counts: ChangedCaseCounts): string {
  const n_same = counts.n_paired - n_changed(counts)
  const n_left_out = counts.dataset_size - counts.n_paired
  return [
    ...(n_same > 0
      ? [`${plural(n_same, "case")} had the same result on both.`]
      : []),
    ...(n_left_out > 0
      ? [
          `${plural(n_left_out, "case")} ${n_left_out === 1 ? "was" : "were"} left out, with no result on one or both.`,
        ]
      : []),
  ].join(" ")
}

/** What running a set would do. */
export function to_run_text(
  counts: ChangedCaseCounts,
  names: SideNames,
): string {
  const sides = [
    { name: names.baseline, n: counts.n_baseline_to_run },
    { name: names.candidate, n: counts.n_candidate_to_run },
  ].filter(({ n }) => n > 0)
  const total = sides.reduce((sum, { n }) => sum + n, 0)
  const cases = plural(total, "case")
  if (sides.length === 1) return `${cases} will run on ${sides[0].name}.`
  const each = sides.map(({ name, n }) => `${n} on ${name}`).join(" and ")
  return `${cases} will run: ${each}.`
}

// Matches the server, which counts an average of repeated runs from half up as
// a pass.
const PASS_THRESHOLD = 0.5

/** One case's result: Pass, Fail, or its rating. */
export function case_result(
  score_type: TaskOutputRatingType,
  score: number,
): string {
  if (!is_pass_fail(score_type)) return format_score(score_type, score)
  return score >= PASS_THRESHOLD ? "Pass" : "Fail"
}

export type CaseGroup = {
  direction: ChangedCase["direction"]
  title: string
  cases: ChangedCase[]
}

/** The cases that went the way of `first`, then the others. */
export function case_groups(
  cases: ChangedCase[],
  score_type: TaskOutputRatingType,
  first: ChangedCase["direction"],
): CaseGroup[] {
  const directions: ChangedCase["direction"][] =
    first === "better" ? ["better", "worse"] : ["worse", "better"]
  return directions
    .map((direction) => {
      const group = cases.filter((c) => c.direction === direction)
      return {
        direction,
        title: group_title(group.length, direction, score_type),
        cases: group,
      }
    })
    .filter((group) => group.cases.length > 0)
}

function group_title(
  n: number,
  direction: ChangedCase["direction"],
  score_type: TaskOutputRatingType,
): string {
  const cases = plural(n, "case")
  if (!is_pass_fail(score_type)) {
    return `${cases} scored ${direction === "better" ? "higher" : "lower"}`
  }
  if (direction === "better")
    return `${cases} now ${n === 1 ? "passes" : "pass"}`
  return `${cases} now ${n === 1 ? "fails" : "fail"}`
}
