<script lang="ts">
  import AppPage from "../../../app_page.svelte"
  import PropertyList from "$lib/ui/property_list.svelte"
  import { client } from "$lib/api_client"
  import { KilnError, createKilnError } from "$lib/utils/error_handlers"
  import { page } from "$app/stores"
  import { goto } from "$app/navigation"
  import type {
    ExternalToolServerApiDescription,
    Task,
    TaskRunConfig,
    KilnTaskServerProperties,
  } from "$lib/types"
  import {
    load_available_models,
    load_model_info,
    model_info,
    load_available_tools,
    get_task_composite_id,
    available_tools,
    ui_state,
  } from "$lib/stores"
  import Warning from "$lib/ui/warning.svelte"
  import { formatDate } from "$lib/utils/formatters"
  import {
    load_task_run_configs,
    run_configs_by_task_composite_id,
  } from "$lib/stores/run_configs_store"
  import {
    getRunConfigUiProperties,
    getRunConfigInputTransform,
  } from "$lib/utils/run_config_formatters"
  import {
    load_task_prompts,
    prompts_by_task_composite_id,
  } from "$lib/stores/prompts_store"
  import type { UiProperty } from "$lib/ui/property_list"
  import InputTransformModal from "$lib/ui/run_config_component/input_transform_modal.svelte"
  import {
    add_sub_agent_link,
    run_configs_breadcrumb,
    sub_agents_link,
  } from "$lib/utils/link_builder"

  import { agentInfo } from "$lib/agent"
  $: project_id = $page.params.project_id!
  $: tool_server_id = $page.params.tool_server_id!
  $: agentInfo.set({
    name: "Sub-Agent Detail",
    description: `Sub-agent (Kiln task tool) with tool server ID ${tool_server_id} in project ID ${project_id}. Name: ${tool_server?.name ?? "[loading]"}. Shows its task, its run configuration and when to use it.`,
  })
  $: is_archived = tool_server
    ? (tool_server.properties as KilnTaskServerProperties).is_archived
    : false

  let task: Task | null = null
  let run_config: TaskRunConfig | null = null
  let tool_server: ExternalToolServerApiDescription | null = null
  let loading = true
  let loading_error: KilnError | null = null
  let archive_error: KilnError | null = null
  let unarchive_error: KilnError | null = null
  let archive_loading = false
  let run_config_properties: UiProperty[] = []
  let task_id_for_run_config: string | null = null
  let input_transform_modal: InputTransformModal | null = null

  $: if (project_id && tool_server_id) {
    tool_server = null
    task = null
    run_config = null
    task_id_for_run_config = null
    archive_error = null
    unarchive_error = null
    archive_loading = false
    load_sub_agent(project_id, tool_server_id)
  }

  /** False for the answers that arrive after a link has led to another sub-agent. */
  const is_current = (req_project_id: string, req_tool_server_id: string) =>
    req_project_id === project_id && req_tool_server_id === tool_server_id

  async function load_sub_agent(
    req_project_id: string,
    req_tool_server_id: string,
  ) {
    await fetch_tool_server(req_project_id, req_tool_server_id)
    if (!is_current(req_project_id, req_tool_server_id)) return
    await Promise.all([
      load_available_models(),
      load_model_info(),
      load_available_tools(req_project_id),
    ])
  }

  // Use a separate reactive statement to trigger data loading when tool_server changes
  $: if (tool_server) {
    load_tool_server_data(tool_server)
  }

  async function load_tool_server_data(
    tool_server: ExternalToolServerApiDescription,
  ) {
    const req_project_id = project_id
    const req_tool_server_id = tool_server_id
    const properties = tool_server.properties as KilnTaskServerProperties
    const task_id = properties.task_id

    if (task_id) {
      // Load task data
      try {
        const fetched_task = await get_task(task_id)
        if (!is_current(req_project_id, req_tool_server_id)) return
        task = fetched_task
      } catch (err) {
        console.error("Failed to fetch task:", err)
      }

      // Load prompts for the task
      await load_task_prompts(req_project_id, task_id)

      // Load run configs and find the specific one
      const run_config_id = properties.run_config_id
      if (run_config_id) {
        try {
          await load_task_run_configs(req_project_id, task_id)
          if (!is_current(req_project_id, req_tool_server_id)) return
          const run_configs =
            $run_configs_by_task_composite_id[
              get_task_composite_id(req_project_id, task_id)
            ]
          run_config =
            run_configs?.find((rc) => rc.id === run_config_id) || null
          task_id_for_run_config = task_id
        } catch (err) {
          console.error("Failed to load run configs:", err)
        }
      }
    }
  }

  async function get_task(task_id: string): Promise<Task> {
    if (!project_id || !task_id) {
      throw new Error("Project or task ID not set.")
    }
    const { data: task_response, error: get_error } = await client.GET(
      "/api/projects/{project_id}/tasks/{task_id}",
      {
        params: {
          path: {
            project_id,
            task_id,
          },
        },
      },
    )
    if (get_error) {
      throw get_error
    }
    if (!task_response) {
      throw new Error("No task data returned from API.")
    }
    return task_response
  }

  async function fetch_tool_server(
    req_project_id: string,
    req_tool_server_id: string,
  ) {
    try {
      loading = true
      loading_error = null

      // Fetch the specific tool by ID
      const { data, error } = await client.GET(
        "/api/projects/{project_id}/tool_servers/{tool_server_id}",
        {
          params: {
            path: {
              project_id: req_project_id,
              tool_server_id: req_tool_server_id,
            },
          },
        },
      )
      if (!is_current(req_project_id, req_tool_server_id)) return

      if (error) {
        throw error
      }

      tool_server = data as ExternalToolServerApiDescription
    } catch (err) {
      if (!is_current(req_project_id, req_tool_server_id)) return
      loading_error = createKilnError(err)
    } finally {
      if (is_current(req_project_id, req_tool_server_id)) loading = false
    }
  }

  function go_back() {
    goto(sub_agents_link(project_id))
  }

  function clone_tool() {
    if (!tool_server) {
      return
    }

    const properties = tool_server.properties as KilnTaskServerProperties
    goto(
      add_sub_agent_link(project_id, {
        name: properties.name,
        description: properties.description,
        task_id: properties.task_id,
        run_config_id: properties.run_config_id,
      }),
    )
  }

  function get_tool_properties(tool: ExternalToolServerApiDescription) {
    return [
      { name: "ID", value: tool.id || "N/A" },
      {
        name: "Name",
        value: tool.name || "",
        tooltip: "The name the model sees and calls.",
      },
      {
        name: "When to Use It",
        value: tool.description || "",
        tooltip: "The model reads this to decide when to call it.",
      },
      {
        name: "Created At",
        value: formatDate(tool.created_at ?? undefined),
      },
      { name: "Created By", value: tool.created_by || "N/A" },
    ]
  }

  function get_task_properties(task: Task | null) {
    if (!task) {
      return [{ name: "Status", value: "Task Not Found", error: true }]
    }

    return [
      { name: "ID", value: task.id || "N/A" },
      { name: "Name", value: task.name || "N/A" },
    ]
  }

  $: input_transform = run_config
    ? getRunConfigInputTransform(run_config)
    : null

  $: {
    if (task_id_for_run_config && run_config) {
      const task_prompts =
        $prompts_by_task_composite_id[
          get_task_composite_id(project_id, task_id_for_run_config)
        ] || null
      run_config_properties = getRunConfigUiProperties(
        project_id,
        task_id_for_run_config,
        run_config,
        $model_info,
        task_prompts,
        $available_tools,
        () => input_transform_modal?.show(),
      )
    } else {
      run_config_properties = []
    }
  }

  async function archive() {
    update_archive(true)
  }

  async function unarchive() {
    update_archive(false)
  }

  async function update_archive(is_archived: boolean) {
    if (!tool_server) {
      return
    }

    const req_project_id = project_id
    const req_tool_server_id = tool_server_id
    const properties = tool_server.properties as KilnTaskServerProperties

    try {
      archive_loading = true
      archive_error = null
      unarchive_error = null

      const { error: patch_error } = await client.PATCH(
        "/api/projects/{project_id}/edit_kiln_task_tool/{tool_server_id}",
        {
          params: {
            path: {
              project_id,
              tool_server_id,
            },
          },
          body: {
            name: String(properties.name || ""),
            description: String(properties.description || ""),
            task_id: String(properties.task_id || ""),
            run_config_id: String(properties.run_config_id || ""),
            is_archived: is_archived,
          },
        },
      )
      if (patch_error) {
        throw patch_error
      }
    } catch (e) {
      if (!is_current(req_project_id, req_tool_server_id)) return
      if (is_archived) {
        archive_error = createKilnError(e)
      } else {
        unarchive_error = createKilnError(e)
      }
    } finally {
      try {
        await Promise.all([
          is_current(req_project_id, req_tool_server_id) &&
            fetch_tool_server(req_project_id, req_tool_server_id),
          // Re-load available tools to make sure archived tools aren't shown
          load_available_tools(req_project_id, true),
        ])
      } finally {
        if (is_current(req_project_id, req_tool_server_id)) {
          archive_loading = false
        }
      }
    }
  }
