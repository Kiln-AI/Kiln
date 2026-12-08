<script lang="ts">
  import { show_alert } from "$lib/stores/alert_dialog_store"
  import { createKilnError } from "$lib/utils/error_handlers"
  import { goto } from "$app/navigation"
  import AppPage from "../../../app_page.svelte"
  import { page } from "$app/stores"
  import KilnSection from "$lib/ui/kiln_section.svelte"
  import { client } from "$lib/api_client"
  import type { McpServerKeyValuePair } from "$lib/tools"
  import { uncache_available_tools, ui_state } from "$lib/stores"
  import FeatureCarousel from "$lib/ui/feature_carousel.svelte"
  import posthog from "posthog-js"

  import { agentInfo } from "$lib/agent"
  $: project_id = $page.params.project_id!
  $: agentInfo.set({
    name: "Add Tools",
    description: `Add tools to project ID ${project_id}. Choose from local MCP, remote MCP, Kiln task tools, and pre-made tool servers.`,
  })

  type BaseMcpServer = {
    name: string
    subtitle: string
    description: string
  }

  type RemoteMcpServer = BaseMcpServer & {
    server_url: string
    headers: McpServerKeyValuePair[]
  }

  type LocalMcpServer = BaseMcpServer & {
    command: string
    args: string[]
    env_vars: McpServerKeyValuePair[]
    installation_instruction: string
  }

  // Helper function to navigate to remote MCP page with pre-filled data
  function connectRemoteMcp(item: RemoteMcpServer) {
    goto(`/tools/${project_id}/add_tools/remote_mcp`, {
      state: {
        name: item.name + " " + item.subtitle,
        description: item.description,
        server_url: item.server_url,
        headers: item.headers,
      },
    })
  }

  function connectLocalMcp(item: LocalMcpServer) {
    goto(`/tools/${project_id}/add_tools/local_mcp`, {
      state: {
        name: item.name + " " + item.subtitle,
        description: item.description,
        command: item.command,
        args: item.args,
        env_vars: item.env_vars,
        installation_instruction: item.installation_instruction,
      },
    })
  }

  const sampleRemoteMcpServers: RemoteMcpServer[] = []

  const sampleLocalMcpServers: LocalMcpServer[] = [
    {
      name: "Linux Sandbox",
      subtitle: "by Kiln",
      description:
        "Give your agents the ability to run Linux commands in a sandboxed environment.",
      command: "uvx",
      args: ["kilntainers"],
      env_vars: [],
      installation_instruction:
        "**You must have Docker desktop and uv installed.** Instructions: [Docker](https://www.docker.com), [uv](https://docs.astral.sh/uv/getting-started/installation/). If you had to install uv, restart Kiln before connecting the server.\nSee [Kilntainer docs](https://github.com/Kiln-AI/kilntainers) for advanced options like using Podman or cloud-hosted containers from Modal or E2B.",
    },
    {
      name: "Web Search & Scrape",
      subtitle: "by Firecrawl",
      description: "Search the web and scrape websites into text.",
      command: "npx",
      args: ["-y", "firecrawl-mcp"],
      env_vars: [
        {
          key: "FIRECRAWL_API_KEY",
          value: "",
          placeholder: "Your Firecrawl API Key",
          is_secret: true,
        },
      ],
      installation_instruction:
        "**You must have Node.js installed.** [Instructions](https://nodejs.org).\nIf you had to install node, restart Kiln before connecting the server.",
    },
    {
      name: "Run Python Code",
      subtitle: "by Pydantic",
      description: "Run Python code in a sandboxed environment.",
      command: "deno",
      args: [
        "run",
        "-N",
        "-R=node_modules",
        "-W=node_modules",
        "--node-modules-dir=auto",
        "jsr:@pydantic/mcp-run-python",
        "stdio",
      ],
      env_vars: [],
      installation_instruction:
        "**You must have Deno, a JavaScript runtime, installed.** [Instructions](https://deno.com).\nIf you had to install Deno, restart Kiln before connecting the server.",
    },
    {
      name: "Memory",
      subtitle: "by Anthropic",
      description: "Save and retrieve information to a local knowledge graph.",
      command: "npx",
      args: ["-y", "@modelcontextprotocol/server-memory"],
      env_vars: [],
      installation_instruction:
        "**You must have Node.js installed.** [Instructions](https://nodejs.org).\nIf you had to install Node.js, restart Kiln before connecting the server.",
    },
  ]

  const sample_tools = [
    {
      name: "Math Tools Demo",
      subtitle: "by Kiln",
      description:
        "One click to try out tool calling, for simple math operations.",
      on_click: () => enable_demo_tools(),
    },
    {
      name: "Search Tool (RAG)",
      subtitle: "by Kiln",
      description:
        "Build a search tool to retrieve information from custom documents.",
      on_click: () => goto(`/docs/rag_configs/${project_id}/add_search_tool`),
    },
    {
      name: "Kiln Task as Tool",
      subtitle: "by Kiln",
      description:
        "Build smarter workflows with Kiln tasks as tools, acting as subtasks.",
      on_click: () => goto(`/tools/${project_id}/add_tools/kiln_task`),
    },
    {
      name: "Code Tool",
      subtitle: "by Kiln",
      description:
        "Write a Python function that runs as a tool, and can call other tools.",
      on_click: () => goto(`/tools/${project_id}/add_tools/code_tool`),
    },
    ...sampleLocalMcpServers.map((tool) => ({
      ...tool,
      on_click: () => connectLocalMcp(tool),
    })),
    ...sampleRemoteMcpServers.map((tool) => ({
      ...tool,
      on_click: () => connectRemoteMcp(tool),
    })),
  ]

  async function enable_demo_tools() {
    try {
      const { error } = await client.POST("/api/demo_tools", {
        params: {
          query: {
            enable_demo_tools: true,
          },
        },
      })
      if (error) {
        throw error
      }

      posthog.capture("enable_demo_tools", {})

      // Delete the project_id from the available_tools, so next load it loads the updated list.
      uncache_available_tools(project_id)
      goto(`/tools/${project_id}`)
    } catch (error) {
      console.error(error)
      show_alert({
        title: "Failed to Enable Demo Tools",
        message:
          createKilnError(error).getMessage() || "An unknown error occurred.",
      })
    }
  }
