<script lang="ts">
  import { tick } from "svelte"
  import Warning from "$lib/ui/warning.svelte"
  import { format_score } from "$lib/utils/compare/score_format"
  import {
    format_target_units,
    TARGET_MEASURES,
    target_helper_text,
    target_units,
  } from "$lib/utils/compare/target"
  import {
    draft_error,
    draft_target,
    draft_units,
    set_draft_text,
    set_draft_units,
    type TargetDraft,
  } from "$lib/utils/compare/target_draft"
  import ScoreTargetSlider from "./score_target_slider.svelte"

  export let draft: TargetDraft
  export let n_test_cases: number | null
  /** The task's default run config, and its score. Null when it has none. */
  export let default_run_config: { name: string; score: number } | null = null
  /** Names the score in the heading, when the dialog has several. */
  export let show_score_name: boolean = false
  /** Puts "Remove target" beside the value. Otherwise the dialog has it. */
  export let show_remove: boolean = false

  let value_input: HTMLInputElement | null = null
  const id = "score_target_" + Math.random().toString(36)

  $: measure = TARGET_MEASURES[draft.target_type]
  $: heading = show_score_name
    ? `${draft.score_name}: ${measure.toLowerCase()}`
    : measure
  $: is_pass_rate = draft.target_type === "min_pass_rate"
  $: units = draft_units(draft)
  $: error = draft_error(draft)
  $: is_empty = draft.text.trim() === ""
  $: mark = default_run_config && {
    name: default_run_config.name,
    text: format_score(draft.score_type, default_run_config.score),
    units: target_units({
      type: draft.target_type,
      value: default_run_config.score,
    }),
  }

  function input_width(text: string): number {
    if (text.trim() === "") return 6
    // Digits are 1ch wide and a point is about half as wide.
    return text.length - (text.includes(".") ? 0.5 : 0)
  }

  /** Clears the target. The clicked button is gone after it, so focus moves on. */
  export async function clear() {
    draft = set_draft_text(draft, "")
    await tick()
    value_input?.focus()
  }

  function tidy_text() {
    if (units !== null && !error) {
      draft = {
        ...draft,
        text: format_target_units(draft.target_type, units),
      }
    }
  }
</script>

<div>
  <div class="text-sm font-medium">{heading}</div>
  {#if draft.unreadable === "kept"}
    <div class="mt-2 flex flex-col gap-3">
      <Warning
        warning_message="This target was set by a newer version of Kiln, or is not valid."
        warning_color="gray"
        warning_icon="info"
      />
      <div class="flex gap-2">
        <button type="button" class="btn btn-sm" on:click={clear}>
          Remove target
        </button>
        <button type="button" class="btn btn-sm" on:click={clear}>
          Set a new target
        </button>
      </div>
    </div>
  {:else}
    <div class="flex items-center justify-between gap-4">
      <div
        class="flex items-baseline gap-1 border-b {error
          ? 'border-error'
          : is_empty
            ? 'border-transparent focus-within:border-primary'
            : 'border-gray-300 focus-within:border-primary'}"
      >
        <input
          bind:this={value_input}
          type="text"
          inputmode={is_pass_rate ? "numeric" : "decimal"}
          class="bg-transparent text-4xl font-medium tabular-nums outline-none placeholder:text-gray-400"
          style="width: {input_width(draft.text)}ch"
          placeholder="None"
          aria-label={heading}
          aria-invalid={error !== null}
          aria-describedby="{id}_helper"
          autocomplete="off"
          maxlength="6"
          value={draft.text}
          on:input={(event) =>
            (draft = set_draft_text(draft, event.currentTarget.value))}
          on:change={tidy_text}
        />
        {#if !is_empty}
          <span class="text-lg text-gray-500"
            >{is_pass_rate ? "%" : "of 5"}</span
          >
        {/if}
      </div>
      {#if show_remove && !is_empty}
        <button
          type="button"
          class="link flex-none text-sm text-gray-500"
          aria-label="Remove target for {draft.score_name}"
          on:click={clear}
        >
          Remove target
        </button>
      {/if}
    </div>
    <div class="mt-3">
      <ScoreTargetSlider
        target_type={draft.target_type}
        units={error ? null : units}
        label={heading}
        {mark}
        on_change={(new_units) => (draft = set_draft_units(draft, new_units))}
      />
    </div>
    <div
      id="{id}_helper"
      class="mt-3 min-h-5 text-sm {error ? 'text-error' : 'text-gray-500'}"
      aria-live="polite"
    >
      {error ?? target_helper_text(draft_target(draft), n_test_cases)}
    </div>
  {/if}
</div>
