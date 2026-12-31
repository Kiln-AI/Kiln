<script lang="ts">
  import FormContainer from "$lib/utils/form_container.svelte"
  import FormElement from "$lib/utils/form_element.svelte"
  import { createKilnError, KilnError } from "$lib/utils/error_handlers"
  import { client } from "$lib/api_client"
  import { isKilnAgentRunConfig } from "$lib/types"
  import type { Task } from "$lib/types"
  import type { OptionGroup } from "$lib/ui/fancy_select_types"
  import { onMount, tick } from "svelte"
  import { page } from "$app/stores"
  import { goto } from "$app/navigation"
  import { uncache_available_tools } from "$lib/stores"
  import SavedRunConfigurationsDropdown from "$lib/ui/run_config_component/saved_run_configs_dropdown.svelte"
  import { tool_name_validator } from "$lib/utils/input_validators"
  import { sub_agents_link } from "$lib/utils/link_builder"
  import CreateNewRunConfigDialog from "$lib/ui/run_config_component/create_new_run_config_dialog.svelte"
  import posthog from "posthog-js"

  let error: KilnError | null = null
  let submitting = false
  let name: string = ""
  let description = ""
  let selected_task_id: string | null = null
  let selected_run_config_id: string | null = null
  let complete = false

  let created_run_config_in_page = false

  // Modal for creating new run config
  let create_new_run_config_dialog: CreateNewRunConfigDialog | null = null

  $: project_id = $page.params.project_id!

  let selected_task: Task | null = null
  $: selected_task = tasks.find((t) => t.id === selected_task_id) || null

  onMount(async () => {
    await load_tasks($page.params.project_id ?? "")

    // Check for URL parameters to pre-fill form (for cloning)
    const url_params = new URLSearchParams($page.url.search)
    const clone_name = url_params.get("name")
    const clone_description = url_params.get("description")
    const clone_task_id = url_params.get("task_id")
    const clone_run_config_id = url_params.get("run_config_id")
    if (clone_task_id) {
      selected_task_id = clone_task_id
    }
    // Wait for reactive statements so we can update name to the clone name
    await tick()
    if (clone_name) {
      name = clone_name
    }
    if (clone_run_config_id) {
      selected_run_config_id = clone_run_config_id
    }
    if (clone_description) {
      description = clone_description
    }

    data_loaded = true
  })

  function to_snake_case(str: string): string {
    return str
      .replace(/([A-Z])/g, "_$1")
      .toLowerCase()
      .replace(/^_/, "")
      .replace(/\s+/g, "_")
      .replace(/-/g, "_")
      .replace(/[^a-z0-9_]/g, "")
      .replace(/_+/g, "_")
      .replace(/^_|_$/g, "")
  }

  $: void (selected_task, handle_task_change())

  function handle_task_change() {
    clear_error_if_present()
    selected_run_config_id = null
    name = ""
    description = ""
    if (selected_task) {
      name = to_snake_case(selected_task.name)
    }
  }

  $: task_options = data_loaded ? create_task_options(tasks) : []

  function create_task_options(tasks: Task[]): OptionGroup[] {
    if (tasks.length === 0) {
      return []
    }
    let option_groups: OptionGroup[] = []
    option_groups.push({
      label: "",
      options: [
        {
          label: "New Kiln Task",
          value: "__create_new_kiln_task__",
          badge: "＋",
          badge_color: "primary",
        },
      ],
    })
    option_groups.push({
      label: "Project Tasks",
      options: tasks.map((task) => ({
        label: `${task.name} (ID: ${task.id})`,
        value: task.id ?? "",
      })),
    })
    return option_groups
  }

  let tasks: Task[] = []
  let tasks_loading_error: string | null = null
  let data_loaded = false

  async function load_tasks(project_id: string) {
    if (!project_id) {
      tasks_loading_error = "No project selected"
      tasks = []
      return
    }
    try {
      tasks_loading_error = null
      const { data: tasks_data, error: fetch_error } = await client.GET(
        "/api/projects/{project_id}/tasks",
        {
          params: {
            path: {
              project_id: project_id,
            },
          },
        },
      )
      if (fetch_error) {
        throw fetch_error
      }
      tasks = tasks_data
    } catch (error) {
      tasks_loading_error =
        "Tasks failed to load: " + createKilnError(error).getMessage()
      tasks = []
    }
  }

  // Show the create dialog when the user clicks the create new button
  $: if (selected_run_config_id === "__create_new_run_config__") {
    create_new_run_config_dialog?.show()
  }

  $: if (selected_task_id === "__create_new_kiln_task__") {
    goto(`/settings/create_task/${project_id}`)
  }

  // Clear error when form fields change
  function clear_error_if_present() {
    if (error) {
      error = null
    }
  }

  async function add_kiln_task_tool() {
    try {
      clear_error_if_present()
      if (!selected_task_id) {
        error = createKilnError({
          message: "Please select a task.",
          status: 400,
        })
        return
      }

      if (!selected_run_config_id) {
        error = createKilnError({
          message: "Please select a run config.",
          status: 400,
        })
        return
      }

      if (!name) {
        error = createKilnError({
          message: "Please enter a name.",
          status: 400,
        })
        return
      }

      if (!description) {
        error = createKilnError({
          message: "Please describe when to use it.",
          status: 400,
        })
        return
      }

      const { error: post_error } = await client.POST(
        "/api/projects/{project_id}/kiln_task_tool",
        {
          params: {
            path: {
              project_id,
            },
          },
          body: {
            name: name,
            description: description,
            task_id: selected_task_id,
            run_config_id: selected_run_config_id,
            is_archived: false,
          },
        },
      )
      if (post_error) {
        throw post_error
      }

      // Delete the project_id from the available_tools, so next load it loads the updated list.
      uncache_available_tools(project_id)

      posthog.capture("added_kiln_task_tool", {
        created_run_config_in_page: created_run_config_in_page,
      })

      complete = true

      goto(sub_agents_link(project_id))
    } catch (e) {
      error = createKilnError(e)
    } finally {
      submitting = false
    }
  }

  // The server's own limit.
  const MAX_DESCRIPTION_LENGTH = 128

  let validate_description: (value: unknown) => string | null = (
    value: unknown,
  ) => {
    if (typeof value !== "string") {
      return "Must be a string."
    }
    if (value.trim() === "") {
      return "Please describe when to use it."
    }
    if (value.length > MAX_DESCRIPTION_LENGTH) {
      return `"When to Use It" is too long. Max length is ${MAX_DESCRIPTION_LENGTH} characters.`
    }
    return null
  }
