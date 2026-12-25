<script lang="ts">
  import {
    format_target_units,
    type TargetType,
  } from "$lib/utils/compare/target"
  import { TARGET_SCALES } from "$lib/utils/compare/target_draft"

  export let target_type: TargetType
  /** Null parks the handle at the start, in grey. */
  export let units: number | null
  /** What the slider sets, for a screen reader. */
  export let label: string
  /** A score to mark on the track, in the slider's units. */
  export let mark: { name: string; units: number; text: string } | null = null
  export let on_change: (units: number) => void

  $: ({ min, max, markers } = TARGET_SCALES[target_type])
  $: is_pass_rate = target_type === "min_pass_rate"
  $: value = Math.min(Math.max(units ?? min, min), max)
  $: value_text =
    units === null
      ? "No target"
      : `${format_target_units(target_type, units)}${is_pass_rate ? "%" : " of 5"}`

  $: percent_of = (at: number) =>
    (100 * (Math.min(Math.max(at, min), max) - min)) / (max - min)

  /** Centers the mark's label on the mark, but keeps it inside the track. */
  function label_style(left: number): string {
    return `left: ${left}%; transform: translateX(clamp(${-left}cqw, -50%, calc(${100 - left}cqw - 100%)))`
  }
</script>

<div>
  <!-- The margins leave room at both ends for half a handle, or half a button. -->
  <div class={is_pass_rate ? "mx-2.5" : "mx-6"}>
    <div
      class="relative h-4 text-xs text-gray-500"
      style="container-type: inline-size"
    >
      {#if mark}
        <div
          class="absolute flex max-w-full gap-1 whitespace-nowrap"
          style={label_style(percent_of(mark.units))}
        >
          <span class="min-w-0 truncate" title={mark.name}>{mark.name}</span>
          <span class="flex-none">(default) {mark.text}</span>
        </div>
      {/if}
    </div>

    <div class="relative h-7">
      <!-- The browser's own slider takes the input, and the parts below draw it.
        It's wider than the track by one handle, so that its handle is centered
        where they draw it. -->
      <input
        type="range"
        class="range range-sm peer absolute -inset-x-2.5 top-1 w-[calc(100%+1.25rem)] opacity-0"
        aria-label={label}
        aria-valuetext={value_text}
        {min}
        {max}
        step="1"
        {value}
        on:input={(event) => on_change(event.currentTarget.valueAsNumber)}
      />
      <div
        class="pointer-events-none absolute inset-x-0 top-1/2 h-1.5 -translate-y-1/2 rounded-full bg-black/10"
      ></div>
      {#if units !== null}
        <div
          class="pointer-events-none absolute left-0 top-1/2 h-1.5 -translate-y-1/2 rounded-full bg-primary"
          style="width: {percent_of(value)}%"
        ></div>
      {/if}
      {#each markers as marker}
        <div
          class="pointer-events-none absolute top-1/2 h-1 w-1 -translate-x-1/2 -translate-y-1/2 rounded-full {units !==
            null && marker.units < units
            ? 'bg-base-100'
            : 'bg-gray-500'}"
          style="left: {percent_of(marker.units)}%"
        ></div>
      {/each}
      {#if mark}
        <div
          data-testid="score-mark"
          class="pointer-events-none absolute top-1/2 h-4 w-0.5 -translate-x-1/2 -translate-y-1/2 bg-base-content outline outline-2 outline-base-100"
          style="left: {percent_of(mark.units)}%"
        ></div>
      {/if}
      <div
        class="pointer-events-none absolute top-1/2 h-5 w-5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 bg-base-100 outline-2 outline-offset-2 outline-primary peer-focus-visible:outline {units ===
        null
          ? 'border-base-300'
          : 'border-primary'}"
        style="left: {percent_of(value)}%"
      ></div>
    </div>

    {#if !is_pass_rate}
      <div class="relative mt-1 h-8">
        {#each markers as marker}
          <button
            type="button"
            class="btn btn-sm absolute w-12 -translate-x-1/2 px-0 {marker.units ===
            units
              ? 'btn-secondary'
              : 'btn-outline'}"
            style="left: {percent_of(marker.units)}%"
            aria-pressed={marker.units === units}
            on:click={() => on_change(marker.units)}
          >
            {marker.label}
          </button>
        {/each}
      </div>
    {/if}
  </div>

  {#if is_pass_rate}
    <!-- 95% and 100% are too close on the track for buttons under their dots. -->
    <div class="mt-1 flex flex-wrap gap-2">
      {#each markers as marker}
        <button
          type="button"
          class="btn btn-sm flex-auto whitespace-nowrap {marker.units === units
            ? 'btn-secondary'
            : 'btn-outline'}"
          aria-pressed={marker.units === units}
          on:click={() => on_change(marker.units)}
        >
          {marker.label}
        </button>
      {/each}
    </div>
  {/if}
</div>
