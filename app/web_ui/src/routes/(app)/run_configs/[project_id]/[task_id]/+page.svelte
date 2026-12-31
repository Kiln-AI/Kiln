<script lang="ts">
  import { show_error_alert } from "$lib/stores/alert_dialog_store"
  import AppPage from "../../../app_page.svelte"
  import { page } from "$app/stores"
  import {
    available_tools,
    get_task_composite_id,
    load_available_tools,
    load_model_info,
    load_task,
    model_info,
  } from "$lib/stores"
  import { load_task_prompts } from "$lib/stores/prompts_store"
  import {
    load_task_run_configs,
    run_configs_by_task_composite_id,
    update_task_default_run_config,
  } from "$lib/stores/run_configs_store"
  import { createKilnError, KilnError } from "$lib/utils/error_handlers"
  import { isKilnAgentRunConfig, isMcpRunConfig } from "$lib/types"
  import type { Task, TaskRunConfig } from "$lib/types"
  import { prompts_by_task_composite_id } from "$lib/stores/prompts_store"
  import {
    getRunConfigModelDisplayName,
    getRunConfigPromptDisplayName,
    getRunConfigInputTransformSummaryLabel,
  } from "$lib/utils/run_config_formatters"
  import {
    compare_run_configs_link,
    CREATE_RUN_CONFIG_HASH,
    experiment_lineage_link,
    run_config_link,
    tool_link,
  } from "$lib/utils/link_builder"
  import { formatDate } from "$lib/utils/formatters"
  import {
    get_tools_property_info,
    split_tool_and_skill_ids,
  } from "$lib/stores/tools_store"
  import { goto } from "$app/navigation"
  import TableActionMenu from "$lib/ui/table_action_menu.svelte"
  import CreateNewRunConfigDialog from "$lib/ui/run_config_component/create_new_run_config_dialog.svelte"
  import { client } from "$lib/api_client"
  import CubeIcon from "$lib/ui/icons/cube_icon.svelte"
  import StarIcon from "$lib/ui/icons/star_icon.svelte"
  import BadgeList from "$lib/ui/badge_list.svelte"
  import Intro from "$lib/ui/intro.svelte"
  import {
    read_chart_url,
    write_chart_url,
    type ChartUrlState,
  } from "$lib/utils/compare/chart_url"
  import { MAX_COLUMNS } from "$lib/utils/compare/compare_url"
  import { has_experiment_evolution } from "$lib/utils/lineage/lineage_graph"
  import RunConfigsOverview from "./run_configs_overview.svelte"

  import { agentInfo } from "$lib/agent"
  $: project_id = $page.params.project_id!
  $: task_id = $page.params.task_id!

  let loading = true
  let error: KilnError | null = null
  let task: Task | null = null

  type SortableColumn =
    | "starred"
    | "name"
    | "prompt"
    | "model"
    | "type"
    | "created_at"
  let sortColumn: SortableColumn = "created_at"
  let sortDirection: "asc" | "desc" = "desc"

  let create_run_config_dialog: CreateNewRunConfigDialog | null = null

  /** The chart's metrics and scales, which are also in the URL. */
  let axes = read_chart_url($page.url.searchParams)

  const MIN_TO_COMPARE = 2
  let select_mode: boolean = false
  let selected_run_configs: Set<string> = new Set()

  function toggle_selection(config_id: string) {
    if (selected_run_configs.has(config_id)) {
      selected_run_configs.delete(config_id)
    } else if (selected_run_configs.size < MAX_COLUMNS) {
      selected_run_configs.add(config_id)
    }
    selected_run_configs = selected_run_configs
  }

  function handleCompare() {
    if (selected_run_configs.size < MIN_TO_COMPARE) return
    goto(
      compare_run_configs_link(project_id, task_id, [...selected_run_configs]),
    )
  }

  function cancelSelection() {
    select_mode = false
    selected_run_configs = new Set()
  }

  async function handleNewRunConfigCreated() {
    await load_task_run_configs(project_id, task_id, true)
  }

  $: if (project_id && task_id) {
    cancelSelection()
    load_task_data(project_id, task_id)
  }

  async function load_task_data(req_project_id: string, req_task_id: string) {
    loading = true
    error = null
    axes = read_chart_url($page.url.searchParams)
    load_available_tools(req_project_id)
    try {
      await Promise.all([
        load_model_info(),
        load_task_prompts(req_project_id, req_task_id),
        // some run configs are created server-side as a result of async jobs
        // frontend does not know about them until the store is refreshed
        load_task_run_configs(req_project_id, req_task_id, true),
      ])
      const loaded_task = await load_task(req_project_id, req_task_id)
      if (req_project_id !== project_id || req_task_id !== task_id) return
      if (!loaded_task) {
        throw new Error("Task not found")
      }
      task = loaded_task
    } catch (e) {
      if (req_project_id !== project_id || req_task_id !== task_id) return
      error = createKilnError(e)
    } finally {
      if (req_project_id === project_id && req_task_id === task_id) {
        loading = false
      }
    }
  }

  $: if (!loading && !error && $page.url.hash === CREATE_RUN_CONFIG_HASH) {
    create_run_config_dialog?.show()
  }

  // Runs for a new `$page.url` too: the sidebar's link to this page has no axes,
  // so a click on it here takes them out of the URL.
  $: if (!loading && !error) update_url($page.url, axes)

  function update_url(url: URL, axes: ChartUrlState) {
    const next = write_chart_url(url.searchParams, axes).toString()
    // The hash goes as soon as its dialog opens, so that Reload, Back and
    // Forward don't open it again.
    if (url.hash || next !== url.searchParams.toString()) {
      goto(next ? `${url.pathname}?${next}` : url.pathname, {
        replaceState: true,
        noScroll: true,
        keepFocus: true,
      })
    }
  }

  $: task_prompts =
    $prompts_by_task_composite_id[get_task_composite_id(project_id, task_id)] ||
    null

  $: run_configs =
    $run_configs_by_task_composite_id[
      get_task_composite_id(project_id, task_id)
    ] || []

  $: is_empty = !loading && !error && run_configs.length === 0
  $: can_compare = run_configs.length >= MIN_TO_COMPARE
  $: has_evolution = has_experiment_evolution(run_configs)

  /** What the Assistant is told is on the page, by how many run configs it has. */
  function describe_contents(count: number): string {
    if (count === 0) {
      return "The task has none yet. The page says what a run configuration is, and the user can create the first one here."
    }
    const list = `Lists all Run Configurations for this task (total count ${count}) with their prompt, model, tools and skills.`
    return count === 1
      ? `${list} The user can create, clone and star them here, and set the task's default.`
      : `${list} Once two of them have an eval score, a chart above the list compares them by any two metrics, such as eval scores and cost. The user can create, clone, star and compare them here, and set the task's default.`
  }

  $: agentInfo.set({
    name: "Run Configs",
    description: [
      `Run configurations for project ID ${project_id}, task ID ${task_id}.`,
      ...(loading || error ? [] : [describe_contents(run_configs.length)]),
    ].join(" "),
  })

  $: default_run_config_id = task?.default_run_config_id

  $: sorted_run_configs = sortRunConfigs(
    run_configs,
    sortColumn,
    sortDirection,
    default_run_config_id,
  )

  const tool_loading_placeholder = {
    value: "Loading..." as const,
    links: undefined as undefined,
  }

  type DisplayInfo = {
    value: string | string[] | "Loading..."
    links: (string | null)[] | undefined
  }

  $: tools_and_skills_by_config_id = ((): Record<
    string,
    { tools: DisplayInfo; skills: DisplayInfo }
  > => {
    const tools = $available_tools

    const entries = sorted_run_configs.map((config) => {
      if (isMcpRunConfig(config.run_config_properties)) {
        const ref = config.run_config_properties.tool_reference
        const name = ref.tool_name ?? "MCP Tool"
        const link = tool_link(project_id, ref.tool_id ?? "")
        return [
          config.id,
          {
            tools: { value: [name], links: [link] },
            skills: { value: "None", links: undefined },
          },
        ] as const
      }
      const all_ids =
        (isKilnAgentRunConfig(config.run_config_properties) &&
          config.run_config_properties.tools_config?.tools) ||
        []
      const { tool_ids, skill_ids } = split_tool_and_skill_ids(all_ids)
      const tools_info =
        tools && tools[project_id]
          ? get_tools_property_info(tool_ids, project_id, tools)
          : { ...tool_loading_placeholder }
      const skills_info =
        tools && tools[project_id]
          ? get_tools_property_info(skill_ids, project_id, tools)
          : { ...tool_loading_placeholder }
      return [config.id, { tools: tools_info, skills: skills_info }] as const
    })

    return Object.fromEntries(entries)
  })()

  function sortRunConfigs(
    configs: TaskRunConfig[],
    column: SortableColumn,
    direction: "asc" | "desc",
    default_id: string | null | undefined,
  ): TaskRunConfig[] {
    if (!configs || configs.length === 0) return []

    return [...configs].sort((a, b) => {
      if (default_id) {
        if (a.id === default_id) return -1
        if (b.id === default_id) return 1
      }

      let aValue: string | number | Date | null | undefined
      let bValue: string | number | Date | null | undefined

      switch (column) {
        case "starred":
          aValue = a.starred ? 1 : 0
          bValue = b.starred ? 1 : 0
          break
        case "name":
          aValue = (a.name || "").toLowerCase()
          bValue = (b.name || "").toLowerCase()
          break
        case "prompt":
          aValue = (
            getRunConfigPromptDisplayName(a, task_prompts) ?? ""
          ).toLowerCase()
          bValue = (
            getRunConfigPromptDisplayName(b, task_prompts) ?? ""
          ).toLowerCase()
          break
        case "model":
          aValue = (
            getRunConfigModelDisplayName(a, $model_info) ?? ""
          ).toLowerCase()
          bValue = (
            getRunConfigModelDisplayName(b, $model_info) ?? ""
          ).toLowerCase()
          break
        case "type":
          aValue = a.run_config_properties.type
          bValue = b.run_config_properties.type
          break
        case "created_at":
          aValue = a.created_at ? new Date(a.created_at).getTime() : 0
          bValue = b.created_at ? new Date(b.created_at).getTime() : 0
          break
        default:
          return 0
      }

      if (!aValue && aValue !== 0) return direction === "asc" ? 1 : -1
      if (!bValue && bValue !== 0) return direction === "asc" ? -1 : 1

      if (aValue < bValue) return direction === "asc" ? -1 : 1
      if (aValue > bValue) return direction === "asc" ? 1 : -1
      return 0
    })
  }

  function handleSort(column: SortableColumn) {
    if (sortColumn === column) {
      sortDirection = sortDirection === "asc" ? "desc" : "asc"
    } else {
      sortColumn = column
      sortDirection = "desc"
    }
  }

  function handleClone(config: TaskRunConfig) {
    create_run_config_dialog?.showClone(config)
  }

  async function handleSetDefault(config: TaskRunConfig) {
    if (!config.id) return
    try {
      await update_task_default_run_config(project_id, task_id, config.id)
      task = await load_task(project_id, task_id)
    } catch (e) {
      show_error_alert("Failed to Set Task Default", e)
    }
  }

  async function toggle_starred(config: TaskRunConfig, event: Event) {
    event.stopPropagation()
    if (!config.id) return
    const new_starred = !config.starred
    try {
      const { error: patch_error } = await client.PATCH(
        "/api/projects/{project_id}/tasks/{task_id}/run_configs/{run_config_id}",
        {
          params: {
            path: { project_id, task_id, run_config_id: config.id },
          },
          body: { starred: new_starred },
        },
      )
      if (patch_error) {
        throw patch_error
      }
    } catch (e) {
      show_error_alert(
        `Failed to ${new_starred ? "Star" : "Unstar"} Run Config`,
        e,
      )
      return
    }
    run_configs_by_task_composite_id.update((configs) => {
      const key = get_task_composite_id(project_id, task_id)
      const updated = (configs[key] || []).map((c) =>
        c.id === config.id ? { ...c, starred: new_starred } : c,
      )
      return { ...configs, [key]: updated }
    })
  }

  type TableColumn = {
    key: string
    label: string
    sortable: boolean
    sortKey?: SortableColumn
    class?: string
    style?: string
  }

  const tableColumns: TableColumn[] = [
    {
      key: "starred",
      label: "",
      sortable: true,
      sortKey: "starred",
      style: "width: 1%;",
      class: "whitespace-nowrap",
    },
    { key: "name", label: "Name", sortable: true, sortKey: "name" },
    { key: "prompt", label: "Prompt", sortable: true, sortKey: "prompt" },
    { key: "model", label: "Model", sortable: true, sortKey: "model" },
    { key: "tools", label: "Tools", sortable: false },
    {
      key: "input_transform",
      label: "Input Transform",
      sortable: false,
    },
    { key: "skills", label: "Skills", sortable: false },
    { key: "type", label: "Type", sortable: true, sortKey: "type" },
    {
      key: "created_at",
      label: "Created At",
      sortable: true,
      sortKey: "created_at",
    },
  ]
