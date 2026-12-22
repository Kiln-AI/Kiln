<script lang="ts">
  import { createEventDispatcher } from "svelte"
  import RunEvalButton, {
    type EvalRunState,
  } from "$lib/components/run_eval_button.svelte"
  import type { ComparisonRow } from "$lib/types"
  import InfoTooltip from "$lib/ui/info_tooltip.svelte"
  import {
    change_at,
    type Change,
    type Confidence,
  } from "$lib/utils/compare/compare_rows"
  import { format_score } from "$lib/utils/compare/score_format"
  import ScoreRangeBar from "./score_range_bar.svelte"

  export let row: ComparisonRow
  export let run_config_id: string
  export let is_baseline: boolean
  export let confidence: Confidence
  /** How a run started from this cell is going. */
  export let run_state: EvalRunState

  const dispatch = createEventDispatcher<{ run: void }>()

  const tint_class: Record<Change, string> = {
    better: "bg-compare-better-tint",
    worse: "bg-compare-worse-tint",
    none: "",
  }

  $: cell = row.cells[run_config_id]
  $: level = cell?.level ?? null
  $: percent_complete = cell?.percent_complete ?? 0
  $: change = change_at(row, run_config_id, confidence)

  $: n_excluded = cell?.n_excluded ?? 0
  $: n_cases = n_excluded + (level?.n ?? 0)

  function change_text(change: Change, confidence: Confidence): string {
    if (change === "none") return ""
    return confidence === "all" ? change : `significantly ${change}`
  }
</script>

<td class="border-b border-gray-100 {tint_class[change]}">
  {#if !cell}
    <!-- This run config's scores didn't load. -->
    <div class="text-center text-error">Error</div>
  {:else if percent_complete === 1}
    <div class="relative mx-auto flex w-fit items-center gap-3">
      <span class="w-11 font-medium tabular-nums">
        {level ? format_score(row.score_type, level.value) : "–"}
      </span>
      {#if level}
        {#if level.low !== null && level.high !== null}
          <span class="sr-only">
            Likely range {format_score(row.score_type, level.low)} to {format_score(
              row.score_type,
              level.high,
            )}
          </span>
        {/if}
        <ScoreRangeBar
          score_type={row.score_type}
          {level}
          {change}
          hollow={is_baseline}
        />
      {:else}
        <span class="w-24"></span>
      {/if}
      <!-- Always takes its space, so the bars line up down a column. -->
      <span class="w-3">
        {#if change !== "none"}
          <svg
            viewBox="0 0 12 10"
            fill="currentColor"
            aria-hidden="true"
            class={change === "better"
              ? "text-compare-better-dark"
              : "text-compare-worse-dark"}
          >
            <path d={change === "better" ? "M6 0l6 10H0z" : "M6 10L0 0h12z"} />
          </svg>
          <span class="sr-only">{change_text(change, confidence)}</span>
        {/if}
      </span>
      {#if n_excluded > 0}
        <span class="absolute left-full text-compare-caution">
          <InfoTooltip
            position="top"
            tooltip_text={`${n_excluded} of ${n_cases} cases were skipped and are not reflected in this score.`}
          />
        </span>
      {/if}
    </div>
  {:else}
    <div
      class="flex items-center justify-center gap-2 {percent_complete > 0
        ? 'flex-col gap-1'
        : ''}"
    >
      {#if percent_complete > 0}
        <div class="flex items-center font-medium text-compare-caution">
          Eval Incomplete
          {#if n_excluded > 0}
            <InfoTooltip
              position="top"
              tooltip_text={`${n_excluded} of ${n_cases} cases were skipped and are not reflected in this score.`}
            />
          {/if}
        </div>
      {:else}
        <div class="text-gray-500">Not run</div>
      {/if}
      <RunEvalButton
        eval_state={run_state}
        label={percent_complete > 0 ? "Run Eval" : "Run"}
        btn_size="xs"
        btn_primary={false}
        btn_grey={true}
        btn_class="!rounded-btn"
        on:click={() => dispatch("run")}
      />
    </div>
  {/if}
</td>
