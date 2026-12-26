<script lang="ts">
  import { page } from "$app/stores"
  import { agentInfo } from "$lib/agent"
  import { get_task_composite_id, load_task } from "$lib/stores"
  import {
    load_task_run_configs,
    run_configs_by_task_composite_id,
  } from "$lib/stores/run_configs_store"
  import { create_task_evals } from "$lib/stores/task_evals"
  import type { Task } from "$lib/types"
  import { createKilnError, type KilnError } from "$lib/utils/error_handlers"
  import { build_lineage_graph } from "$lib/utils/lineage/lineage_graph"
  import AppPage from "../../../app_page.svelte"
  import HarnessTunerCard from "./harness_tuner_card.svelte"
  import ManualTuning from "./manual_tuning.svelte"
  import { tuner_readiness } from "./tuner_readiness"

  $: project_id = $page.params.project_id!
  $: task_id = $page.params.task_id!

  let task: Task | null = null
  let error: KilnError | null = null

  $: load_task_data(project_id, task_id)

  async function load_task_data(req_project_id: string, req_task_id: string) {
    task = null
    error = null
    try {
      const [loaded_task] = await Promise.all([
        load_task(req_project_id, req_task_id),
        // Fresh, because background jobs on the server create some of them.
        load_task_run_configs(req_project_id, req_task_id, true),
      ])
      if (req_project_id !== project_id || req_task_id !== task_id) return
      if (!loaded_task) {
        throw new Error("Task not found")
      }
      task = loaded_task
    } catch (e) {
      if (req_project_id !== project_id || req_task_id !== task_id) return
      error = createKilnError(e)
    }
  }

  $: task_evals = create_task_evals(project_id, task_id)
  $: ({ evals, specs } = task_evals)
  $: {
    task_evals.load_evals()
    task_evals.load_specs()
  }
  $: checking_evals = [$evals, $specs].some(
    ({ data, error }) => !data && !error,
  )

  $: run_configs =
    $run_configs_by_task_composite_id[
      get_task_composite_id(project_id, task_id)
    ] ?? []
  $: has_evolution = build_lineage_graph(run_configs).edges.length > 0

  $: agentInfo.set({
    name: "Optimize",
    description: `Optimization home for project ID ${project_id}, task ID ${task_id}. The top half is Kiln Harness Tuner, which improves the agent automatically: it shows the terminal commands that start it for this task, or the setup steps that are still missing. Below it is Manual Tuning, with a card for each part to change by hand: prompts, models, tools, sub-agents, skills, docs & search, and fine-tuning. The task's run configurations are on another page, Run Configs.`,
  })
</script>

<AppPage
  title="Optimize"
  subtitle="Make your agent better, cheaper or faster."
  sub_subtitle="Read the Docs"
  sub_subtitle_link="https://docs.kiln.app/docs/optimizers"
>
  {#if error}
    <div class="text-error text-sm">
      {error.getMessage() || "An unknown error occurred"}
    </div>
  {:else if !task}
    <div class="w-full min-h-[50vh] flex justify-center items-center">
      <div class="loading loading-spinner loading-lg"></div>
    </div>
  {:else}
    <div class="flex flex-col gap-12">
      <HarnessTunerCard
        {project_id}
        {task_id}
        readiness={checking_evals
          ? null
          : tuner_readiness(task, run_configs, $evals.data, $specs.data)}
        {has_evolution}
      />
      <ManualTuning {project_id} {task_id} />
    </div>
  {/if}
</AppPage>
