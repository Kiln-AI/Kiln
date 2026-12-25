<script lang="ts">
  import { createEventDispatcher } from "svelte"
  import { get } from "svelte/store"
  import posthog from "posthog-js"
  import { client } from "$lib/api_client"
  import Dialog from "$lib/ui/dialog.svelte"
  import Warning from "$lib/ui/warning.svelte"
  import FancySelect from "$lib/ui/fancy_select.svelte"
  import FormElement from "$lib/utils/form_element.svelte"
  import SavedRunConfigsDropdown from "$lib/ui/run_config_component/saved_run_configs_dropdown.svelte"
  import CreateNewRunConfigDialog from "$lib/ui/run_config_component/create_new_run_config_dialog.svelte"
  import RunEvalsList, { type RunEvalsRow } from "./run_evals_list.svelte"
  import { isMcpRunConfig, type Eval, type Task } from "$lib/types"
  import { get_task_composite_id, load_task, model_info } from "$lib/stores"
  import { create_latest_loader } from "$lib/stores/latest_loader"
  import { jobs_dialog, jobs_enabled } from "$lib/stores/jobs_dialog"
  import { run_eval_batch, type EvalBatchItem } from "$lib/stores/jobs_api"
  import { prompts_by_task_composite_id } from "$lib/stores/prompts_store"
  import {
    load_task_run_configs,
    run_configs_by_task_composite_id,
  } from "$lib/stores/run_configs_store"
  import { createKilnError, type KilnError } from "$lib/utils/error_handlers"
  import { createLimiter } from "$lib/utils/limiter"
  import { plural } from "$lib/utils/plural"
  import {
    getRunConfigModelDisplayName,
    getRunConfigPromptDisplayName,
  } from "$lib/utils/run_config_formatters"
  import {
    add_evals_options,
    cannot_run_reason,
    not_started_reason,
    run_evals_label,
  } from "$lib/utils/run_evals"

  export let project_id: string
  export let task_id: string
  /** The task's evals. */
  export let evals: Eval[]

  /** At least one eval has a job. */
  const dispatch = createEventDispatcher<{ started: void }>()

  const CREATE_OPTION = "__create_new_run_config__"

  let dialog: Dialog | null = null
  let create_run_config_dialog: CreateNewRunConfigDialog | null = null
  let creating_run_config = false

  const loader = create_latest_loader<{
    task: Task
    default_run_config_id: string | null
  }>()
  $: ({ data: loaded, error: load_error } = $loader)
  $: task = loaded?.task ?? null

  let eval_ids: string[] = []
  // How many judges the listed evals have that name no default one.
  let judge_counts: Record<string, number> = {}

  // What the picker shows, which can be "New Run Configuration".
  let picked_run_config_id: string | null = null
  let run_config_id: string | null = null
  $: pick_default(loaded?.default_run_config_id ?? null)
  $: on_picked(picked_run_config_id)

  let running = false
  let run_error: KilnError | null = null
  /** Set when the run left out some of the evals. */
  let result: EvalBatchItem[] | null = null

  $: evals_by_id = new Map(evals.map((e) => [e.id, e]))
  $: rows = eval_ids.flatMap((id): RunEvalsRow[] => {
    const evaluator = evals_by_id.get(id)
    if (!evaluator) return []
    const reason = cannot_run_reason(evaluator, judge_counts[id])
    return [{ id, name: evaluator.name, reason, greyed: reason !== null }]
  })
  $: runnable_ids = rows.filter((row) => !row.reason).map((row) => row.id)
  $: label = run_evals_label(task ? runnable_ids.length : 0)

  $: composite_id = get_task_composite_id(project_id, task_id)
  $: run_config = $run_configs_by_task_composite_id[composite_id]?.find(
    ({ id }) => id === run_config_id,
  )
  $: prompts = $prompts_by_task_composite_id[composite_id] ?? null

  $: started = (result ?? []).filter((item) => item.job_id)
  $: nothing_to_run = result_rows(
    result,
    (item) => item.not_started === "nothing_to_run",
  )
  $: not_started = result_rows(
    result,
    (item) => !item.job_id && item.not_started !== "nothing_to_run",
  )

  /** Lists these evals, on the task's default run config. */
  export function show(ids: string[]) {
    dialog?.show()
    // It can be closed and opened again during the request. It then shows how
    // that run went.
    if (running) return

    eval_ids = [...new Set(ids)]
    judge_counts = {}
    result = null
    run_error = null
    loader.load(load_task_and_default)
  }

  async function load_task_and_default() {
    const [task] = await Promise.all([
      load_task(project_id, task_id),
      load_task_run_configs(project_id, task_id),
      load_judge_counts(eval_ids),
    ])
    if (!task) throw new Error("The task wasn't found.")
    // The task can name a run config that was deleted.
    const default_id = task.default_run_config_id
    const run_configs = get(run_configs_by_task_composite_id)[composite_id]
    const default_config = run_configs?.find(({ id }) => id === default_id)
    return { task, default_run_config_id: default_config?.id ?? null }
  }

  async function load_judge_counts(ids: string[]) {
    const limit = createLimiter(4)
    await Promise.all(
      ids
        .filter((id) => evals_by_id.get(id)?.current_config_id == null)
        .map((eval_id) => limit(() => load_judge_count(eval_id))),
    )
  }

  async function load_judge_count(eval_id: string) {
    try {
      const { data, error } = await client.GET(
        "/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/eval_configs",
        { params: { path: { project_id, task_id, eval_id } } },
      )
      if (error) throw error
      judge_counts = { ...judge_counts, [eval_id]: data.length }
    } catch (e) {
      // The run says so if the eval has no default judge.
      console.warn("Failed to load the judges of eval", eval_id, e)
    }
  }

  // A plain `$: picked_run_config_id = ...` would undo every pick: Svelte runs it
  // again when the picker's binding sets the variable.
  function pick_default(id: string | null) {
    picked_run_config_id = id
  }

  function on_picked(id: string | null) {
    if (id === CREATE_OPTION) {
      creating_run_config = true
      create_run_config_dialog?.show()
    } else {
      run_config_id = id
    }
  }

  function add(ids: unknown) {
    const added = (ids as string[]).filter((id) => !eval_ids.includes(id))
    eval_ids = [...eval_ids, ...added]
    load_judge_counts(added)
  }

  function remove(id: string) {
    eval_ids = eval_ids.filter((listed) => listed !== id)
  }

  async function run(): Promise<boolean> {
    if (!run_config_id) return false
    running = true
    run_error = null
    try {
      posthog.capture("run_evals", { num_evals: runnable_ids.length })
      const items = await run_eval_batch({
        project_id,
        task_id,
        run_config_id,
        eval_ids: runnable_ids,
        split: "test",
      })
      if (items.some((item) => item.job_id)) dispatch("started")
      const all_started = items.every((item) => item.job_id)
      if (!all_started) {
        result = items
        // It can have been closed during the request.
        dialog?.show()
      }
      return all_started
    } catch (e) {
      run_error = createKilnError(e)
      dialog?.show()
      return false
    } finally {
      running = false
    }
  }

  function result_rows(
    result: EvalBatchItem[] | null,
    include: (item: EvalBatchItem) => boolean,
  ): RunEvalsRow[] {
    return (result ?? []).filter(include).map((item) => ({
      id: item.eval_id,
      name: item.eval_name,
      reason: not_started_reason(
        item,
        run_config?.name ?? "this run configuration",
      ),
    }))
  }

  function open_jobs() {
    dialog?.close()
    jobs_dialog.open()
  }
