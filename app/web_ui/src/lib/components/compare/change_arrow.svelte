<script lang="ts">
  import type { Change } from "$lib/utils/compare/compare_rows"

  export let change: Exclude<Change, "none">
</script>

<!-- Up is better, even for a score where lower is better. -->
<svg
  viewBox="0 0 12 10"
  fill="currentColor"
  aria-hidden="true"
  class="w-3 flex-none {change === 'better'
    ? 'text-compare-better-dark'
    : 'text-compare-worse-dark'}"
>
  <path d={change === "better" ? "M6 0l6 10H0z" : "M6 10L0 0h12z"} />
</svg>
