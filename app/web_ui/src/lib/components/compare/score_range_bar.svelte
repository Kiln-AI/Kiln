<script lang="ts">
  import type { ComparisonCell, TaskOutputRatingType } from "$lib/types"
  import type { Change } from "$lib/utils/compare/compare_rows"
  import { score_position } from "$lib/utils/compare/score_format"

  export let score_type: TaskOutputRatingType
  export let level: NonNullable<ComparisonCell["level"]>
  export let change: Change = "none"
  /** A hollow dot marks the baseline. */
  export let hollow: boolean = false

  const band_class: Record<Change, string> = {
    better: "bg-compare-better-band",
    worse: "bg-compare-worse-band",
    none: "bg-compare-none-band",
  }
  const dot_class: Record<Change, string> = {
    better: "bg-compare-better-dark",
    worse: "bg-compare-worse-dark",
    none: "bg-compare-none-dark",
  }

  $: low = level.low === null ? null : score_position(score_type, level.low)
  $: high = level.high === null ? null : score_position(score_type, level.high)
  $: value = score_position(score_type, level.value)
</script>

<!-- The score and its range are given as text beside the bar. -->
<div class="relative h-3 w-24" aria-hidden="true">
  <div
    class="absolute inset-x-0 top-1/2 h-0.5 -translate-y-1/2 rounded-full bg-black/10"
  ></div>
  {#if low !== null && high !== null}
    <div
      data-testid="score-range"
      class="absolute top-1/2 h-[5px] -translate-y-1/2 rounded-full opacity-50 {band_class[
        change
      ]}"
      style="left: {low * 100}%; width: {(high - low) * 100}%"
    ></div>
  {/if}
  <div
    data-testid="score-dot"
    class="absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full {hollow
      ? 'border-2 border-compare-none-dark bg-base-100'
      : `border border-base-100 ${dot_class[change]}`}"
    style="left: {value * 100}%"
  ></div>
</div>