</script>

<Dialog
  bind:this={dialog}
  title={label}
  scroll_content={result !== null}
  action_buttons={result
    ? [{ label: "Close", isCancel: true }]
    : [
        { label: "Cancel", isCancel: true },
        {
          label,
          asyncAction: run,
          isPrimary: true,
          disabled: !task || !run_config_id || runnable_ids.length === 0,
        },
      ]}
>
  <svelte:fragment slot="subtitle">
    {#if !result}
      <Warning
        warning_color="warning"
        warning_message="This may use considerable compute/credits."
        inline={true}
      />
    {/if}
  </svelte:fragment>

  {#if result}
    <div class="flex flex-col gap-6 overflow-y-auto">
      <div class="text-sm">
        {#if started.length > 0}
          Started {plural(started.length, "job")}.
          {#if jobs_enabled()}
            <button type="button" class="link ml-1" on:click={open_jobs}
              >Open Jobs</button
            >
          {/if}
        {:else}
          No jobs were started.
        {/if}
      </div>
      {#each [{ title: "Not started", rows: not_started }, { title: "Nothing to run", rows: nothing_to_run }] as { title, rows } (title)}
        {#if rows.length > 0}
          <div>
            <FormElement
              inputType="header_only"
              id={title}
              label="{title} ({rows.length})"
              value={null}
            />
            <RunEvalsList label={title} {rows} />
          </div>
        {/if}
      {/each}
    </div>
  {:else if load_error}
    <div class="text-error text-sm">
      The run configurations couldn't be loaded. {load_error}
    </div>
  {:else if $loader.loading}
    <div class="flex min-h-[100px] items-center justify-center">
      <div class="loading loading-spinner loading-lg"></div>
    </div>
  {:else if task}
    <div class="flex flex-col gap-6">
      <div>
        <SavedRunConfigsDropdown
          title="Run config"
          {project_id}
          current_task={task}
          bind:selected_run_config_id={picked_run_config_id}
          run_page={false}
          auto_select_default={false}
        />
        {#if run_config}
          <div class="mt-1 text-xs text-gray-500">
            {#if isMcpRunConfig(run_config.run_config_properties)}
              MCP Tool: {run_config.run_config_properties.tool_reference
                .tool_name ?? "Unknown"}
            {:else}
              {getRunConfigModelDisplayName(run_config, $model_info)} · Prompt: {getRunConfigPromptDisplayName(
                run_config,
                prompts,
              )}
            {/if}
          </div>
        {/if}
      </div>
      <div>
        <div class="mb-2 flex items-center justify-between">
          <!-- The label has 4px under it, which would put it above the button's centre. -->
          <div class="-mb-1">
            <FormElement
              inputType="header_only"
              id="evals"
              label="Evals ({runnable_ids.length})"
              value={null}
            />
          </div>
          <FancySelect
            options={add_evals_options(evals, eval_ids)}
            selected={null}
            action_menu={{ label: "Add Evals", on_pick: add }}
            empty_state_message="No active evals"
          />
        </div>
        <RunEvalsList
          label="Evals"
          {rows}
          on_remove={remove}
          empty_message="No evals. Use Add Evals to choose some."
        />
      </div>
      {#if run_error}
        <div class="text-error text-sm">
          {run_error.getMessage() || "An unknown error occurred"}
        </div>
      {/if}
    </div>
  {/if}
</Dialog>

<!-- Its task makes it load models and tools, so it only gets one while it's open. -->
<CreateNewRunConfigDialog
  bind:this={create_run_config_dialog}
  {project_id}
  task={creating_run_config ? task : null}
  new_run_config_created={({ id }) => {
    run_config_id = id ?? null
  }}
  on:close={() => {
    creating_run_config = false
    picked_run_config_id = run_config_id
  }}
/>
