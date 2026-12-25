import type { ComparisonCell, ComparisonRow } from "$lib/types"
import { formatPriority } from "$lib/utils/formatters"
import { candidate_under_target, target_gap } from "./target"

export type Confidence = "high" | "medium" | "all"
export type Change = "better" | "worse" | "none"
export type Section =
  | "improved"
  | "mixed"
  | "regressed"
  | "no_change_under_target"
  | "no_change"
  | "not_run"

/** The sections in the order the page shows them. */
export const SECTIONS: readonly Section[] = [
  "improved",
  "mixed",
  "regressed",
  "no_change_under_target",
  "no_change",
  "not_run",
]

/**
 * A row's change on one candidate, which can't be mixed. Being under target
 * isn't a change.
 */
export type CandidateResult = Exclude<
  Section,
  "mixed" | "no_change_under_target"
>

export type TagCount = { tag: string; n_evals: number }

/** How a candidate's score differs from the baseline's, at a confidence. */
export function change_at(
  row: ComparisonRow,
  candidate_id: string,
  confidence: Confidence,
): Change {
  const change = row.changes[candidate_id]
  if (!change || change.direction === "same") {
    return "none"
  }
  if (confidence !== "all" && !change.significant[confidence]) {
    return "none"
  }
  return change.direction
}

/** Whether the row's eval has a complete result for a run config. */
export function has_run(row: ComparisonRow, run_config_id: string): boolean {
  return row.cells[run_config_id]?.percent_complete === 1
}

/** A run config's score. Null when its eval has no complete result. */
export function complete_score(
  row: ComparisonRow,
  run_config_id: string,
): number | null {
  if (!has_run(row, run_config_id)) return null
  return row.cells[run_config_id].level?.value ?? null
}

/** What the page says where a run config has no complete score. */
export function missing_score_text(cell: ComparisonCell | undefined): string {
  // This run config's scores didn't load.
  if (!cell) return "Error"
  if (cell.percent_complete === 1) return "–"
  return cell.percent_complete > 0 ? "Eval Incomplete" : "Not run"
}

/** A change in words. "significantly" is for changes that passed a test. */
export function change_text(change: Change, confidence: Confidence): string {
  if (change === "none") return ""
  return confidence === "all" ? change : `significantly ${change}`
}

function result_of(
  row: ComparisonRow,
  candidate_id: string,
  confidence: Confidence,
): CandidateResult {
  const change = change_at(row, candidate_id, confidence)
  if (change === "better") return "improved"
  if (change === "worse") return "regressed"
  return has_run(row, candidate_id) ? "no_change" : "not_run"
}

export function section_of(
  row: ComparisonRow,
  candidate_ids: string[],
  confidence: Confidence,
): Section {
  const results = candidate_ids.map((id) => result_of(row, id, confidence))
  const improved = results.includes("improved")
  const regressed = results.includes("regressed")
  if (improved && regressed) return "mixed"
  if (improved) return "improved"
  if (regressed) return "regressed"
  if (!results.includes("no_change")) return "not_run"
  return candidate_under_target(row, candidate_ids)
    ? "no_change_under_target"
    : "no_change"
}

/** The rows of each section, in the order they're given. */
export function group_by_section(
  rows: ComparisonRow[],
  candidate_ids: string[],
  confidence: Confidence,
): Record<Section, ComparisonRow[]> {
  const groups: Record<Section, ComparisonRow[]> = {
    improved: [],
    mixed: [],
    regressed: [],
    no_change_under_target: [],
    no_change: [],
    not_run: [],
  }
  for (const row of rows) {
    groups[section_of(row, candidate_ids, confidence)].push(row)
  }
  return groups
}

/**
 * The rows the chart shows, in the order of the sections. With no test, no row is
 * filtered out, and only the ones that no candidate ran have nothing to draw.
 */
export function chart_rows(
  groups: Record<Section, ComparisonRow[]>,
  confidence: Confidence,
): ComparisonRow[] {
  const hidden: Section[] =
    confidence === "all"
      ? ["not_run"]
      : ["not_run", "no_change", "no_change_under_target"]
  return SECTIONS.filter((section) => !hidden.includes(section)).flatMap(
    (section) => groups[section],
  )
}

