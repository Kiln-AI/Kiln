<script lang="ts">
  import { createEventDispatcher, tick } from "svelte"
  import type { Task } from "$lib/types"
  import FancySelect from "$lib/ui/fancy_select.svelte"
  import type { OptionGroup } from "$lib/ui/fancy_select_types"
  import FloatingMenu from "$lib/ui/floating_menu.svelte"
  import type { FloatingMenuItem } from "$lib/ui/floating_menu_types"
  import InfoTooltip from "$lib/ui/info_tooltip.svelte"
  import type { Confidence, TagCount } from "$lib/utils/compare/compare_rows"
  import { MAX_COLUMNS, MIN_COLUMNS } from "$lib/utils/compare/compare_url"
  import {
    add_slot,
    pick_slot,
    remove_slot,
    type ConfigSlot,
  } from "$lib/utils/compare/config_slots"
  import {
    evals_choice,
    OFFERED_LEVEL,
    OFFERED_LEVEL_P_VALUE,
    pick_evals,
    tag_choice,
    type EvalsFilter,
  } from "$lib/utils/compare/evals_filter"
  import { plural } from "$lib/utils/plural"
  import CompareConfigSelect from "./compare_config_select.svelte"

  export let project_id: string
  /** Null while it loads. The header only shows its layout until then. */
  export let task: Task | null
  export let slots: ConfigSlot[]
  export let view_tag: string | null
  export let confidence: Confidence
  export let tags: TagCount[]
  export let hidden_evals: { eval_id: string; name: string }[]

  const dispatch = createEventDispatcher<{
    filter: EvalsFilter
    create_run_config: { slot_key: number }
    show_eval: { eval_id: string }
    show_all_evals: void
  }>()

  const filter_info = `We suggest filtering to only evals with statistically significant changes.

Uses the mid-p McNemar test for pass/fail scores and the mid-p signed-rank test for five-star scores. A change is significant when p\u00a0<\u00a0${OFFERED_LEVEL_P_VALUE}.`

  function ids_of_others(slots: ConfigSlot[], key: number): string[] {
    return slots.flatMap((slot) =>
      slot.key !== key && slot.run_config_id ? [slot.run_config_id] : [],
    )
  }

  $: baseline = slots[0]

  function pick(slot: ConfigSlot, run_config_id: string) {
    slots = pick_slot(slots, slot.key, run_config_id)
  }

  function create(slot: ConfigSlot) {
    dispatch("create_run_config", { slot_key: slot.key })
  }

  let selectors: HTMLElement
  let add_button: HTMLButtonElement | null = null

  /** Focus moves to the selector that takes its place, or to + Config. */
  async function remove_candidate(index: number) {
    slots = remove_slot(slots, slots[index].key)
    await tick()
    const next =
      selectors.querySelectorAll<HTMLElement>('[role="listbox"]')[index]
    ;(next ?? add_button)?.focus()
  }

  let picked_evals = evals_choice({ view_tag, confidence })
  $: picked_evals = evals_choice({ view_tag, confidence })
  let filters_unmeasurable = confidence !== "all"
  $: filters_unmeasurable = confidence !== "all"

  $: evals_options = [
    {
      label: "Measurable Change",
      options: [
        {
          label: "Changed",
          value: "changed",
          description:
            "Filter to evals showing statistically significant changes",
        },
        {
          label: "All",
          value: "all",
          description:
            "Shows all evals, even if changes are not statistically significant",
        },
      ],
    },
    ...(tags.length > 0
      ? [
          {
            label: "Eval Tags",
            options: tags.map(({ tag, n_evals }) => ({
              label: tag,
              value: tag_choice(tag),
              badge: plural(n_evals, "eval"),
            })),
          },
        ]
      : []),
  ] satisfies OptionGroup[]

  const unmeasurable_options: OptionGroup[] = [
    {
      options: [
        {
          label: "On",
          value: true,
          description:
            "Filter to only evals with statistically significant changes",
        },
        {
          label: "Off",
          value: false,
          description: "No filter for statistical significance",
        },
      ],
    },
  ]

  $: hidden_eval_items = [
    { label: "Show Eval", header: true },
    ...hidden_evals.map(({ eval_id, name }) => ({
      label: name,
      onclick: () => dispatch("show_eval", { eval_id }),
    })),
    ...(hidden_evals.length > 1
      ? [
          {
            label: "Show All",
            divider_before: true,
            onclick: () => dispatch("show_all_evals"),
          },
        ]
      : []),
  ] satisfies FloatingMenuItem[]
