<script lang="ts">
  import type { ComparisonRow } from "$lib/types"
  import type { ChartSeries } from "$lib/utils/compare/chart_series"
  import {
    change_text,
    type Change,
    type Confidence,
  } from "$lib/utils/compare/compare_rows"
  import {
    share_percent_axis,
    slope_lines,
    type SlopeLine,
  } from "$lib/utils/compare/slope_lines"
  import { spread_boxes } from "$lib/utils/compare/spread_boxes"
  import ChangeArrow from "./change_arrow.svelte"

  /** The scores that changed. One or two. */
  export let rows: ComparisonRow[]
  export let n_scores_by_eval: Record<string, number>
  export let baseline: ChartSeries
  export let candidates: ChartSeries[]
  export let confidence: Confidence
  export let hidden_ids: string[]
  /** Bind to it. How many rows the panels take, which depends on the width. */
  export let n_panel_rows = 1

  const GRID_POSITIONS = [0, 0.25, 0.5, 0.75, 1]
  const AXIS_NUMBERS_WIDTH = 62
  const BASELINE_SCORE_WIDTH = 54
  const LABEL_GAP = 14
  const BASELINE_SCORE_HEIGHT = 20
  /** How far a label can reach above the plot. */
  const LABEL_OVERHANG = 24
  /** Narrower charts leave the axis numbers out. Every point has its score. */
  const MIN_WIDTH_WITH_AXIS_NUMBERS = 360

  // From three candidates on, the panels are smaller, so more fit side by side.
  $: is_compact = candidates.length > 2
  $: plot_height = is_compact ? 200 : 300
  $: min_panel_width = is_compact ? 240 : 300

  let width = 0
  $: has_percent_axis =
    share_percent_axis(rows) && width >= MIN_WIDTH_WITH_AXIS_NUMBERS
  $: axis_width = has_percent_axis ? AXIS_NUMBERS_WIDTH : 0
  $: n_columns = Math.max(
    1,
    Math.min(
      candidates.length,
      Math.floor((width - axis_width) / min_panel_width),
    ),
  )
  $: n_panel_rows = Math.ceil(candidates.length / n_columns)
  $: panel_width = (width - axis_width) / n_columns
  $: plot_width = Math.max(
    0,
    Math.min(340, (panel_width - BASELINE_SCORE_WIDTH - LABEL_GAP) / 2),
  )
  $: label_width = Math.max(
    0,
    Math.min(
      260,
      panel_width - BASELINE_SCORE_WIDTH - plot_width - 2 * LABEL_GAP,
    ),
  )
  $: plot_right = BASELINE_SCORE_WIDTH + plot_width

  $: panels = candidates.map((candidate) => ({
    candidate,
    lines: slope_lines(
      rows,
      n_scores_by_eval,
      baseline.run_config_id,
      candidate.run_config_id,
      confidence,
    ),
  }))
  $: baseline_hidden = hidden_ids.includes(baseline.run_config_id)

  // Measured, because a label's name takes one to three lines.
  let label_heights: Record<string, number> = {}

  const line_class: Record<Change, string> = {
    better: "stroke-compare-better-band",
    worse: "stroke-compare-worse-band",
    none: "stroke-compare-none-band",
  }
  const score_class: Record<Change, string> = {
    better: "text-compare-better-dark",
    worse: "text-compare-worse-dark",
    none: "text-compare-none-dark",
  }

  function y_of(position: number, plot_height: number): number {
    return (1 - position) * plot_height
  }

  function baseline_score_tops(
    lines: SlopeLine[],
    plot_height: number,
  ): number[] {
    return spread_boxes(
      lines.map((line) => ({
        center: y_of(line.baseline.position ?? 0, plot_height),
        size: BASELINE_SCORE_HEIGHT,
      })),
      // The baseline's name is right under the plot.
      {
        gap: 0,
        min: -LABEL_OVERHANG,
        max: plot_height + BASELINE_SCORE_HEIGHT / 2,
      },
    )
  }

  /** A candidate with no result has its label beside the baseline's score. */
  function label_tops(
    candidate_id: string,
    lines: SlopeLine[],
    label_heights: Record<string, number>,
    plot_height: number,
  ): number[] {
    return spread_boxes(
      lines.map((line) => ({
        center: y_of(
          line.candidate.position ?? line.baseline.position ?? 0,
          plot_height,
        ),
        size: label_heights[label_key(candidate_id, line)] ?? 0,
      })),
      // The candidate's name is right under the plot.
      { gap: 12, min: -LABEL_OVERHANG, max: plot_height + 4 },
    )
  }

  function label_key(candidate_id: string, line: SlopeLine): string {
    return `${candidate_id}::${line.key}`
  }
</script>

<div
  bind:clientWidth={width}
  class="grid gap-y-8 pt-6"
  style="padding-left: {axis_width}px; grid-template-columns: repeat({n_columns}, minmax(0, 1fr))"