export type UnderTargetGroup = {
  priority: number
  /** The priority and the number of rows, such as "P0 · 3". */
  title: string
  rows: ComparisonRow[]
}

/**
 * The rows of each priority, highest first. In a group, the row with a
 * candidate furthest under its target comes first, then by eval name.
 */
export function under_target_groups(
  rows: ComparisonRow[],
  candidate_ids: string[],
): UnderTargetGroup[] {
  const priorities = [...new Set(rows.map((row) => row.priority))]
  return priorities
    .sort((a, b) => a - b)
    .map((priority) => {
      const group = rows
        .filter((row) => row.priority === priority)
        .sort(
          (a, b) =>
            target_gap(b, candidate_ids) - target_gap(a, candidate_ids) ||
            a.eval_name.localeCompare(b.eval_name),
        )
      return {
        priority,
        title: `${formatPriority(priority)} · ${group.length}`,
        rows: group,
      }
    })
}

export function visible_rows(
  rows: ComparisonRow[],
  filter: { hidden_eval_ids: string[]; view_tag: string | null },
): ComparisonRow[] {
  const hidden = new Set(filter.hidden_eval_ids)
  return rows.filter(
    (row) =>
      !hidden.has(row.eval_id) &&
      (filter.view_tag === null || row.tags.includes(filter.view_tag)),
  )
}

function largest_change(row: ComparisonRow, candidate_ids: string[]): number {
  return Math.max(0, ...candidate_ids.map((id) => row.changes[id]?.size ?? 0))
}

/** Priority first, then the largest change on any candidate, then eval name. */
export function sort_rows(
  rows: ComparisonRow[],
  candidate_ids: string[],
): ComparisonRow[] {
  return [...rows].sort(
    (a, b) =>
      a.priority - b.priority ||
      largest_change(b, candidate_ids) - largest_change(a, candidate_ids) ||
      a.eval_name.localeCompare(b.eval_name),
  )
}

/** How many rows have each result on a candidate. Adds up to `rows`. */
export function count_results(
  rows: ComparisonRow[],
  candidate_id: string,
  confidence: Confidence,
): Record<CandidateResult, number> {
  const counts = { improved: 0, regressed: 0, not_run: 0, no_change: 0 }
  for (const row of rows) {
    counts[result_of(row, candidate_id, confidence)] += 1
  }
  return counts
}

/** The number of rows each eval has, by eval id. */
export function scores_per_eval(rows: ComparisonRow[]): Record<string, number> {
  const counts: Record<string, number> = {}
  for (const row of rows) {
    counts[row.eval_id] = (counts[row.eval_id] ?? 0) + 1
  }
  return counts
}

/** A row's name on a chart, in full when `suffix` is added to `name`. */
export type RowLabel = {
  name: string
  /** The score's name, when its eval has several. Otherwise empty. */
  suffix: string
}

export function row_label(
  row: ComparisonRow,
  n_scores_by_eval: Record<string, number>,
): RowLabel {
  return {
    name: row.eval_name,
    suffix: n_scores_by_eval[row.eval_id] > 1 ? `: ${row.score_name}` : "",
  }
}

export function count_evals(rows: ComparisonRow[]): number {
  return new Set(rows.map((row) => row.eval_id)).size
}

/**
 * Every eval tag, with its number of evals that aren't hidden, most first. A
 * tag whose evals are all hidden stays in the list with 0.
 */
export function tag_counts(
  rows: ComparisonRow[],
  hidden_eval_ids: string[],
): TagCount[] {
  const tags = [...new Set(rows.flatMap((row) => row.tags))]
  return tags
    .map((tag) => ({
      tag,
      n_evals: count_evals(
        visible_rows(rows, { hidden_eval_ids, view_tag: tag }),
      ),
    }))
    .sort((a, b) => b.n_evals - a.n_evals || a.tag.localeCompare(b.tag))
}
