import type { ComparisonRow, TaskOutputRatingType } from "$lib/types"
import type { OptionGroup } from "$lib/ui/fancy_select_types"
import { plural } from "$lib/utils/plural"
import {
  complete_score,
  count_evals,
  row_label,
  scores_per_eval,
  sort_rows,
  tag_counts,
} from "./compare_rows"
import {
  usage_value,
  USAGE_METRICS,
  type EvalScores,
  type UsageKey,
} from "./eval_scores"
import { format_score, score_position } from "./score_format"

/** What one axis of the Compare Overview chart shows. */
export type Metric = {
  key: string
  /** Its row in the axis' list. */
  label: string
  description?: string
  disabled?: boolean
  /** Its name outside the list. */
  title: string
  /** Null for an informational score, which has no better or worse. */
  better: "higher" | "lower" | null
  /** Its best values in words, such as "lowest cost". */
  best_values: string
  /** By run config id. A run config with no value isn't in it. */
  values: Map<string, number>
  /** What a run config has to run to get a value. Null for usage. */
  needs_run: string | null
  /** What to say when no run config has a value. */
  no_values_text: string
  /** The ends of a score's scale. Null for usage, whose axis starts at 0. */
  limits: { lowest: number; highest: number; min_span: number } | null
  format: (value: number) => string
  /** A number on the axis. `step` sets its decimals. */
  format_tick: (value: number, step: number) => string
}

/** Every metric an axis can show, in the order of its list. */
export type ChartMetrics = {
  usage: Metric[]
  /** Every eval first, then those with each tag. */
  by_tag: Metric[]
  scores: Metric[]
}

const CORE_TAG = "core"
const MIN_RUN_CONFIGS_FOR_CORE = 2

const ALL_EVALS_KEY = "all_evals"
const usage_key = (key: UsageKey) => `usage:${key}`
const tag_key = (tag: string) => `tag:${tag}`

export const DEFAULT_X_KEY = usage_key("mean_cost")

const PASS_RATE_LIMITS = { lowest: 0, highest: 1, min_span: 0.1 }
const FIVE_STAR_LIMITS = { lowest: 1, highest: 5, min_span: 0.5 }

const TOKEN_TEXTS = {
  best_values: "fewest tokens",
  no_values_text: "No run config has token data.",
  format_tick: (value: number) => value.toLocaleString("en-US"),
}

const USAGE_TEXTS: Record<
  UsageKey,
  Pick<Metric, "best_values" | "no_values_text" | "format_tick">
> = {
  mean_cost: {
    best_values: "lowest cost",
    no_values_text: "No run config has cost data.",
    format_tick: (value, step) =>
      value === 0 ? "$0" : `$${value.toFixed(decimals_of(step))}`,
  },
  mean_total_llm_latency_ms: {
    best_values: "lowest latency",
    no_values_text: "No run config has latency data.",
    format_tick: format_latency_tick,
  },
  mean_input_tokens: TOKEN_TEXTS,
  mean_output_tokens: TOKEN_TEXTS,
  mean_total_tokens: TOKEN_TEXTS,
}

/** How many decimals tell apart numbers that are `step` away from each other. */
function decimals_of(step: number): number {
  // The small number is for a log that lands just under a whole one.
  return Math.max(0, -Math.floor(Math.log10(step) + 1e-9))
}

function format_latency_tick(value: number, step: number): string {
  if (value === 0) return "0s"
  if (value < 1000) return `${value.toFixed(decimals_of(step))}ms`
  return `${(value / 1000).toFixed(Math.max(1, decimals_of(step / 1000)))}s`
}

function format_percent_tick(value: number, step: number): string {
  return `${(value * 100).toFixed(decimals_of(step * 100))}%`
}

/** `rows` are those of every run config. */
export function chart_metrics(
  rows: ComparisonRow[],
  run_config_ids: string[],
  scores: EvalScores,
): ChartMetrics {
  const n_scores_by_eval = scores_per_eval(rows)
  return {
    usage: USAGE_METRICS.map(({ key, label, format }) => ({
      ...USAGE_TEXTS[key],
      key: usage_key(key),
      label,
      title: `Avg ${label}`,
      better: "lower",
      values: values_by_id(run_config_ids, (id) =>
        usage_value(scores[id], key),
      ),
      needs_run: null,
      limits: null,
      format,
    })),
    by_tag: [
      ...(rows.length > 0 ? [all_evals_metric(rows, run_config_ids)] : []),
      ...tag_counts(rows, []).map(({ tag }) =>
        tag_metric(
          tag,
          rows.filter((row) => row.tags.includes(tag)),
          run_config_ids,
        ),
      ),
    ],
    scores: sort_rows(rows, []).map((row) =>
      score_metric(row, n_scores_by_eval, run_config_ids),
    ),
  }
}

