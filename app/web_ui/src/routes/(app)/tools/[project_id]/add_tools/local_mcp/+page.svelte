<script lang="ts">
  import AppPage from "../../../../app_page.svelte"
  import EditLocalTool from "./edit_local_tool.svelte"
  import { page } from "$app/stores"
  import { ui_state } from "$lib/stores"
  import { run_configs_breadcrumb } from "$lib/utils/link_builder"
  import { agentInfo } from "$lib/agent"

  $: project_id = $page.params.project_id!
  $: agentInfo.set({
    name: "Connect Local MCP Server",
    description: `Connect a local MCP server to project ID ${project_id}. Add external tools via Model Context Protocol.`,
  })
</script>

<AppPage
  title="Connect Local MCP Server"
  subtitle="Connect to a local Model Context Protocol (MCP) server to add external
        tools to your project."
  sub_subtitle="Read the Docs"
  sub_subtitle_link="https://docs.kiln.app/docs/tools-and-mcp#connecting-local-mcp-servers"
  breadcrumbs={[
    run_configs_breadcrumb(project_id, $ui_state.current_task_id),
    {
      label: "Tools",
      href: `/tools/${project_id}`,
    },
    {
      label: "Add Tools",
      href: `/tools/${project_id}/add_tools`,
    },
  ]}
>
  <EditLocalTool />
</AppPage>
