<script lang="ts">
  import AppPage from "../../../../app_page.svelte"
  import EditRemoteTool from "./edit_remote_tool.svelte"
  import { page } from "$app/stores"
  import { ui_state } from "$lib/stores"
  import { run_configs_breadcrumb } from "$lib/utils/link_builder"
  import { agentInfo } from "$lib/agent"

  $: project_id = $page.params.project_id!
  $: agentInfo.set({
    name: "Connect Remote MCP Server",
    description: `Connect a remote MCP server to project ID ${project_id}. Add external tools via Model Context Protocol.`,
  })
</script>

<AppPage
  title="Connect Remote MCP Server"
  subtitle="Connect to a remote Model Context Protocol (MCP) server to add external
        tools to your project."
  sub_subtitle="Read the Docs"
  sub_subtitle_link="https://docs.kiln.app/docs/tools-and-mcp#connecting-remote-mcp-servers"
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
  <EditRemoteTool />
</AppPage>