function values_by_id(
  run_config_ids: string[],
  value_of: (run_config_id: string) => number | null,
): Map<string, number> {
  return new Map(
    run_config_ids.flatMap((id): [string, number][] => {
      const value = value_of(id)
      return value === null ? [] : [[id, value]]
    }),
  )
}

const mean = (values: number[]) =>
  values.reduce((sum, value) => sum + value, 0) / values.length

/** For two or more. */
function all_of_the_evals(n_evals: number): string {
  return n_evals === 2 ? "both evals" : `all ${n_evals} evals`
}

function all_evals_metric(
  rows: ComparisonRow[],
  run_config_ids: string[],
): Metric {
  const n_evals = count_evals(rows)
  return average_metric(
    {
      key: ALL_EVALS_KEY,
      label: "All Evals",
      evals_text: `${plural(n_evals, "eval")} in this task.`,
      needs_run:
        n_evals === 1 ? "the task's only eval" : all_of_the_evals(n_evals),
    },
    rows,
    run_config_ids,
  )
}

function tag_metric(
  tag: string,
  rows: ComparisonRow[],
  run_config_ids: string[],
): Metric {
  const n_evals = count_evals(rows)
  return average_metric(
    {
      key: tag_key(tag),
      label: `Evals Tagged ${tag}`,
      evals_text: `${plural(n_evals, "eval")} with this tag.`,
      needs_run:
        n_evals === 1
          ? `the eval tagged ${tag}`
          : `${all_of_the_evals(n_evals)} tagged ${tag}`,
    },
    rows,
    run_config_ids,
  )
}

/** The average score of the evals in `rows`. */
function average_metric(
  {
    key,
    label,
    evals_text,
    needs_run,
  }: { key: string; label: string; evals_text: string; needs_run: string },
  rows: ComparisonRow[],
  run_config_ids: string[],
): Metric {
  const n_evals = count_evals(rows)
  const values = values_by_id(run_config_ids, (id) => average_score(rows, id))
  const is_informational = rows.every(
    (row) => row.direction === "informational",
  )
  const second_line = is_informational
    ? `All ${n_evals === 1 ? "its" : "their"} scores are informational.`
    : run_all_text(n_evals, values.size, run_config_ids.length)
  return {
    key,
    label,
    description: `${evals_text}\n${second_line}`,
    disabled: values.size === 0,
    title: `Avg Score, ${label}`,
    better: "higher",
    best_values: "highest scores",
    values,
    needs_run,
    no_values_text: `No run config has run ${needs_run}.`,
    limits: PASS_RATE_LIMITS,
    format: (value) => format_score("pass_fail", value),
    format_tick: format_percent_tick,
  }
}

/** How many run configs have run every one of the evals. */
function run_all_text(
  n_evals: number,
  n_complete: number,
  n_run_configs: number,
): string {
  const all_evals = n_evals === 1 ? "it" : "them all"
  if (n_complete === 0) return `No run config has run ${all_evals}.`
  if (n_complete < n_run_configs) {
    const have = n_complete === 1 ? "has" : "have"
    return `${n_complete} of ${n_run_configs} run configs ${have} run ${all_evals}.`
  }
  const evals = n_evals === 1 ? "it" : "them"
  return n_run_configs === 1
    ? `The only run config has run ${evals}.`
    : `All ${n_run_configs} run configs have run ${evals}.`
}

/**
 * The plain average of the evals, from 0 to 1 where 1 is best. An eval with
 * several scores counts as their average. Null when any eval is incomplete, so
 * that every average is over the same evals.
 */
function average_score(
  rows: ComparisonRow[],
  run_config_id: string,
): number | null {
  const by_eval = new Map<string, number[]>()
  for (const row of rows) {
    const score = complete_score(row, run_config_id)
    if (score === null) return null
    if (row.direction === "informational") continue
    const position = score_position(row.score_type, score)
    const quality =
      row.direction === "lower_is_better" ? 1 - position : position
    by_eval.set(row.eval_id, [...(by_eval.get(row.eval_id) ?? []), quality])
  }
  return by_eval.size === 0 ? null : mean([...by_eval.values()].map(mean))
}

const BETTER: Record<ComparisonRow["direction"], Metric["better"]> = {
  higher_is_better: "higher",
  lower_is_better: "lower",
  informational: null,
}

/** The longest name that a score can have. */
const MAX_SCORE_NAME_LENGTH = 32

