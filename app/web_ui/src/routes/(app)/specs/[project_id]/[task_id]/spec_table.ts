import type { Eval, Priority, Spec, SpecStatus } from "$lib/types"
import { eval_type_display } from "$lib/utils/eval_types/eval_type_display"
import { resolved_status } from "$lib/utils/spec_status"

/**
 * Row computation for the evals list page.
 *
 * Pure functions so the table can be a reactive derivation in the page (never
 * an imperative "recompute" call, which would read stale reactive maps) and so
 * the partitioning rules are unit-testable.
 */

export type TableRow =
  | { type: "spec"; data: Spec }
  | { type: "legacy_eval"; data: Eval }

export type SortableColumn =
  | "name"
  | "type"
  | "priority"
  | "status"
  | "created_at"

/**
 * The type display for a table row: judge label for programmatic evals,
 * "LLM (Toxicity)"-style for LLM-judged ones. judge_types maps eval ID to the
 * default judge's type discriminator (from the eval_default_judge_types
 * endpoint).
 */
export function row_type_display(
  row: TableRow,
  by_id: Map<string, Eval>,
  judge_types: Map<string, string>,
): string {
  if (row.type === "spec") {
    const spec = row.data
    const spec_eval = spec.eval_id ? by_id.get(spec.eval_id) : null
    const judge_type = spec.eval_id ? judge_types.get(spec.eval_id) : null
    return eval_type_display(spec, spec_eval, judge_type)
  }
  const eval_data = row.data
  const judge_type = eval_data.id ? judge_types.get(eval_data.id) : null
  return eval_type_display(null, eval_data, judge_type)
}

/**
 * Priority/status live on the eval; the server resolves legacy spec-backed
 * evals through their spec on read. Spec rows look their eval up here, and
 * fall back to the spec's own (legacy) values only if the eval is missing.
 */
export function resolved_priority(
  spec: Spec,
  by_id: Map<string, Eval>,
): Priority {
  return (
    (spec.eval_id ? by_id.get(spec.eval_id)?.priority : null) ?? spec.priority
  )
}

/**
 * The tags of the row's eval. The server falls back to the spec's tags for
 * evals that never had their own saved, so the spec's are read here only if the
 * eval didn't load.
 */
export function row_tags(row: TableRow, by_id: Map<string, Eval>): string[] {
  if (row.type === "legacy_eval") {
    return row.data.tags ?? []
  }
  const spec = row.data
  const spec_eval = spec.eval_id ? by_id.get(spec.eval_id) : null
  return (spec_eval ? spec_eval.tags : spec.tags) ?? []
}

/** How many of the rows have each tag, leaving out the `excluded` tags. */
export function count_row_tags(
  rows: TableRow[],
  by_id: Map<string, Eval>,
  excluded: string[],
): Record<string, number> {
  const counts: Record<string, number> = {}
  for (const row of rows) {
    for (const tag of row_tags(row, by_id)) {
      if (excluded.includes(tag)) continue
      counts[tag] = (counts[tag] || 0) + 1
    }
  }
  return counts
}

function getStatusSortOrder(status: SpecStatus): number {
  switch (status) {
    case "active":
      return 0
    case "future":
      return 1
    case "deprecated":
      return 2
    case "archived":
      return 3
    default: {
      const _: never = status
      return 4
    }
  }
}

function row_priority(row: TableRow, by_id: Map<string, Eval>): Priority {
  return row.type === "spec"
    ? resolved_priority(row.data, by_id)
    : row.data.priority ?? 1
}

function row_status(row: TableRow, by_id: Map<string, Eval>): SpecStatus {
  return row.type === "spec"
    ? resolved_status(row.data, by_id)
    : row.data.status ?? "active"
}