</script>

<AppPage
  title="Add Tools"
  sub_subtitle="Read the Docs"
  sub_subtitle_link="https://docs.kiln.app/docs/tools-and-mcp#connecting-tools"
  breadcrumbs={[
    {
      label: "Optimize",
      href: `/optimize/${project_id}/${$ui_state.current_task_id}`,
    },
    {
      label: "Tools",
      href: `/tools/${project_id}`,
    },
  ]}
>
  <div>
    <h2 class="text-lg font-medium text-gray-900 mb-3">Suggested Tools</h2>
    <FeatureCarousel features={sample_tools} />
    <div class="max-w-4xl mt-8">
      <KilnSection
        title="Custom Tools"
        items={[
          {
            type: "settings",
            name: "Search Tools (RAG)",
            description:
              "Create a tool to search for information in documents.",
            button_text: "Create",
            href: `/docs/rag_configs/${project_id}/add_search_tool`,
          },
          {
            type: "settings",
            name: "Kiln Task as Tool",
            description:
              "Allow your tasks to call another Kiln task, as a tool call.",
            button_text: "Create",
            on_click: () => goto(`/tools/${project_id}/add_tools/kiln_task`),
          },
          {
            type: "settings",
            name: "Code Tool",
            description:
              "Write a Python function that runs as a tool, and can call other tools.",
            button_text: "Create",
            on_click: () => goto(`/tools/${project_id}/add_tools/code_tool`),
          },
          {
            type: "settings",
            name: "Remote MCP Servers",
            description:
              "Connect to remote MCP servers to add tools to your project.",
            button_text: "Connect",
            on_click: () => goto(`/tools/${project_id}/add_tools/remote_mcp`),
          },
          {
            type: "settings",
            name: "Local MCP Servers",
            description:
              "Connect to local MCP servers to add tools to your project.",
            button_text: "Connect",
            on_click: () => goto(`/tools/${project_id}/add_tools/local_mcp`),
          },
          {
            type: "settings",
            name: "OpenEnv Servers",
            description:
              "Connect to OpenEnv servers to add tools to your project.",
            button_text: "Connect",
            on_click: () => goto(`/tools/${project_id}/add_tools/openenv`),
          },
        ]}
      />
    </div>
  </div>
</AppPage>