function score_metric(
  row: ComparisonRow,
  n_scores_by_eval: Record<string, number>,
  run_config_ids: string[],
): Metric {
  const { eval_name, score_name, score_type } = row
  const { name, suffix } = row_label(row, n_scores_by_eval)
  const needs_run = `"${eval_name}"`
  // A score that's named after its eval has as much of the name as fits, and
  // can't end with a space.
  const is_named_after_eval =
    score_name ===
    [...eval_name].slice(0, MAX_SCORE_NAME_LENGTH).join("").trimEnd()
  const values = values_by_id(run_config_ids, (id) => complete_score(row, id))
  const n_scored_text = `${values.size} of ${run_config_ids.length} run configs scored.`
  return {
    key: `score:${row.eval_id}:${row.score_key}`,
    ...(is_named_after_eval
      ? { label: eval_name, description: n_scored_text }
      : { label: score_name, description: `${eval_name}\n${n_scored_text}` }),
    title: `${name}${suffix}`,
    better: BETTER[row.direction],
    best_values:
      row.direction === "lower_is_better" ? "lowest scores" : "highest scores",
    values,
    needs_run,
    no_values_text: `No run config has run ${needs_run}.`,
    limits: is_five_star(score_type) ? FIVE_STAR_LIMITS : PASS_RATE_LIMITS,
    format: (value) => format_score(score_type, value),
    format_tick: is_five_star(score_type)
      ? (value, step) => value.toFixed(decimals_of(step))
      : format_percent_tick,
  }
}

const is_five_star = (score_type: TaskOutputRatingType) =>
  score_type === "five_star"

export function find_metric(
  { usage, by_tag, scores }: ChartMetrics,
  key: string | null,
): Metric | null {
  return (
    [...usage, ...by_tag, ...scores].find((metric) => metric.key === key) ??
    null
  )
}

/**
 * The core tag when there's something to compare on it, then the score that the
 * most run configs have, then latency.
 */
export function default_y_key({ by_tag, scores }: ChartMetrics): string {
  const core = by_tag.find(({ key }) => key === tag_key(CORE_TAG))
  if (core && core.values.size >= MIN_RUN_CONFIGS_FOR_CORE) return core.key

  const most = Math.max(0, ...scores.map(({ values }) => values.size))
  const most_populated = scores.find(({ values }) => values.size === most)
  return most > 0 && most_populated
    ? most_populated.key
    : usage_key("mean_total_llm_latency_ms")
}

export function metric_options({
  usage,
  by_tag,
  scores,
}: ChartMetrics): OptionGroup[] {
  return [
    { label: "Average Cost, Latency & Tokens", metrics: usage },
    { label: "Average Eval Score, by Tag", metrics: by_tag },
    { label: "Individual Eval Scores", metrics: scores },
  ]
    .filter(({ metrics }) => metrics.length > 0)
    .map(({ label, metrics }) => ({
      label,
      options: metrics.map(({ key, label, description, disabled }) => ({
        label,
        value: key,
        description,
        disabled,
      })),
    }))
}

/** A line about run configs that have no point on the chart. */
export type UnshownNote = { text: string; didnt_load: boolean }

/** How many run configs have no point on the chart, and why. */
export function unshown_notes(
  x: Metric,
  y: Metric,
  run_config_ids: string[],
  failed_run_config_ids: string[],
): UnshownNote[] {
  const unshown = run_config_ids.filter(
    (id) => !x.values.has(id) || !y.values.has(id),
  )
  const failed = unshown.filter((id) => failed_run_config_ids.includes(id))
  const others = unshown.filter((id) => !failed_run_config_ids.includes(id))

  const text = (n: number, reason_for_one: string, reason: string) => {
    const total = plural(run_config_ids.length, "run config")
    return n === 1
      ? `1 of ${total} isn't shown because ${reason_for_one}.`
      : `${n} of ${total} aren't shown because ${reason}.`
  }
  // A metric that all of them are missing explains every one of them.
  const not_run = [y, x].find(
    ({ needs_run, values }) =>
      needs_run !== null && others.every((id) => !values.has(id)),
  )
  const others_text = not_run
    ? text(
        others.length,
        `it hasn't run ${not_run.needs_run}`,
        `they haven't run ${not_run.needs_run}`,
      )
    : text(
        others.length,
        "it doesn't have both metrics",
        "they don't have both metrics",
      )
  const failed_text = text(
    failed.length,
    "its scores didn't load",
    "their scores didn't load",
  )
  return [
    ...(others.length > 0 ? [{ text: others_text, didnt_load: false }] : []),
    ...(failed.length > 0 ? [{ text: failed_text, didnt_load: true }] : []),
  ]
}

/** Whether any run config has a value for any metric. */
export function has_values({ usage, by_tag, scores }: ChartMetrics): boolean {
  return [...usage, ...by_tag, ...scores].some(({ values }) => values.size > 0)
}

/** How many run configs have a complete score on any eval. */
export function scored_run_config_count({ scores }: ChartMetrics): number {
  return new Set(scores.flatMap(({ values }) => [...values.keys()])).size
}

/** Why the chart of two metrics has no point at all. */
export function no_points_text(x: Metric, y: Metric): string {
  const without_values = [y, x].find(({ values }) => values.size === 0)
  return without_values?.no_values_text ?? "No run config has both metrics."
}