</script>

<div>
  <div class="max-w-4xl">
    {#if !tasks_loading_error}
      <FormContainer
        submit_label="Add Sub-Agent"
        submit_visible={!!selected_task}
        on:submit={add_kiln_task_tool}
        bind:error
        bind:submitting
        warn_before_unload={!complete &&
          !!selected_task_id &&
          selected_task_id !== "__create_new_kiln_task__"}
      >
        <FormElement
          label="Task"
          bind:value={selected_task_id}
          id="task"
          inputType="fancy_select"
          fancy_select_options={task_options}
          disabled={!data_loaded}
          description="The task your other tasks will call."
          empty_label="Select a task"
          empty_state_message="Loading tasks..."
          empty_state_subtitle="Please wait."
        />

        {#if selected_task}
          <SavedRunConfigurationsDropdown
            {project_id}
            current_task={selected_task}
            bind:selected_run_config_id
            run_page={false}
            description="The model, prompt, and tools it runs with."
            empty_label="Select a run config"
            filter_run_configs={(config) =>
              isKilnAgentRunConfig(config.run_config_properties)}
          />
          <FormElement
            label="Name"
            id="task_name"
            description="What other agents see, such as 'web_researcher'."
            info_description="Must be in snake_case format. Keep it unique and descriptive: the model sees it."
            bind:value={name}
            max_length={128}
            validator={tool_name_validator}
            on:change={clear_error_if_present}
          />

          <FormElement
            label="When to Use It"
            inputType="textarea"
            id="task_description"
            description="Tells other agents what it does, and when to call it."
            info_description="The model reads this to decide when to call it. For example: 'Researches a topic on the web and returns expert insights.'"
            bind:value={description}
            max_length={MAX_DESCRIPTION_LENGTH}
            validator={validate_description}
            on:change={clear_error_if_present}
          />
        {/if}
      </FormContainer>
    {:else}
      <div class="text-sm text-error">
        {tasks_loading_error}
      </div>
    {/if}
  </div>
</div>

<CreateNewRunConfigDialog
  bind:this={create_new_run_config_dialog}
  {project_id}
  task={selected_task}
  new_run_config_created={(run_config) => {
    if (run_config.id) {
      created_run_config_in_page = true
      selected_run_config_id = run_config.id
    }
  }}
  on:close={() => {
    if (selected_run_config_id === "__create_new_run_config__") {
      selected_run_config_id = null
    }
  }}
/>
