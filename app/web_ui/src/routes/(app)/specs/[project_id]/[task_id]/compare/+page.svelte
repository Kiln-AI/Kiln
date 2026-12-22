<script lang="ts">
  import AppPage from "../../../../app_page.svelte"
  import { onMount, tick } from "svelte"
  import { goto } from "$app/navigation"
  import { page } from "$app/stores"
  import { agentInfo } from "$lib/agent"
  import { client } from "$lib/api_client"
  import CompareChart from "$lib/components/compare_chart.svelte"
  import ChangedCasesDialog from "$lib/components/compare/changed_cases_dialog.svelte"
  import CompareChartCard from "$lib/components/compare/compare_chart_card.svelte"
  import CompareHeader from "$lib/components/compare/compare_header.svelte"
  import CompareTable from "$lib/components/compare/compare_table.svelte"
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
  import type { ComparisonRow, Eval, Task, TaskRunConfig } from "$lib/types"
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
  import {
    comparison_features,
    feature_value,
    filter_features,
    rows_from_eval_scores,
  } from "$lib/utils/compare/eval_scores"
  import { createKilnError, KilnError } from "$lib/utils/error_handlers"
  import type { EvalSplitName } from "$lib/utils/eval_splits"
  import { experiment_lineage_link } from "$lib/utils/link_builder"

  $: project_id = $page.params.project_id!
  $: task_id = $page.params.task_id!
  $: breadcrumbs =
    $page.url.searchParams.get("from") === "optimize"
      ? [{ label: "Optimize", href: `/optimize/${project_id}/${task_id}` }]
      : [{ label: "Evals", href: `/specs/${project_id}/${task_id}` }]

  // The page's own state. All of it is in the URL.
  let slots: ConfigSlot[] = slots_from_ids([null, null])
  let confidence: Confidence = "medium"
  let selected_view_tag: string | null = null
  let hidden_eval_ids: string[] = []

  let loading = true
  let error: KilnError | null = null
  let task: Task | null = null
  let evals: Eval[] = []

  const comparison = create_run_config_comparison(
    $page.params.project_id!,
    $page.params.task_id!,
  )
  const eval_scores = create_run_config_eval_scores(
    $page.params.project_id!,
    $page.params.task_id!,
  )

  $: composite_id = get_task_composite_id(project_id, task_id)
  $: run_configs = $run_configs_by_task_composite_id[composite_id] ?? []
  $: prompts = $prompts_by_task_composite_id[composite_id] ?? null

  onMount(async () => {
    // Wait for the page params to load.
    await tick()
    try {
      const [loaded_task] = await Promise.all([
        load_task(project_id, task_id),
        load_task_run_configs(project_id, task_id),
        load_model_info(),
        load_task_prompts(project_id, task_id),
        load_available_models(),
        load_evals(),
      ])
      if (!loaded_task) {
        throw new Error("Task not found")
      }
      task = loaded_task
      restore_state(task)
    } catch (e) {
      error = createKilnError(e)
    } finally {
      loading = false
    }
  })

  // Only used for the links on an eval's row, and to show scores when the
  // comparison fails. So the page works without it.
  async function load_evals() {
    try {
      const { data, error: get_error } = await client.GET(
        "/api/projects/{project_id}/tasks/{task_id}/evals",
        { params: { path: { project_id, task_id } } },
      )
      if (get_error) throw get_error
      evals = data.evals
    } catch (e) {
      console.error("Failed to load evals", e)
    }
  }

  function restore_state(task: Task) {
    const state = read_compare_url($page.url.searchParams)
    const known_ids = new Set(run_configs.map((config) => config.id))
    const ids = state.run_config_ids.map((id) =>
      known_ids.has(id) ? id : null,
    )
    const default_id = task.default_run_config_id ?? null
    if (!ids.some(Boolean) && known_ids.has(default_id)) {
      ids[0] = default_id
    }
    slots = slots_from_ids(ids)
    confidence = state.confidence
    selected_view_tag = state.view_tag
    hidden_eval_ids = state.hidden_eval_ids
  }

  $: if (!loading && !error) {
    update_url({
      run_config_ids: slots.map((slot) => slot.run_config_id),
      hidden_eval_ids,
      confidence,
      view_tag: selected_view_tag,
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
  $: if (!loading && !error) load_eval_scores(run_configs)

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

  function load_eval_scores(run_configs: TaskRunConfig[]) {
    eval_scores.load(run_configs.flatMap((config) => config.id ?? []))
  }

  function reload_scores(run_config_ids: string[]) {
    comparison.reload()
    run_config_ids.forEach((id) => eval_scores.reload(id))
  }

  function retry_comparison() {
    comparison.reload()
    if (evals.length === 0) load_evals()
    shown_ids
      .filter((id) => $eval_scores.errors[id])
      .forEach(eval_scores.reload)
  }

  // What the table shows: the comparison that loaded last, or plain scores
  // when it failed.
  $: shown = $comparison.comparison ?? selection
  $: shown_ids = [
    ...(shown.baseline_id ? [shown.baseline_id] : []),
    ...shown.candidate_ids,
  ]
  $: all_rows = $comparison.error
    ? plain_rows(shown_ids, $eval_scores, evals)
    : $comparison.comparison?.rows ?? null
  $: tags = tag_counts(all_rows ?? [], hidden_eval_ids)
  // The URL can name a tag that no eval has.
  $: view_tag =
    all_rows === null || tags.some(({ tag }) => tag === selected_view_tag)
      ? selected_view_tag
      : null
  $: rows = all_rows && visible_rows(all_rows, { hidden_eval_ids, view_tag })
  function plain_rows(
    run_config_ids: string[],
    { scores, errors }: EvalScoresState,
    evals: Eval[],
  ): ComparisonRow[] | null {
    const loaded = run_config_ids.every((id) => scores[id] || errors[id])
    return loaded ? rows_from_eval_scores(run_config_ids, scores, evals) : null
  }

  // Without a comparison, or a side of it, the page can't tell what changed.
  $: has_changes =
    $comparison.comparison !== null &&
    shown.baseline_id !== null &&
    shown.candidate_ids.length > 0

  $: hidden_evals = hidden_eval_ids.map((eval_id) => ({
    eval_id,
    name:
      evals.find((e) => e.id === eval_id)?.name ??
      all_rows?.find((row) => row.eval_id === eval_id)?.eval_name ??
      "Unknown eval",
  }))

  // A new function when the scores change, which is what makes the chart redraw.
  $: get_value = (run_config_id: string | null, key: string) =>
    feature_value($eval_scores.scores, run_config_id, key)
  $: scatter_loading = run_configs.some(
    ({ id }) => id && !$eval_scores.scores[id] && !$eval_scores.errors[id],
  )
  // The scatter chart picks its axes from the first features it's given, so it
  // gets none until every run config's scores are in.
  $: scatter_features = scatter_loading
    ? []
    : filter_features(
        comparison_features(
          run_configs.flatMap((config) => config.id ?? []),
          $eval_scores.scores,
        ),
        (eval_id) => !hidden_eval_ids.includes(eval_id),
      )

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
      label: "Experiment Lineage",
      href: experiment_lineage_link(project_id, task_id),
    },
  ]}
