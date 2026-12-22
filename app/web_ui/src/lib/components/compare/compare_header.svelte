<script lang="ts">
  import { createEventDispatcher, tick } from "svelte"
  import type { Task } from "$lib/types"
  import FloatingMenu from "$lib/ui/floating_menu.svelte"
  import type { FloatingMenuItem } from "$lib/ui/floating_menu_types"
  import type { Confidence, TagCount } from "$lib/utils/compare/compare_rows"
  import { MAX_COLUMNS, MIN_COLUMNS } from "$lib/utils/compare/compare_url"
  import {
    add_slot,
    pick_slot,
    remove_slot,
    type ConfigSlot,
  } from "$lib/utils/compare/config_slots"
  import CompareConfigSelect from "./compare_config_select.svelte"

  export let project_id: string
  export let task: Task
  export let slots: ConfigSlot[]
  export let confidence: Confidence
  export let view_tag: string | null
  export let tags: TagCount[]
  export let hidden_evals: { eval_id: string; name: string }[]

  const dispatch = createEventDispatcher<{
    view: { tag: string | null }
    create_run_config: { slot_key: number }
    show_eval: { eval_id: string }
    show_all_evals: void
  }>()

  const confidence_levels: { value: Confidence; label: string }[] = [
    { value: "high", label: "High" },
    { value: "medium", label: "Medium" },
    { value: "all", label: "All" },
  ]

  function ids_of_others(slots: ConfigSlot[], key: number): string[] {
    return slots.flatMap((slot) =>
      slot.key !== key && slot.run_config_id ? [slot.run_config_id] : [],
    )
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

  $: view_items = [
    {
      label: "Changes (default)",
      active: view_tag === null,
      onclick: () => dispatch("view", { tag: null }),
    },
    ...(tags.length > 0
      ? [{ label: "Eval tags", header: true, divider_before: true }]
      : []),
    ...tags.map(({ tag, n_evals }) => ({
      label: tag,
      note: `· ${n_evals} ${n_evals === 1 ? "eval" : "evals"}`,
      active: view_tag === tag,
      onclick: () => dispatch("view", { tag }),
    })),
  ] satisfies FloatingMenuItem[]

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

<div class="flex flex-col gap-5 rounded-lg border p-5 lg:flex-row">
  <div
    bind:this={selectors}
    class="flex flex-1 flex-wrap content-start items-end gap-x-2 gap-y-4"
  >
    {#each slots as slot, i (slot.key)}
      <CompareConfigSelect
        {project_id}
        {task}
        label={i === 0 ? "Baseline" : `Candidate ${i}`}
        run_config_id={slot.run_config_id}
        in_use_run_config_ids={ids_of_others(slots, slot.key)}
        open_on_mount={slot.open_on_mount}
        removable={i > 0 &&
          (slots.length > MIN_COLUMNS || slot.run_config_id !== null)}
        on:pick={(event) =>
          (slots = pick_slot(slots, slot.key, event.detail.run_config_id))}
        on:create={() => dispatch("create_run_config", { slot_key: slot.key })}
        on:remove={() => remove_candidate(i)}
      />
      {#if i === 0}
        <span class="flex h-8 items-center text-sm text-gray-500">
          compared with
        </span>
      {/if}
    {/each}
    {#if slots.length < MAX_COLUMNS}
      <button
        bind:this={add_button}
        type="button"
        class="btn btn-sm"
        on:click={() => (slots = add_slot(slots))}
      >
        + Config
      </button>
    {/if}
  </div>

  <div
    class="flex flex-none flex-col items-start gap-2 border-t pt-4 lg:border-l lg:border-t-0 lg:pl-5 lg:pt-0"
  >
    <div>
      <div class="pb-1 text-xs font-medium text-gray-500">Confidence</div>
      <div class="join w-48" role="group" aria-label="Confidence">
        {#each confidence_levels as level (level.value)}
          <button
            type="button"
            class="btn join-item btn-sm flex-1 {confidence === level.value
              ? 'btn-secondary'
              : 'btn-outline'}"
            aria-pressed={confidence === level.value}
            on:click={() => (confidence = level.value)}
          >
            {level.label}
          </button>
        {/each}
      </div>
    </div>
    <FloatingMenu items={view_items} width="w-60" scrollable={true}>
      <button
        slot="trigger"
        type="button"
        class="btn btn-sm w-48 flex-nowrap justify-start"
      >
        <span class="font-normal leading-normal text-gray-500">View</span>
        <span class="min-w-0 flex-1 truncate text-left leading-normal">
          {view_tag === null ? "Changes" : `Tag: ${view_tag}`}
        </span>
        <svg
          class="h-3 w-3 flex-none"
          viewBox="0 0 12 12"
          fill="none"
          stroke="currentColor"
          stroke-width="1.5"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="M2 4l4 4 4-4" />
        </svg>
      </button>
    </FloatingMenu>
    {#if hidden_evals.length > 0}
      <FloatingMenu items={hidden_eval_items} width="w-72" scrollable={true}>
        <button slot="trigger" type="button" class="btn btn-sm w-48">
          Hidden Evals ({hidden_evals.length})
        </button>
      </FloatingMenu>
    {/if}
  </div>
</div>
