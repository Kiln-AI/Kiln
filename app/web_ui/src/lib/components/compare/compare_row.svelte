<script lang="ts">
  import { createEventDispatcher } from "svelte"
  import { goto } from "$app/navigation"
  import type { ComparisonRow, Eval } from "$lib/types"
  import CloseIcon from "$lib/ui/icons/close_icon.svelte"
  import EditIcon from "$lib/ui/icons/edit_icon.svelte"
  import type { ChangedResult } from "$lib/utils/compare/changed_cases"
  import type { Confidence } from "$lib/utils/compare/compare_rows"
  import { eval_add_data_link } from "$lib/utils/eval_add_data"
  import { eval_split } from "$lib/utils/eval_splits"
  import { formatPriority } from "$lib/utils/formatters"
  import CompareCell from "./compare_cell.svelte"
  import {
    run_key,
    type CompareRun,
    type RunStates,
  } from "./compare_runs.svelte"

  export let project_id: string
  export let task_id: string
  export let row: ComparisonRow
  export let run_config_ids: string[]
  export let run_config_names: Record<string, string>
  export let baseline_id: string | null
  export let confidence: Confidence
  export let evaluator: Eval | null
  /** Whether the eval has other scores, so its name alone isn't enough. */
  export let show_score_name: boolean
  /** The rows of an eval show the same run, which fills in all its scores. */
  export let run_states: RunStates

  const dispatch = createEventDispatcher<{
    hide_eval: { eval_id: string }
    rename_score: { eval_id: string; score_key: string }
    run: { run: CompareRun; cell_id: string }
    show_cases: ChangedResult
  }>()

  $: title = show_score_name
    ? `${row.eval_name}: ${row.score_name}`
    : row.eval_name

  const icon_button_class =
    "flex h-6 w-6 items-center justify-center rounded-full text-gray-500 transition hover:bg-base-300/50 hover:text-base-content"

  function open_judges() {
    const eval_url = `/specs/${project_id}/${task_id}/${row.spec_id ?? "legacy"}/${row.eval_id}`
    goto(
      evaluator?.template === "rag"
        ? `${eval_url}/compare_run_configs`
        : `${eval_url}/eval_configs`,
    )
  }
</script>

<tr class="group">
  <th
    scope="row"
    class="sticky left-0 z-10 border-b border-gray-100 bg-gray-50 py-2.5 pl-6 pr-2 font-normal"
  >
    <div class="flex items-center gap-2">
      <div class="min-w-0 flex-1">
        <div class="break-words">
          {row.eval_name}{#if show_score_name}:
            <span class="font-medium">{row.score_name}</span>
          {/if}
        </div>
        <div class="mt-0.5 text-xs text-gray-500">
          {row.dataset_size}
          {row.dataset_size === 1 ? "case" : "cases"}
        </div>
      </div>
      <button
        type="button"
        class="{icon_button_class} -mr-2 flex-none opacity-0 focus-visible:opacity-100 group-hover:opacity-100"
        aria-label={`Rename score ${row.score_name}`}
        title="Rename score"
        on:click={() =>
          dispatch("rename_score", {
            eval_id: row.eval_id,
            score_key: row.score_key,
          })}
      >
        <span class="h-3.5 w-3.5"><EditIcon /></span>
      </button>
      <button
        type="button"
        class="{icon_button_class} flex-none"
        aria-label={`Hide ${row.eval_name}`}
        title="Hide this eval"
        on:click={() => dispatch("hide_eval", { eval_id: row.eval_id })}
      >
        <span class="h-3.5 w-3.5"><CloseIcon /></span>
      </button>
    </div>
  </th>
  <td class="border-b border-gray-100 bg-gray-50 text-center text-gray-500">
    {formatPriority(row.priority)}
  </td>

  {#if row.dataset_size === 0 || !row.eval_config_id}
    <td colspan={run_config_ids.length} class="border-b border-gray-100 py-2">
      <div
        class="flex items-center justify-center gap-2 text-center text-gray-500"
      >
        {#if row.dataset_size > 0}
          Select a default judge to run evals
          <button type="button" class="btn btn-xs" on:click={open_judges}>
            Select Judge
          </button>
        {:else if eval_split(evaluator, "test")?.source === "eval_input"}
          No eval data. This eval's data is created by the eval builder.
        {:else}
          No eval data
          <button
            type="button"
            class="btn btn-xs"
            on:click={() =>
              goto(eval_add_data_link(project_id, task_id, row.eval_id))}
          >
            Add Eval Data
          </button>
        {/if}
      </div>
    </td>
  {:else}
    {#each run_config_ids as id (id)}
      {@const cell_id = `${row.eval_id}::${row.score_key}::${id}`}
      <CompareCell
        {row}
        run_config_id={id}
        is_baseline={id === baseline_id}
        {confidence}
        run_state={run_states[run_key(row.eval_id, id)] ?? "not_started"}
        {cell_id}
        row_title={title}
        run_config_name={run_config_names[id] ?? id}
        on:run={() =>
          dispatch("run", {
            run: {
              eval_id: row.eval_id,
              run_config_id: id,
              eval_config_id: row.eval_config_id,
            },
            cell_id,
          })}
        on:show_cases={(event) =>
          dispatch("show_cases", {
            row,
            title,
            candidate_id: id,
            change: event.detail.change,
          })}
      />
    {/each}
  {/if}
</tr>