function sortFunction(
  a: TableRow,
  b: TableRow,
  by_id: Map<string, Eval>,
  judge_types: Map<string, string>,
  sortColumn: SortableColumn,
  sortDirection: "asc" | "desc",
) {
  let aValue: string | number | Date | null | undefined
  let bValue: string | number | Date | null | undefined

  const aData = a.type === "spec" ? a.data : null
  const bData = b.type === "spec" ? b.data : null
  const aEval = a.type === "legacy_eval" ? a.data : null
  const bEval = b.type === "legacy_eval" ? b.data : null

  switch (sortColumn) {
    case "name":
      aValue = (aData?.name || aEval?.name || "").toLowerCase()
      bValue = (bData?.name || bEval?.name || "").toLowerCase()
      break
    case "type":
      aValue = row_type_display(a, by_id, judge_types).toLowerCase()
      bValue = row_type_display(b, by_id, judge_types).toLowerCase()
      break
    case "priority":
      // Priority is flipped since P0 is the highest priority
      aValue = row_priority(b, by_id)
      bValue = row_priority(a, by_id)
      break
    case "status":
      aValue = getStatusSortOrder(row_status(a, by_id))
      bValue = getStatusSortOrder(row_status(b, by_id))
      break
    case "created_at":
      aValue =
        aData?.created_at || aEval?.created_at
          ? new Date((aData?.created_at || aEval?.created_at)!).getTime()
          : 0
      bValue =
        bData?.created_at || bEval?.created_at
          ? new Date((bData?.created_at || bEval?.created_at)!).getTime()
          : 0
      break
    default:
      return 0
  }

  if (!aValue && aValue !== 0) return sortDirection === "asc" ? 1 : -1
  if (!bValue && bValue !== 0) return sortDirection === "asc" ? -1 : 1

  if (aValue < bValue) return sortDirection === "asc" ? -1 : 1
  if (aValue > bValue) return sortDirection === "asc" ? 1 : -1
  return 0
}

export function compute_table(
  specs: Spec[] | null,
  evals: Eval[] | null,
  by_id: Map<string, Eval>,
  judge_types: Map<string, string>,
  show_archived: boolean,
  filter_tags: string[],
  sortColumn: SortableColumn,
  sortDirection: "asc" | "desc",
): { filtered: Spec[] | null; rows: TableRow[] | null } {
  if (!specs) {
    return { filtered: null, rows: null }
  }

  const active_specs = specs.filter(
    (spec) => resolved_status(spec, by_id) !== "archived",
  )
  const archived_specs = specs.filter(
    (spec) => resolved_status(spec, by_id) === "archived",
  )

  const specs_to_show = show_archived
    ? [...active_specs, ...archived_specs]
    : active_specs

  const spec_eval_ids = new Set(
    specs.map((spec) => spec.eval_id).filter((id) => id != null),
  )
  const legacy_evals = (evals || []).filter(
    (e) =>
      e.id &&
      !spec_eval_ids.has(e.id) &&
      (show_archived || (e.status ?? "active") !== "archived"),
  )

  const has_filter_tags = (row: TableRow) => {
    const tags = row_tags(row, by_id)
    return filter_tags.every((tag) => tags.includes(tag))
  }
  const spec_rows = specs_to_show
    .map((spec) => ({ type: "spec" as const, data: spec }))
    .filter(has_filter_tags)
  const legacy_eval_rows = legacy_evals
    .map((e) => ({ type: "legacy_eval" as const, data: e }))
    .filter(has_filter_tags)

  const all_rows: TableRow[] = [...spec_rows, ...legacy_eval_rows]
  const rows = [...all_rows].sort((a, b) =>
    sortFunction(a, b, by_id, judge_types, sortColumn, sortDirection),
  )

  return { filtered: spec_rows.map((row) => row.data), rows }
}

/**
 * The evals that Run Evals starts with, in table order: the selected rows', or
 * every row's when none is selected.
 */
export function eval_ids_to_run(
  rows: TableRow[],
  selected_spec_ids: Set<string>,
): string[] {
  const is_selected = (row: TableRow) =>
    row.type === "spec" && !!row.data.id && selected_spec_ids.has(row.data.id)
  return (selected_spec_ids.size > 0 ? rows.filter(is_selected) : rows)
    .map((row) => (row.type === "spec" ? row.data.eval_id : row.data.id))
    .filter((id): id is string => !!id)
}