</script>

<AppPage
  title="Run Configs"
  subtitle="Saved configs for running your task: model, prompt, tools, and more."
  sub_subtitle="Read the Docs"
  sub_subtitle_link="https://docs.kiln.app/docs/evals-and-specs/evaluations#finding-the-ideal-run-method"
  action_buttons={is_empty
    ? []
    : [
        {
          label: "Create Run Config",
          disabled: loading || error !== null,
          handler: () => create_run_config_dialog?.show(),
          primary: !select_mode,
        },
      ]}
>
  {#if loading}
    <div class="w-full min-h-[50vh] flex justify-center items-center">
      <div class="loading loading-spinner loading-lg"></div>
    </div>
  {:else if error}
    <div class="text-error text-sm">
      {error?.getMessage() || "An unknown error occurred"}
    </div>
  {:else if is_empty}
    <div class="flex flex-col items-center justify-center min-h-[50vh]">
      <Intro
        title="No Run Configs Yet"
        description_paragraphs={[
          "A run config defines how your task runs: its model, prompt, tools, skills, and settings.",
          "Save multiple configs to compare them and find the best one for your task.",
        ]}
        action_buttons={[
          {
            label: "Create Run Config",
            onClick: () => create_run_config_dialog?.show(),
            is_primary: true,
          },
        ]}
      >
        <div slot="icon">
          <div class="h-12 w-12">
            <CubeIcon />
          </div>
        </div>
      </Intro>
    </div>
  {:else}
    <div class="flex flex-col gap-6">
      {#if can_compare}
        {#key get_task_composite_id(project_id, task_id)}
          <RunConfigsOverview
            {project_id}
            {task_id}
            {run_configs}
            model_info={$model_info}
            prompts={task_prompts}
            bind:axes
          />
        {/key}
      {/if}
      <div class="flex flex-col gap-4">
        <!-- The title's basis is the narrowest it gets beside the buttons. When
             both don't fit on one line, the buttons move to their own line under
             the title. -->
        <div class="flex flex-wrap items-center gap-x-8 gap-y-4">
          <div class="grow basis-80">
            <h2 class="text-lg font-medium text-gray-900">All Run Configs</h2>
            {#if has_evolution}
              <div class="text-sm text-gray-500">
                <a
                  href={experiment_lineage_link(project_id, task_id)}
                  class="link">See Experiment Evolution</a
                >
              </div>
            {/if}
          </div>
          <div class="flex flex-wrap items-center gap-3 whitespace-nowrap">
            {#if select_mode}
              <div class="font-light text-sm">
                {selected_run_configs.size} selected{#if selected_run_configs.size >= MAX_COLUMNS}
                  <span class="text-gray-400">{` (max)`}</span>
                {/if}
              </div>
              <button class="btn btn-mid" on:click={cancelSelection}>
                Cancel Selection
              </button>
            {:else if can_compare}
              <button class="btn btn-mid" on:click={() => (select_mode = true)}>
                Compare
              </button>
            {/if}
            {#if selected_run_configs.size >= MIN_TO_COMPARE}
              <button class="btn btn-primary btn-mid" on:click={handleCompare}>
                Compare
              </button>
            {/if}
          </div>
        </div>
        <div class="overflow-x-auto overflow-y-hidden rounded-lg border">
          <table class="table">
            <thead>
              <tr>
                {#if select_mode}
                  <th></th>
                {/if}
                {#each tableColumns as column}
                  {#if column.sortable && column.sortKey}
                    {@const sortKey = column.sortKey}
                    <th
                      on:click={() => handleSort(sortKey)}
                      class="hover:bg-base-200 cursor-pointer {column.class ||
                        ''}"
                      style={column.style || ""}
                    >
                      {column.label}
                      <span class="inline-block w-3 text-center">
                        {sortColumn === sortKey
                          ? sortDirection === "asc"
                            ? "▲"
                            : "▼"
                          : "\u200B"}
                      </span>
                    </th>
                  {:else}
                    <th>
                      {column.label}
                    </th>
                  {/if}
                {/each}
                <th></th>
              </tr>
            </thead>
            <tbody>
              {#each sorted_run_configs as config}
                {@const config_display = config.id
                  ? tools_and_skills_by_config_id[config.id]
                  : undefined}
                {@const tools_info =
                  config_display?.tools || tool_loading_placeholder}
                {@const skills_info = config_display?.skills || {
                  value: "None",
                  links: undefined,
                }}
                {@const is_default = config.id === task?.default_run_config_id}
                {@const is_selected =
                  config.id && selected_run_configs.has(config.id)}
                {@const is_mcp = isMcpRunConfig(config.run_config_properties)}
                {@const transformLabel =
                  getRunConfigInputTransformSummaryLabel(config)}
                <tr
                  class="{select_mode ? '' : 'hover'} cursor-pointer {is_default
                    ? 'bg-base-200'
                    : ''} {select_mode && is_selected ? 'bg-base-200' : ''}"
                  on:click={() => {
                    if (!config.id) return
                    if (select_mode) {
                      toggle_selection(config.id)
                    } else {
                      goto(run_config_link(project_id, task_id, config.id))
                    }
                  }}
                >
                  {#if select_mode}
                    <td>
                      <input
                        type="checkbox"
                        class="checkbox checkbox-sm"
                        aria-label="Select {config.name || 'Unnamed'}"
                        checked={is_selected || false}
                        disabled={!is_selected &&
                          selected_run_configs.size >= MAX_COLUMNS}
                      />
                    </td>
                  {/if}
                  <td class="text-center" on:click|stopPropagation>
                    <button
                      class="w-5 h-5 inline-block {config.starred
                        ? 'text-secondary'
                        : 'text-base-300 hover:text-base-content/30'}"
                      aria-label={config.starred ? "Unstar" : "Star"}
                      on:click={(e) => toggle_starred(config, e)}
                    >
                      <StarIcon filled={config.starred} />
                    </button>
                  </td>
                  <td class="font-medium">
                    <div class="flex items-center gap-2">
                      {config.name || "Unnamed"}
                      {#if is_default}
                        <span class="badge badge-sm badge-primary">Default</span
                        >
                      {/if}
                    </div>
                  </td>
                  <td class="text-gray-500">
                    {getRunConfigPromptDisplayName(config, task_prompts) ??
                      "N/A"}
                  </td>
                  <td class="text-gray-500">
                    {getRunConfigModelDisplayName(config, $model_info) ?? "N/A"}
                  </td>
                  <td class="text-gray-500">
                    <BadgeList
                      items={tools_info.value}
                      links={tools_info.links}
                      collapse
                      modal_title="Tools"
                    />
                  </td>
                  <td class="text-gray-500">
                    {transformLabel ?? "None"}
                  </td>
                  <td class="text-gray-500">
                    <BadgeList
                      items={skills_info.value}
                      links={skills_info.links}
                      collapse
                      modal_title="Skills"
                    />
                  </td>
                  <td>
                    {#if isKilnAgentRunConfig(config.run_config_properties)}
                      <span class="text-gray-500">Agent</span>
                    {:else}
                      <span class="text-gray-500">MCP</span>
                    {/if}
                  </td>
                  <td class="text-sm text-gray-500">
                    {formatDate(config.created_at)}
                  </td>
                  <td class="p-0" on:click|stopPropagation>
                    <TableActionMenu
                      width="w-64"
                      items={[
                        {
                          label: "Clone",
                          onclick: () => handleClone(config),
                          hidden: is_mcp,
                        },
                        {
                          label: "Set as Task Default",
                          onclick: () => handleSetDefault(config),
                          hidden: is_default,
                        },
                        // Not an `href` item: FloatingMenu stops the link's click
                        // from bubbling, so SvelteKit's router never sees it and
                        // the browser reloads the whole app.
                        {
                          label: "Show in Experiment Evolution",
                          onclick: () =>
                            goto(
                              experiment_lineage_link(
                                project_id,
                                task_id,
                                config.id,
                              ),
                            ),
                          hidden: !has_evolution,
                        },
                      ]}
                    />
                  </td>
                </tr>
              {/each}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  {/if}
</AppPage>

<CreateNewRunConfigDialog
  bind:this={create_run_config_dialog}
  {project_id}
  {task}
  new_run_config_created={handleNewRunConfigCreated}
/>
