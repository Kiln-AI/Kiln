<script lang="ts">
  import FormElement from "$lib/utils/form_element.svelte"
  import type { OptionGroup } from "$lib/ui/fancy_select_types"
  import { available_tools, load_available_tools } from "$lib/stores"
  import { onMount } from "svelte"
  import type { ToolSetApiDescription } from "$lib/types"
  import { tools_store, tools_store_initialized } from "$lib/stores/tools_store"
  import type { SandboxCodeContext } from "$lib/stores/tools_store"
  import { goto } from "$app/navigation"
  import type { ToolsSelectorSettings } from "./tools_selector_settings"
  import {
    AGENT_TOOL_SET_ORDER,
    build_tool_option_groups,
    selectable_tool_sets,
  } from "./tool_options"
  import {
    openenv_tool_name,
    is_openenv_tool_id,
    keeps_unlisted_openenv_tool,
  } from "$lib/utils/openenv"
  import { load_archived_openenv_server_ids } from "$lib/api/openenv_server_api"
  import { add_sub_agent_link } from "$lib/utils/link_builder"

  export let project_id: string
  export let task_id: string | null = null
  export let label: string = "Tools & Search"
  export let settings: Partial<ToolsSelectorSettings> = {}
  export let tools: string[] = []
  export let single_select_selected_tool: string | null = null // Only used if single_select is true
  export let pending_tool_id: string | null = null

  let tools_store_loaded_task_id: string | null = null
  // Null until read. Only read once a selected tool is an OpenEnv one.
  let archived_openenv_server_ids: Set<string> | null = null
  let archived_openenv_project_id: string | null = null

  let default_tools_selector_settings: ToolsSelectorSettings = {
    mandatory_tools: [],
    description: undefined,
    info_description:
      "Select the tools available to the model. The model may or may not choose to use them.",
    hide_info_description: false,
    hide_create_kiln_task_tool_button: false,
    disabled: false,
    empty_label: "None",
    single_select: false,
    optional: true,
    sandbox_code_context: "none",
    hide_openenv_tools: false,
  }
  $: tools_selector_settings = {
    ...default_tools_selector_settings,
    ...settings,
  }
  $: has_explicit_mandatory_tools = settings.mandatory_tools !== undefined

  onMount(async () => {
    await load_tools(project_id, task_id)
  })

  // Load tools if project_id or task_id changes
  $: load_tools(project_id, task_id)

  // When fine-tuning locks tools to an explicit empty set, clear any stale
  // persisted selections so the bound value matches the disabled UI state.
  $: if (
    tools_selector_settings.disabled &&
    has_explicit_mandatory_tools &&
    Array.isArray(tools_selector_settings.mandatory_tools) &&
    tools_selector_settings.mandatory_tools.length === 0 &&
    tools.length > 0
  ) {
    tools = []
  }

  // Every tool id this picker may hold in `tools`, given its context. The dropdown,
  // a pending ?tool_id= injection and anything already persisted all resolve through
  // this, so filtering the displayed options alone can never leave a context-forbidden
  // tool sitting in the bound value.
  function selectable_tool_ids(
    available_tool_sets: ToolSetApiDescription[] | undefined,
    sandbox_code_context: SandboxCodeContext,
    hide_openenv_tools: boolean,
  ): Set<string> {
    const ids = new Set<string>()
    for (const tool_set of selectable_tool_sets(
      available_tool_sets,
      sandbox_code_context,
    )) {
      if (hide_openenv_tools && tool_set.type === "openenv") {
        continue
      }
      for (const tool of tool_set.tools) {
        ids.add(tool.id)
      }
    }
    return ids
  }

  async function load_tools(project_id: string, task_id: string | null) {
    // Load available tools
    load_available_tools(project_id)

    if (!task_id) {
      // Clone so fancy_select's in-place push (selected_values.push) doesn't
      // mutate the shared mandatory_tools array and retroactively disable
      // the option the user just selected.
      tools = [...(tools_selector_settings.mandatory_tools || [])]
      tools_store_loaded_task_id = null
    } else if (task_id !== tools_store_loaded_task_id) {
      // load selected tools for this task from tools_store
      await tools_store_initialized
      const existing_tools =
        $tools_store.selected_tool_ids_by_task_id[task_id] || []

      // Combine mandatory tools with existing selected tools
      const combined_tools = [
        ...(tools_selector_settings.mandatory_tools || []),
        ...existing_tools,
      ]
      // Remove duplicates while preserving order (mandatory tools first)
      tools = [...new Set(combined_tools)]

      tools_store_loaded_task_id = task_id
    }

    apply_pending_tool()
  }

  function apply_pending_tool() {
    if (!pending_tool_id || tools.includes(pending_tool_id)) {
      return
    }
    // A ?tool_id= in the URL is untrusted input, so it earns a selection only if
    // this picker could have offered the tool itself.
    const selectable = selectable_tool_ids(
      $available_tools[project_id],
      tools_selector_settings.sandbox_code_context,
      tools_selector_settings.hide_openenv_tools,
    )
    if (!selectable.has(pending_tool_id)) {
      return
    }
    tools = [...new Set([...tools, pending_tool_id])]
  }

  // If tools load after initial render, re-apply pending tool
  $: if (pending_tool_id && $available_tools[project_id]) {
    apply_pending_tool()
  }

  $: if (
    !tools_selector_settings.hide_openenv_tools &&
    tools.some(is_openenv_tool_id)
  ) {
    load_archived_openenv_servers(project_id)
  }

  async function load_archived_openenv_servers(project_id: string) {
    if (archived_openenv_project_id === project_id) {
      return
    }
    archived_openenv_project_id = project_id
    archived_openenv_server_ids = null
    try {
      const ids = await load_archived_openenv_server_ids(project_id)
      if (archived_openenv_project_id === project_id) {
        archived_openenv_server_ids = ids
      }
    } catch {
      // Unknown archive state keeps every OpenEnv tool, as for an offline server.
      if (archived_openenv_project_id === project_id) {
        archived_openenv_server_ids = new Set()
      }
    }
  }

  $: drop_unselectable_tools(
    $available_tools[project_id],
    tools,
    tools_selector_settings.sandbox_code_context,
    tools_selector_settings.hide_openenv_tools,
    archived_openenv_server_ids ?? new Set(),
  )

  // Update tools_store when tools changes, only after initial load so we don't
  // update it with the empty initial value. Ordered after drop_unselectable_tools
  // so a forbidden selection is never persisted, not even transiently.
  $: if (task_id && tools && tools_store_loaded_task_id === task_id) {
    tools_store.update((state) => ({
      ...state,
      selected_tool_ids_by_task_id: {
        ...state.selected_tool_ids_by_task_id,
        [task_id]: tools,
      },
    }))
  }

  // Drop anything this picker may not hold: tools the server no longer offers
  // (server offline or archived, tool removed), tools its sandboxed-code
  // context forbids, and OpenEnv tools when the picker hides them.
  // This is the write-path counterpart to the dropdown's filtering — without it a
  // selection that was persisted earlier, or injected via ?tool_id=, would survive
  // in `tools` and be saved back out.
  function drop_unselectable_tools(
    available_tool_sets: ToolSetApiDescription[] | undefined,
    current_tools: string[],
    sandbox_code_context: SandboxCodeContext,
    hide_openenv_tools: boolean,
    archived_openenv_server_ids: Set<string>,
  ) {
    if (
      !available_tool_sets ||
      !project_id ||
      !current_tools ||
      current_tools.length === 0
    ) {
      return
    }

    const selectable = selectable_tool_ids(
      available_tool_sets,
      sandbox_code_context,
      hide_openenv_tools,
    )

    const keep = (tool_id: string) =>
      selectable.has(tool_id) ||
      (!hide_openenv_tools &&
        keeps_unlisted_openenv_tool(tool_id, archived_openenv_server_ids))
    const dropped = current_tools.filter((tool_id) => !keep(tool_id))

    if (dropped.length > 0) {
      console.warn("Removing tools not selectable in this picker:", dropped)
      tools = current_tools.filter(keep)
    }
  }

  function get_tool_options(
    available_tool_sets: ToolSetApiDescription[] | undefined,
    sandbox_code_context: SandboxCodeContext,
    hide_openenv_tools: boolean,
  ): OptionGroup[] {
    return build_tool_option_groups(available_tool_sets, {
      value_field: "id",
      sandbox_code_context,
      set_order: hide_openenv_tools
        ? AGENT_TOOL_SET_ORDER.filter((set_type) => set_type !== "openenv")
        : AGENT_TOOL_SET_ORDER,
      option_disabled: (tool) =>
        tools_selector_settings.mandatory_tools
          ? tools_selector_settings.mandatory_tools.includes(tool.id)
          : false,
      group_action: (tool_set_type) => {
        if (
          tool_set_type !== "kiln_task" ||
          tools_selector_settings.hide_create_kiln_task_tool_button
        ) {
          return undefined
        }
        return {
          action_label: "Create New",
          action_handler: () => {
            goto(add_sub_agent_link(project_id))
          },
          // Keep the group when the project has no Kiln task tools yet, so the
          // "Create New" button stays discoverable.
          empty_group_label: "Kiln Tasks as Sub-Agents",
        }
      },
    })
  }

  $: common_props = {
    id: "tools",
    label,
    description: tools_selector_settings.description,
    info_description: tools_selector_settings.hide_info_description
      ? undefined
      : tools_selector_settings.info_description,
    fancy_select_options: get_tool_options(
      $available_tools[project_id],
      tools_selector_settings.sandbox_code_context,
      tools_selector_settings.hide_openenv_tools,
    ),
    empty_label:
      tools_selector_settings.empty_label ??
      default_tools_selector_settings.empty_label,
    empty_state_message:
      $available_tools[project_id] === undefined
        ? "Loading tools..."
        : "No Tools Available",
    empty_state_subtitle: "Add Tools",
    empty_state_link: `/tools/${project_id}/add_tools`,
    disabled: tools_selector_settings.disabled,
    optional: tools_selector_settings.optional,
    // drop_unselectable_tools keeps an offline OpenEnv server's tools, which
    // have no option, so the label names them from their ids.
    unlisted_value_label: (value: unknown) =>
      typeof value === "string" ? openenv_tool_name(value) : null,
  }
</script>

<div>
  {#if tools_selector_settings.single_select}
    <FormElement
      {...common_props}
      inputType="fancy_select"
      bind:value={single_select_selected_tool}
    />
  {:else}
    <FormElement
      {...common_props}
      inputType="multi_select"
      bind:value={tools}
    />
  {/if}
</div>