</script>

<div class="max-w-[1400px]">
  <AppPage
    title="Sub-Agent"
    subtitle={tool_server?.name}
    sub_subtitle="Read the Docs"
    sub_subtitle_link="https://docs.kiln.app/docs/agents#multi-actor-interaction-aka-subtasks"
    breadcrumbs={[
      run_configs_breadcrumb(project_id, $ui_state.current_task_id),
      { label: "Sub-Agents", href: sub_agents_link(project_id) },
    ]}
    action_buttons={tool_server
      ? [
          {
            label: "Clone",
            handler: clone_tool,
          },
          {
            label: is_archived ? "Unarchive" : "Archive",
            handler: is_archived ? unarchive : archive,
            loading: archive_loading,
          },
        ]
      : []}
  >
    {#if archive_error}
      <Warning
        warning_message={archive_error.getMessage() ||
          "An unknown error occurred"}
        large_icon={true}
        warning_color="error"
        outline={true}
      />
    {/if}
    {#if unarchive_error}
      <Warning
        warning_message={unarchive_error.getMessage() ||
          "An unknown error occurred"}
        large_icon={true}
        warning_color="error"
        outline={true}
      />
    {/if}
    {#if is_archived}
      <Warning
        warning_message="This sub-agent is archived. Unarchive it to use it again."
        large_icon={true}
        warning_color="warning"
        outline={true}
      />
    {/if}
    {#if loading}
      <div class="w-full min-h-[50vh] flex justify-center items-center">
        <div class="loading loading-spinner loading-lg"></div>
      </div>
    {:else if loading_error}
      <div
        class="w-full min-h-[50vh] flex flex-col justify-center items-center gap-2"
      >
        <div class="font-medium">Error Loading Sub-Agent</div>
        <div class="text-error text-sm">
          {loading_error.getMessage() || "An unknown error occurred"}
        </div>
        <button class="btn btn-primary mt-4" on:click={go_back}>
          Back to Sub-Agents
        </button>
      </div>
    {:else if tool_server}
      <div class="flex flex-col xl:flex-row gap-8 xl:gap-6">
        <div class="w-full xl:flex-1 flex flex-col gap-6">
          <PropertyList
            properties={get_tool_properties(tool_server)}
            title="Properties"
          />
        </div>
        <div class="w-full xl:flex-shrink-0 xl:max-w-96 flex flex-col gap-6">
          <PropertyList properties={get_task_properties(task)} title="Task" />
          <PropertyList properties={run_config_properties} title="Run Config" />
        </div>
      </div>
    {:else}
      <div
        class="w-full min-h-[50vh] flex flex-col justify-center items-center gap-2"
      >
        <div class="font-medium">Sub-Agent Not Found</div>
        <div class="text-gray-500 text-sm">
          The requested sub-agent could not be found.
        </div>
        <button class="btn btn-primary mt-4" on:click={go_back}>
          Back to Sub-Agents
        </button>
      </div>
    {/if}
  </AppPage>
</div>

{#if input_transform}
  <InputTransformModal
    bind:this={input_transform_modal}
    transform={input_transform}
  />
{/if}
