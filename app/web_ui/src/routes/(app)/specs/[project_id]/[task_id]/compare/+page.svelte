<script lang="ts">
  import AppPage from "../../../../app_page.svelte"
  import { onMount, tick } from "svelte"
  import { goto } from "$app/navigation"
  import { page } from "$app/stores"
  import { agentInfo } from "$lib/agent"
  import ChangedCasesDialog from "$lib/components/compare/changed_cases_dialog.svelte"
  import CompareChartCard from "$lib/components/compare/compare_chart_card.svelte"
  import CompareMetricsCard from "$lib/components/compare/compare_metrics_card.svelte"
  import CompareHeader from "$lib/components/compare/compare_header.svelte"
  import CompareTable from "$lib/components/compare/compare_table.svelte"
  import EvalDataLoader from "$lib/components/compare/eval_data_loader.svelte"
  import ScoreDisplayNameDialog from "$lib/components/score_display_name_dialog.svelte"
  import {
    get_task_composite_id,
    load_available_models,
    load_model_info,
    load_task,
    model_info,
  } from "$lib/stores"
  import {
    load_task_prompts,
    prompts_by_task_composite_id,
  } from "$lib/stores/prompts_store"
  import {
    create_run_config_comparison,
    type ComparisonSelection,
  } from "$lib/stores/run_config_comparison"
  import {
    create_run_config_eval_scores,
    type EvalScoresState,
  } from "$lib/stores/run_config_eval_scores"
  import {
    load_task_run_configs,
    run_configs_by_task_composite_id,
  } from "$lib/stores/run_configs_store"
  import { create_task_evals } from "$lib/stores/task_evals"
  import type { ComparisonRow, Eval, Spec, Task } from "$lib/types"
  import CreateNewRunConfigDialog from "$lib/ui/run_config_component/create_new_run_config_dialog.svelte"
  import {
    tag_counts,
    visible_rows,
    type Confidence,
  } from "$lib/utils/compare/compare_rows"
  import {
    read_compare_url,
    write_compare_url,
    type CompareUrlState,
  } from "$lib/utils/compare/compare_url"
  import {
    reset_slot,
    slots_from_ids,
    type ConfigSlot,
  } from "$lib/utils/compare/config_slots"
  import { rows_from_eval_scores } from "$lib/utils/compare/eval_scores"
  import { createKilnError, KilnError } from "$lib/utils/error_handlers"
  import type { EvalSplitName } from "$lib/utils/eval_splits"
  import {
    experiment_lineage_link,
    run_configs_breadcrumb,
  } from "$lib/utils/link_builder"
  import { retry_comparison, retry_scores } from "./retry_comparison"

  $: project_id = $page.params.project_id!
  $: task_id = $page.params.task_id!
  // Links in old chats, reports and Harness Tuner versions have from=optimize.
  $: breadcrumbs = ["run_configs", "optimize"].includes(
    $page.url.searchParams.get("from") ?? "",
  )
    ? [run_configs_breadcrumb(project_id, task_id)]
    : [{ label: "Evals", href: `/specs/${project_id}/${task_id}` }]

  // The page's own state. All of it is in the URL.
  const from_url = read_compare_url($page.url.searchParams)
  let slots = slots_from_ids(from_url.run_config_ids)
  let confidence: Confidence = from_url.confidence
  let selected_view_tag: string | null = from_url.view_tag
  let hidden_eval_ids: string[] = from_url.hidden_eval_ids
  let x_axis: string | null = from_url.x_axis
  let y_axis: string | null = from_url.y_axis
  let x_log: boolean = from_url.x_log
  let y_log: boolean = from_url.y_log

  /** The task and its run configs, without which nothing can be compared. */
  let loading = true
  let error: KilnError | null = null
  let task: Task | null = null

  const comparison = create_run_config_comparison(
    $page.params.project_id!,
    $page.params.task_id!,
  )
  const eval_scores = create_run_config_eval_scores(
    $page.params.project_id!,
    $page.params.task_id!,
  )

  // Without them, the table has no links to the evals. The rest of it works.
  const task_evals = create_task_evals(
    $page.params.project_id!,
    $page.params.task_id!,
  )
  const { evals: eval_list, specs: spec_list } = task_evals
  $: evals = $eval_list.data ?? []
  $: specs = $spec_list.data ?? []

  $: composite_id = get_task_composite_id(project_id, task_id)
  $: run_configs = $run_configs_by_task_composite_id[composite_id] ?? []
  $: run_config_ids = run_configs.flatMap((config) => config.id ?? [])
  $: prompts = $prompts_by_task_composite_id[composite_id] ?? null

  onMount(async () => {
    // Wait for the page params to load.
    await tick()
    // Only Compare Overview needs these, and the scores of a failed comparison,
    // so nothing else waits for them.
    task_evals.load_specs()
    try {
      const [loaded_task] = await Promise.all([
        load_task(project_id, task_id),
        load_task_run_configs(project_id, task_id),
        load_model_info(),
        load_task_prompts(project_id, task_id),
        load_available_models(),
        task_evals.load_evals(),
      ])
      if (!loaded_task) {
        throw new Error("Task not found")
      }
      task = loaded_task
      check_slots(task)
    } catch (e) {
      error = createKilnError(e)
    } finally {
      loading = false
    }
  })

  /** Empties the slots of unknown run configs, and fills in the default. */
  function check_slots(task: Task) {
    const known_ids = new Set(run_configs.map((config) => config.id))
    for (const { key, run_config_id } of slots) {
      if (run_config_id !== null && !known_ids.has(run_config_id)) {
        slots = reset_slot(slots, key, null)
      }
    }
    const default_id = task.default_run_config_id ?? null
    if (
      known_ids.has(default_id) &&
      slots.every((slot) => slot.run_config_id === null)
    ) {
      slots = reset_slot(slots, slots[0].key, default_id)
    }
  }

  $: if (!loading && !error) {
    update_url({
      run_config_ids: slots.map((slot) => slot.run_config_id),
      hidden_eval_ids,
      confidence,
      view_tag: selected_view_tag,
      x_axis,
      y_axis,
      x_log,
      y_log,
    })
  }

  function update_url(state: CompareUrlState) {
    const current = $page.url.searchParams
    const next = write_compare_url(current, state).toString()
    if (next !== current.toString()) {
      goto(`${$page.url.pathname}?${next}`, {
        replaceState: true,
        noScroll: true,
        keepFocus: true,
      })
    }
  }

  $: selection = selection_from(slots)
  // A string, so that adding an empty slot doesn't request the same comparison.
  $: selection_key = [selection.baseline_id, ...selection.candidate_ids].join()
  $: if (!loading && !error) load_comparison(selection_key)
  $: if (!loading && !error) eval_scores.load(run_config_ids)

  function selection_from(slots: ConfigSlot[]): ComparisonSelection {
    return {
      baseline_id: slots[0].run_config_id,
      candidate_ids: slots
        .slice(1)
        .flatMap((slot) => (slot.run_config_id ? [slot.run_config_id] : [])),
    }
  }

  function load_comparison(_: string) {
    comparison.load(selection)
  }

  function reload_scores(run_config_ids: string[]) {
    comparison.refresh()
    run_config_ids.forEach((id) => eval_scores.reload(id))
  }

  let retrying = false

  async function retry() {
    retrying = true
    await retry_comparison(selection, comparison, eval_scores, task_evals)
    retrying = false
    compare_table?.focus_after_retry()
  }

  $: comparison_error = $comparison.result?.error ?? null

  let specs_settled = false
  $: if ($spec_list.data || $spec_list.error) specs_settled = true
  // For the eval tags that the comparison would have.
  $: needs_specs = comparison_error !== null && !specs_settled

  // New scores for the run configs shown don't count: they replace the old ones
  // in place.
  $: loading_eval_data =
    loading ||
    retrying ||
    $comparison.loading ||
    needs_specs ||
    run_config_ids.some(
      (id) => !$eval_scores.scores[id] && !$eval_scores.errors[id],
    )
  let has_eval_data = false
  $: if (!loading_eval_data) has_eval_data = true

  // The page shows what loaded last. If its comparison failed, that's plain
  // scores.
  $: shown = $comparison.result ?? { baseline_id: null, candidate_ids: [] }
  $: shown_ids = [
    ...(shown.baseline_id ? [shown.baseline_id] : []),
    ...shown.candidate_ids,
  ]
  $: all_rows = comparison_error
    ? plain_rows(shown_ids, $eval_scores, evals, specs)
    : $comparison.result?.rows ?? null
  $: tags = tag_counts(all_rows ?? [], hidden_eval_ids)
  // The URL can name a tag that no eval has.
  $: view_tag =
    all_rows === null ||
    needs_specs ||
    tags.some(({ tag }) => tag === selected_view_tag)
      ? selected_view_tag
      : null
  $: rows = visible_rows(all_rows ?? [], { hidden_eval_ids, view_tag })

  function plain_rows(
    run_config_ids: string[],
    { scores, errors }: EvalScoresState,
    evals: Eval[],
    specs: Spec[],
  ): ComparisonRow[] | null {
    const loaded = run_config_ids.every((id) => scores[id] || errors[id])
    return loaded
      ? rows_from_eval_scores(run_config_ids, scores, evals, specs)
      : null
  }

  // Without a comparison, or a side of it, the page can't tell what changed.
  $: has_changes =
    comparison_error === null &&
    shown.baseline_id !== null &&
    shown.candidate_ids.length > 0

  $: hidden_evals = hidden_eval_ids.map((eval_id) => ({
    eval_id,
    name:
      evals.find((e) => e.id === eval_id)?.name ??
      all_rows?.find((row) => row.eval_id === eval_id)?.eval_name ??
      "Unknown eval",
  }))

  $: metrics_rows = rows_from_eval_scores(
    run_config_ids,
    $eval_scores.scores,
    evals,
    specs,
  )
  $: metrics_loading = [$eval_list, $spec_list].some(
    ({ data, error }) => !data && !error,
  )
  $: metrics_error = load_error_of(
    run_config_ids,
    $eval_scores,
    $eval_list.error ?? $spec_list.error,
  )

  /** What leaves the Compare Overview chart with none of its data. */
  function load_error_of(
    run_config_ids: string[],
    { scores, errors }: EvalScoresState,
    evals_error: string | null,
  ): { title: string; detail: string } | null {
    if (evals_error) {
      return { title: "Could not load the evals.", detail: evals_error }
    }
    const [first_id] = run_config_ids
    return first_id && run_config_ids.every((id) => errors[id] && !scores[id])
      ? { title: "Could not load the scores.", detail: errors[first_id] }
      : null
  }

  $: agentInfo.set({
    name: "Compare Evals",
    description: `Compare evals for project ID ${project_id}, task ID ${task_id}. Side-by-side comparison of eval results. ${describe_selection(selection)}`,
  })

  function describe_selection(selection: ComparisonSelection): string {
    const { baseline_id, candidate_ids } = selection
    const parts = [
      ...(baseline_id ? [`The baseline run config is ${baseline_id}.`] : []),
      ...(candidate_ids.length > 0
        ? [`The candidate run configs are ${candidate_ids.join(", ")}.`]
        : []),
    ]
    return parts.join(" ") || "No run configs are selected."
  }

  let compare_table: CompareTable | null = null
  let changed_cases_dialog: ChangedCasesDialog | null = null
  // Kept until the page is reloaded, for every result that's opened.
  let case_set: EvalSplitName = "train"
  let test_set_accepted = false

  let score_display_name_dialog: ScoreDisplayNameDialog | null = null

  let create_run_config_dialog: CreateNewRunConfigDialog | null = null
  let creating_slot_key: number | null = null

  function create_run_config(slot_key: number) {
    creating_slot_key = slot_key
    create_run_config_dialog?.show()
  }

  // The slot's dropdown says "New Run Configuration" until it's given either
  // the new run config or what it had before.
  function finish_creating(new_run_config_id: string | null) {
    const slot = slots.find(({ key }) => key === creating_slot_key)
    creating_slot_key = null
    if (slot) {
      slots = reset_slot(
        slots,
        slot.key,
        new_run_config_id ?? slot.run_config_id,
      )
    }
  }
