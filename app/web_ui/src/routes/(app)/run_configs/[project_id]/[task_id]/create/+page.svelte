<script lang="ts">
  import { get_task_composite_id, load_task } from "$lib/stores"
  import type { Task } from "$lib/types"
  import RunConfigComponent from "$lib/ui/run_config_component/run_config_component.svelte"
  import { createKilnError, KilnError } from "$lib/utils/error_handlers"
  import { onMount, tick } from "svelte"
  import { page } from "$app/stores"
  import AppPage from "../../../../app_page.svelte"
  import FormContainer from "$lib/utils/form_container.svelte"
  import { goto } from "$app/navigation"
  import Output from "$lib/ui/output.svelte"
  import {
    load_task_prompts,
    prompts_by_task_composite_id,
  } from "$lib/stores/prompts_store"
  import { agentInfo } from "$lib/agent"
  import { run_configs_link } from "$lib/utils/link_builder"
  import { track_leaving } from "$lib/utils/leaving"
  import { show_error_alert } from "$lib/stores/alert_dialog_store"

  interface PromptInfo {
    id: string
    name: string
    prompt: string
  }

  $: project_id = $page.params.project_id!
  $: task_id = $page.params.task_id!
  $: agentInfo.set({
    name: "Create Run Config",
    description: `Create a new run configuration for project ID ${project_id}, task ID ${task_id}. Configure model, prompt method, and tools.`,
  })

  let prompt_id: string | undefined = undefined
  let model: string | undefined = undefined // e.g. "openrouter/gpt_5_nano"
  let pending_skill_id: string | null = null

  let prompt_info: PromptInfo | undefined = undefined

  let loading = false
  let loading_error: KilnError | null = null
  let task: Task | null = null

  let run_config_component: RunConfigComponent | null = null
  let save_config_error: KilnError | null = null
  let submitting = false
  let has_changes = false
  let complete = false

  const left = track_leaving()

  onMount(async () => {
    loading = true
    try {
      model = $page.url.searchParams.get("model") || undefined
      prompt_id = $page.url.searchParams.get("prompt_id") || undefined
      pending_skill_id = $page.url.searchParams.get("skill_id")
      if (prompt_id) {
        await load_task_prompts(project_id, task_id)
        const found_prompt = $prompts_by_task_composite_id[
          get_task_composite_id(project_id, task_id)
        ]?.prompts?.find((prompt) => prompt.id === prompt_id)
        if (found_prompt) {
          prompt_info = found_prompt
        } else {
          throw new Error("Prompt not found")
        }
      }
      task = await load_task(project_id, task_id)
      if (!task) {
        throw new Error("Task not found")
      }
    } catch (e) {
      loading_error = createKilnError(e)
    } finally {
      loading = false
    }
  })

  async function create_run_config() {
    submitting = true
    try {
      save_config_error = null
      await run_config_component?.save_new_run_config()
      if (left()) return
      // Before leaving, the form has to know that nothing is unsaved.
      complete = true
      await tick()
      await goto(run_configs_link(project_id, task_id))
    } catch (e) {
      save_config_error = createKilnError(e)
      if (left()) show_error_alert("Failed to Create Run Config", e)
    } finally {
      submitting = false
    }
  }
</script>

<div class="max-w-[900px]">
  <AppPage
    title="Create Run Config"
    subtitle="Choose the model, prompt, tools, and settings for your task."
    breadcrumbs={model
      ? [
          {
            label: "Models",
            href: `/models`,
          },
        ]
      : prompt_info
        ? [
            {
              label: "Prompts",
              href: `/prompts/${project_id}/${task_id}`,
            },
          ]
        : []}
  >
    {#if loading}
      <div class="w-full min-h-[50vh] flex justify-center items-center">
        <div class="loading loading-spinner loading-lg"></div>
      </div>
    {:else if loading_error}
      <div class="text-error text-sm">
        {loading_error?.getMessage() || "An unknown error occurred"}
      </div>
    {:else if task}
      <FormContainer
        submit_label="Create"
        on:submit={create_run_config}
        error={save_config_error}
        bind:submitting
        warn_before_unload={has_changes && !submitting && !complete}
      >
        <div class="flex flex-col gap-4">
          {#if prompt_info}
            <div class="flex flex-col gap-2">
              <div class="text-sm font-medium">
                Prompt: {prompt_info.name}
              </div>
              <Output raw_output={prompt_info.prompt} />
            </div>
          {/if}
          <RunConfigComponent
            bind:this={run_config_component}
            bind:has_changes
            {project_id}
            current_task={task}
            requires_structured_output={!!task.output_json_schema}
            tools_selector_settings={{
              hide_create_kiln_task_tool_button: true,
            }}
            hide_prompt_selector={!!prompt_info}
            {model}
            {pending_skill_id}
            prompt_method={prompt_info
              ? prompt_info.id
              : "simple_prompt_builder"}
          />
        </div>
      </FormContainer>
    {/if}
  </AppPage>
</div>