</script>

<div
  class="flex flex-col gap-5 rounded-lg border p-5 lg:flex-row"
  inert={task === null}
>
  <div
    bind:this={selectors}
    class="flex min-w-0 flex-1 flex-wrap content-start gap-x-2"
  >
    <div class="flex max-w-full items-end gap-2 self-start">
      {#key baseline.key}
        <CompareConfigSelect
          {project_id}
          {task}
          label="Baseline"
          run_config_id={baseline.run_config_id}
          in_use_run_config_ids={ids_of_others(slots, baseline.key)}
          on:pick={(event) => pick(baseline, event.detail.run_config_id)}
          on:create={() => create(baseline)}
        />
      {/key}
      <span
        class="flex h-8 items-center whitespace-nowrap text-xs text-gray-500"
      >
        compared with
      </span>
    </div>
    <!-- The padding is as high as the baseline's label, which the candidates
         don't have. It's also the gap when they go under the baseline, in a
         window too narrow for both. -->
    <div class="flex flex-1 basis-48 flex-wrap items-end gap-x-2 gap-y-1 pt-4">
      {#each slots.slice(1) as slot, i (slot.key)}
        <CompareConfigSelect
          {project_id}
          {task}
          label={`Candidate ${i + 1}`}
          hide_label={true}
          run_config_id={slot.run_config_id}
          in_use_run_config_ids={ids_of_others(slots, slot.key)}
          open_on_mount={slot.open_on_mount}
          removable={slots.length > MIN_COLUMNS || slot.run_config_id !== null}
          on:pick={(event) => pick(slot, event.detail.run_config_id)}
          on:create={() => create(slot)}
          on:remove={() => remove_candidate(i + 1)}
        />
      {/each}
      {#if slots.length < MAX_COLUMNS}
        <button
          bind:this={add_button}
          type="button"
          class="btn btn-sm mt-1"
          on:click={() => (slots = add_slot(slots))}
        >
          + Config
        </button>
      {/if}
    </div>
  </div>

  <div
    class="flex-none border-t pt-4 lg:border-l lg:border-t-0 lg:pl-5 lg:pt-0"
  >
    <div class="flex items-center pb-1 text-gray-500">
      <span class="text-xs font-medium">Filter</span>
      <!-- As high as the title, so the icon doesn't push the select down. -->
      <div class="flex h-4 items-center">
        <InfoTooltip tooltip_text={filter_info} position="top" />
      </div>
    </div>
    <div class="flex flex-wrap gap-2 lg:flex-col">
      <div
        class="w-52"
        on:change={() =>
          dispatch(
            "filter",
            pick_evals({ view_tag, confidence }, picked_evals),
          )}
      >
        <FancySelect
          aria_label="Evals"
          selected_prefix="Evals:"
          options={evals_options}
          bind:selected={picked_evals}
          unlisted_value_label={() => view_tag}
          select_class="select-sm"
        />
      </div>
      {#if view_tag !== null}
        <div
          class="w-52"
          on:change={() =>
            dispatch("filter", {
              view_tag,
              confidence: filters_unmeasurable ? OFFERED_LEVEL : "all",
            })}
        >
          <FancySelect
            aria_label="Filter Unmeasurable"
            selected_prefix="Filter Unmeasurable:"
            options={unmeasurable_options}
            bind:selected={filters_unmeasurable}
            select_class="select-sm"
          />
        </div>
      {/if}
      {#if hidden_evals.length > 0}
        <FloatingMenu items={hidden_eval_items} width="w-72" scrollable={true}>
          <button slot="trigger" type="button" class="btn btn-sm w-52">
            Hidden Evals ({hidden_evals.length})
          </button>
        </FloatingMenu>
      {/if}
    </div>
  </div>
</div>