</script>

<AppPage
  title="Compare Run Configurations"
  subtitle="Find the optimal run configuration for your task using evals"
  {breadcrumbs}
  action_buttons={[
    {
      label: "Experiment Evolution",
      href: experiment_lineage_link(project_id, task_id),
    },
  ]}
>
  {#if error}
    <div
      class="w-full min-h-[50vh] flex flex-col justify-center items-center gap-2"
    >
      <div class="font-medium">Error Loading Run Configurations</div>
      <div class="text-error text-sm">
        {error.getMessage() || "An unknown error occurred"}
      </div>
    </div>
  {:else}
    <div class="max-w-[1900px] mx-auto flex flex-col gap-6">
      <CompareHeader
        {project_id}
        {task}
        bind:slots
        {view_tag}
        {confidence}
        {tags}
        {hidden_evals}
        on:filter={(event) => {
          selected_view_tag = event.detail.view_tag
          confidence = event.detail.confidence
        }}
        on:create_run_config={(event) =>
          create_run_config(event.detail.slot_key)}
        on:show_eval={(event) =>
          (hidden_eval_ids = hidden_eval_ids.filter(
            (id) => id !== event.detail.eval_id,
          ))}
        on:show_all_evals={() => (hidden_eval_ids = [])}
      />

      <EvalDataLoader loading={loading_eval_data}>
        {#if has_eval_data}
          {#if has_changes && shown.baseline_id && all_rows?.length}
            <CompareChartCard
              {rows}
              baseline_id={shown.baseline_id}
              candidate_ids={shown.candidate_ids}
              {confidence}
              {view_tag}
              {run_configs}
              model_info={$model_info}
              {prompts}
              eval_scores={$eval_scores}
            />
          {/if}

          <CompareTable
            bind:this={compare_table}
            {project_id}
            {task_id}
            {run_configs}
            model_info={$model_info}
            {prompts}
            {evals}
            baseline_id={shown.baseline_id}
            candidate_ids={shown.candidate_ids}
            {rows}
            {has_changes}
            {confidence}
            error={comparison_error}
            eval_scores={$eval_scores}
            on_run_complete={(run_config_id) => reload_scores([run_config_id])}
            on:show_cases={(event) =>
              shown.baseline_id &&
              changed_cases_dialog?.show(event.detail, shown.baseline_id)}
            on:retry={retry}
            on:hide_eval={(event) =>
              (hidden_eval_ids = [...hidden_eval_ids, event.detail.eval_id])}
            on:rename_score={(event) =>
              score_display_name_dialog?.show(
                event.detail.eval_id,
                event.detail.score_key,
              )}
          />

          <CompareMetricsCard
            rows={metrics_rows}
            {hidden_eval_ids}
            {run_configs}
            model_info={$model_info}
            {prompts}
            eval_scores={$eval_scores}
            loading={metrics_loading}
            load_error={metrics_error}
            on_retry={() => retry_scores(eval_scores, task_evals)}
            bind:x_axis
            bind:y_axis
            bind:x_log
            bind:y_log
          />
        {/if}
      </EvalDataLoader>
    </div>
  {/if}
</AppPage>

<ChangedCasesDialog
  bind:this={changed_cases_dialog}
  {project_id}
  {task_id}
  {run_configs}
  bind:split={case_set}
  bind:test_set_accepted
  on_test_set_run={reload_scores}
/>

<ScoreDisplayNameDialog
  bind:this={score_display_name_dialog}
  {project_id}
  {task_id}
  on:saved={({ detail: { eval_id, score_key, display_name } }) => {
    comparison.rename_score(eval_id, score_key, display_name)
    eval_scores.rename_score(eval_id, score_key, display_name)
  }}
/>

<CreateNewRunConfigDialog
  bind:this={create_run_config_dialog}
  {project_id}
  {task}
  new_run_config_created={(run_config) =>
    finish_creating(run_config.id ?? null)}
  on:close={() => finish_creating(null)}
/>
