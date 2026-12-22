<script lang="ts">
  import type { Change } from "$lib/utils/compare/compare_rows"

  export let change: Exclude<Change, "none">
  /** For a plain number such as a cost, where down can be better. */
  export let direction: "up" | "down" | null = null

  // For a score, up is better, even when a lower score is the better one.
  $: is_up = direction ? direction === "up" : change === "better"
</script>

<svg
  viewBox="0 0 12 10"
  fill="currentColor"
  aria-hidden="true"
  class="w-3 flex-none {change === 'better'
    ? 'text-compare-better-dark'
    : 'text-compare-worse-dark'}"
>
  <path d={is_up ? "M6 0l6 10H0z" : "M6 10L0 0h12z"} />
</svg>