>
  {#each panels as { candidate, lines }, panel_index (candidate.run_config_id)}
    {@const candidate_hidden = hidden_ids.includes(candidate.run_config_id)}
    {@const score_tops = baseline_score_tops(lines, plot_height)}
    {@const name_tops = label_tops(
      candidate.run_config_id,
      lines,
      label_heights,
      plot_height,
    )}
    <div
      role="group"
      aria-label={`${baseline.name} compared with ${candidate.name}`}
    >
      <div class="relative text-sm" style="height: {plot_height}px">
        {#if has_percent_axis && panel_index % n_columns === 0}
          {#each GRID_POSITIONS as position}
            <div
              class="absolute -translate-x-full -translate-y-1/2 text-xs text-gray-500"
              style="left: -22px; top: {y_of(position, plot_height)}px"
              aria-hidden="true"
            >
              {position * 100}%
            </div>
          {/each}
        {/if}

        <svg
          class="absolute top-0 overflow-visible"
          style="left: {BASELINE_SCORE_WIDTH}px"
          width={plot_width}
          height={plot_height}
          aria-hidden="true"
        >
          {#each GRID_POSITIONS as position}
            {@const y = y_of(position, plot_height)}
            <line
              x1={0}
              x2={plot_width}
              y1={y}
              y2={y}
              class="stroke-gray-200"
            />
          {/each}
          {#each [0, plot_width] as x}
            <line
              x1={x}
              x2={x}
              y1={0}
              y2={plot_height}
              class="stroke-gray-300"
            />
          {/each}
          {#if !baseline_hidden && !candidate_hidden}
            {#each lines as line (line.key)}
              {#if line.baseline.position !== null && line.candidate.position !== null}
                <line
                  data-testid="slope-line"
                  x1={0}
                  x2={plot_width}
                  y1={y_of(line.baseline.position, plot_height)}
                  y2={y_of(line.candidate.position, plot_height)}
                  stroke-width="2.5"
                  class={line_class[line.change]}
                />
              {/if}
            {/each}
          {/if}
          {#each lines as line (line.key)}
            {#if line.baseline.position !== null && !baseline_hidden}
              <circle
                cx={0}
                cy={y_of(line.baseline.position, plot_height)}
                r="5"
                stroke-width="2.5"
                stroke={baseline.color}
                class="fill-base-100"
              />
            {/if}
            {#if line.candidate.position !== null && !candidate_hidden}
              <circle
                cx={plot_width}
                cy={y_of(line.candidate.position, plot_height)}
                r="5"
                stroke-width="2.5"
                stroke={candidate.color}
                class="fill-base-100"
              />
            {/if}
          {/each}
        </svg>

        {#if !baseline_hidden}
          {#each lines as line, i (line.key)}
            {#if line.baseline.position !== null}
              <div
                class="absolute -translate-x-full -translate-y-1/2 tabular-nums"
                style="left: {BASELINE_SCORE_WIDTH -
                  LABEL_GAP}px; top: {score_tops[i]}px"
              >
                <span class="sr-only">{line.name}:</span>
                {line.baseline.text}
              </div>
            {/if}
          {/each}
        {/if}

        {#if !candidate_hidden}
          {#each lines as line, i (line.key)}
            <div
              bind:clientHeight={label_heights[
                label_key(candidate.run_config_id, line)
              ]}
              class="absolute -translate-y-1/2"
              style="left: {plot_right + LABEL_GAP}px; top: {name_tops[
                i
              ]}px; width: {label_width}px"
            >
              {#if line.candidate.position !== null}
                <div
                  class="flex items-center gap-1.5 font-medium tabular-nums {score_class[
                    line.change
                  ]}"
                >
                  {#if line.change !== "none"}
                    <ChangeArrow change={line.change} />
                  {/if}
                  {line.candidate.text}
                  <span class="sr-only">
                    {change_text(line.change, confidence)}
                  </span>
                </div>
              {:else}
                <div class="text-gray-500">{line.candidate.text}</div>
              {/if}
              <div
                class="line-clamp-3 break-words text-gray-500 {is_compact
                  ? 'text-xs'
                  : ''}"
                title={line.name}
              >
                {line.name}
              </div>
            </div>
          {/each}
        {/if}
      </div>

      <div
        class="relative mt-3 h-10 font-medium {is_compact
          ? 'text-xs'
          : 'text-sm'}"
        aria-hidden="true"
      >
        {#each [{ series: baseline, x: BASELINE_SCORE_WIDTH, is_hidden: baseline_hidden }, { series: candidate, x: plot_right, is_hidden: candidate_hidden }] as end (end.series.run_config_id)}
          <div
            class="absolute line-clamp-2 -translate-x-1/2 break-words px-1 text-center {end.is_hidden
              ? 'text-gray-500'
              : ''}"
            style="left: {end.x}px; width: {Math.min(
              plot_width,
              2 * (axis_width + end.x),
            )}px"
            title={end.series.name}
          >
            {end.series.name}
          </div>
        {/each}
      </div>
    </div>
  {/each}
</div>
