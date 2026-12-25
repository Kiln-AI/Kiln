<script lang="ts">
  import { createEventDispatcher } from "svelte"
  import { fade } from "svelte/transition"
  import RunEvalButton, {
    type EvalRunState,
  } from "$lib/components/run_eval_button.svelte"
  import type { ComparisonRow } from "$lib/types"
  import Float from "$lib/ui/float.svelte"
  import InfoTooltip from "$lib/ui/info_tooltip.svelte"
  import {
    change_at,
    change_text,
    missing_score_text,
    type Change,
    type Confidence,
  } from "$lib/utils/compare/compare_rows"
  import { format_score } from "$lib/utils/compare/score_format"
  import {
    target_cell_text,
    under_target_text,
  } from "$lib/utils/compare/target"
  import ChangeArrow from "./change_arrow.svelte"
  import { baseline_column_class } from "./compare_column_head.svelte"
  import ScoreRangeBar from "./score_range_bar.svelte"

  export let row: ComparisonRow
  export let run_config_id: string
  export let is_baseline: boolean
  export let confidence: Confidence
  /** How a run started from this cell is going. */
  export let run_state: EvalRunState

  /** Names the cell in the table, to find it again after a run. */
  export let cell_id: string
  /** The row and the run config, for the button of a changed cell. */
  export let row_title: string
  export let run_config_name: string

  const dispatch = createEventDispatcher<{
    run: void
    show_cases: { change: Exclude<Change, "none"> }
  }>()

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

  $: target_text = cell ? target_cell_text(row, cell) : ""
  $: target_text_id = `${cell_id}::target`

  let is_hovered = false
  let is_button_focused = false
  /** The icon has a tooltip of its own, in the same place. */
  let is_on_skipped_icon = false
  $: shows_target_tooltip =
    target_text !== "" &&
    !is_on_skipped_icon &&
    (is_hovered || is_button_focused)

  // A click focuses the button too, which would keep the tooltip open after the
  // pointer has left.
  function on_button_focus(event: FocusEvent) {
    const button = event.currentTarget as HTMLElement
    is_button_focused = button.matches(":focus-visible")
  }
</script>

<td
  class="relative border-b border-gray-100 {is_baseline
    ? baseline_column_class
    : tint_class[change]}"
  data-cell={cell_id}
  on:mouseenter={() => (is_hovered = true)}
  on:mouseleave={() => (is_hovered = false)}
>
  {#if !cell}
    <div class="text-center text-error">{missing_score_text(cell)}</div>
  {:else if percent_complete === 1}
    <div class="relative mx-auto flex w-fit items-center gap-3">
      <span class="w-11 font-medium tabular-nums">
        {level
          ? format_score(row.score_type, level.value)
          : missing_score_text(cell)}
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
          target={row.target?.value ?? null}
          hollow={is_baseline}
        />
      {:else}
        <span class="w-24"></span>
      {/if}
      <!-- Always takes its space, so the bars line up down a column. -->
      <span class="w-3">
        {#if change !== "none"}
          <ChangeArrow {change} />
        {/if}
      </span>
      {#if n_excluded > 0}
        <!-- Above the button that covers a changed cell. -->
        <span
          class="absolute left-full z-[1] text-compare-caution"
          on:mouseenter={() => (is_on_skipped_icon = true)}
          on:mouseleave={() => (is_on_skipped_icon = false)}
        >
          <InfoTooltip
            position="top"
            tooltip_text={`${n_excluded} of ${n_cases} cases were skipped and are not reflected in this score.`}
          />
        </span>
      {/if}
      {#if row.target && cell.under_target}
        <!-- Takes no space, so the row is as high as one that meets its target. -->
        <span
          class="absolute left-0 top-full whitespace-nowrap text-xs font-semibold text-gray-700"
        >
          {under_target_text(row.target)}
        </span>
      {/if}
      {#if target_text}
        <span id={target_text_id} class="sr-only">{target_text}</span>
      {/if}
      {#if shows_target_tooltip}
        <Float placement="top" offset_px={8} role="none">
          <!-- The screen reader text above says the same. -->
          <div
            in:fade={{ delay: 150, duration: 75 }}
            class="pointer-events-none w-max max-w-72 whitespace-normal rounded-md bg-stone-200 px-3 py-2 text-center text-sm shadow-lg"
            data-testid="target-tooltip"
            aria-hidden="true"
          >
            {target_text}
          </div>
        </Float>
      {/if}
    </div>
    {#if change !== "none"}
      <button
        type="button"
        class="absolute inset-0 h-full w-full transition hover:bg-black/5 focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-base-content"
        aria-label={`${row_title}, ${run_config_name}: ${change_text(change, confidence)}. Show the cases that changed.`}
        aria-describedby={target_text ? target_text_id : undefined}
        on:focus={on_button_focus}
        on:blur={() => (is_button_focused = false)}
        on:click={() => dispatch("show_cases", { change })}
      ></button>
    {/if}
  {:else}
    <div
      class="flex items-center justify-center gap-2 {percent_complete > 0
        ? 'flex-col gap-1'
        : ''}"
    >
      {#if percent_complete > 0}
        <div class="flex items-center font-medium text-compare-caution">
          {missing_score_text(cell)}
          {#if n_excluded > 0}
            <InfoTooltip
              position="top"
              tooltip_text={`${n_excluded} of ${n_cases} cases were skipped and are not reflected in this score.`}
            />
          {/if}
        </div>
      {:else}
        <div class="text-gray-500">{missing_score_text(cell)}</div>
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