>
  {#if loading}
    <div class="w-full min-h-[50vh] flex justify-center items-center">
      <div class="loading loading-spinner loading-lg"></div>
    </div>
  {:else if error || !task}
    <div
      class="w-full min-h-[50vh] flex flex-col justify-center items-center gap-2"
    >
      <div class="font-medium">Error Loading Run Configurations</div>
      <div class="text-error text-sm">
        {error?.getMessage() || "An unknown error occurred"}
      </div>
    </div>
  {:else}
    <div class="max-w-[1900px] mx-auto flex flex-col gap-6">
      <CompareHeader
        {project_id}
        {task}
        bind:slots
        bind:confidence
        {view_tag}
        {tags}
        {hidden_evals}
        on:view={(event) => (selected_view_tag = event.detail.tag)}
        on:create_run_config={(event) =>
          create_run_config(event.detail.slot_key)}
        on:show_eval={(event) =>
          (hidden_eval_ids = hidden_eval_ids.filter(
            (id) => id !== event.detail.eval_id,
          ))}
        on:show_all_evals={() => (hidden_eval_ids = [])}
      />

      {#if has_changes && shown.baseline_id && rows && all_rows?.length}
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
          reloading={$comparison.loading}
        />
      {/if}

      <CompareTable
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
        {view_tag}
        reloading={$comparison.loading}
        error={$comparison.error}
        eval_scores={$eval_scores}
        on_run_complete={(run_config_id) => reload_scores([run_config_id])}
        on:show_cases={(event) =>
          shown.baseline_id &&
          changed_cases_dialog?.show(event.detail, shown.baseline_id)}
        on:retry={retry_comparison}
        on:hide_eval={(event) =>
          (hidden_eval_ids = [...hidden_eval_ids, event.detail.eval_id])}
        on:rename_score={(event) =>
          score_display_name_dialog?.show(
            event.detail.eval_id,
            event.detail.score_key,
          )}
      />

      <div class="pt-10">
        <CompareChart
          comparisonFeatures={scatter_features}
          getModelValueRaw={get_value}
          {run_configs}
          model_info={$model_info}
          {prompts}
          loading={scatter_loading}
        />
      </div>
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
