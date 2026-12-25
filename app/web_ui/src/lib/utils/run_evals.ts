import type { Eval } from "$lib/types"
import type { EvalBatchItem } from "$lib/stores/jobs_api"
import type { OptionGroup } from "$lib/ui/fancy_select_types"
import { assertNever } from "./exhaustive"
import { plural } from "./plural"

/** Names a run of `n` evals, for the Run Evals dialog's title and button. */
export function run_evals_label(n: number): string {
  if (n === 0) return "Run Evals"
  return n === 1 ? "Run Eval" : `Run ${n} Evals`
}

function is_active(evaluator: Eval): boolean {
  return (evaluator.status ?? "active") === "active"
}

/**
 * Why the eval can't run, or null. An eval with one judge doesn't need to name a
 * default, so one that names none needs its `judge_count`. The server checks
 * everything else, and this too, so an undefined count is no reason.
 */
export function cannot_run_reason(
  evaluator: Eval,
  judge_count: number | undefined,
): string | null {
  if (!is_active(evaluator)) return "not active"
  const has_judge = evaluator.current_config_id || (judge_count ?? 1) === 1
  return has_judge ? null : "no default judge"
}

function compare_names(a: string, b: string): number {
  return a.localeCompare(b, undefined, { sensitivity: "base" })
}

/**
 * The options of the Add Evals menu: the tags of the active evals, then the
 * evals. An option's value is the list of eval ids it adds. An option with
 * nothing left to add is disabled.
 */
export function add_evals_options(
  evals: Eval[],
  listed_ids: string[],
): OptionGroup[] {
  const listed = new Set(listed_ids)
  const ids_by_tag = new Map<string, string[]>()
  const by_eval = evals
    .filter(is_active)
    .sort((a, b) => compare_names(a.name, b.name))
    .flatMap(({ id, name, tags }) => {
      if (!id) return []
      for (const tag of tags ?? []) {
        ids_by_tag.set(tag, [...(ids_by_tag.get(tag) ?? []), id])
      }
      return [option(name, [id])]
    })
  const by_tag = [...ids_by_tag]
    .sort(
      ([tag_a, ids_a], [tag_b, ids_b]) =>
        ids_b.length - ids_a.length || compare_names(tag_a, tag_b),
    )
    .map(([tag, ids]) => ({
      ...option(tag, ids),
      description: plural(ids.length, "eval"),
    }))

  function option(label: string, ids: string[]) {
    return ids.every((id) => listed.has(id))
      ? { label, value: ids, badge: "added", disabled: true }
      : { label, value: ids }
  }

  return [
    { label: "Add Evals by Tag", options: by_tag },
    { label: "Add Individual Eval", options: by_eval },
  ].filter(({ options }) => options.length > 0)
}

/** Why a run on the test set started no job for an eval. */
export function not_started_reason(
  { not_started, detail }: EvalBatchItem,
  run_config_name: string,
): string {
  switch (not_started) {
    case "not_active":
      return "not active"
    case "no_default_judge":
      return "no default judge"
    case "no_split":
      return "no test set"
    case "empty_split":
      return "test set is empty"
    case "nothing_to_run":
      return `already has results on ${run_config_name}`
    case "cannot_run":
    case null:
      return detail || "unknown error"
    default:
      return assertNever(not_started)
  }
}
