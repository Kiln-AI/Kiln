<script lang="ts">
  import { show_error_alert } from "$lib/stores/alert_dialog_store"
  import { goto } from "$app/navigation"
  import AppPage from "../../../app_page.svelte"
  import { page } from "$app/stores"
  import OptionList from "$lib/ui/option_list.svelte"
  import type { OptionListItem } from "$lib/ui/option_list_types"
  import SettingsHeader from "$lib/ui/settings_header.svelte"
  import CloudIcon from "$lib/ui/icons/cloud_icon.svelte"
  import CubeIcon from "$lib/ui/icons/cube_icon.svelte"
  import CodeIcon from "$lib/ui/icons/eval_types/code_eval_icon.svelte"
  import SearchIcon from "$lib/ui/icons/search_icon.svelte"
  import LaptopIcon from "$lib/ui/icons/laptop_icon.svelte"
  import SubAgentsIcon from "$lib/ui/icons/sub_agents_icon.svelte"
  import { client } from "$lib/api_client"
  import type { McpServerKeyValuePair } from "$lib/tools"
  import { uncache_available_tools, ui_state } from "$lib/stores"
  import posthog from "posthog-js"
  import {
    add_sub_agent_link,
    run_configs_breadcrumb,
  } from "$lib/utils/link_builder"

  import { agentInfo } from "$lib/agent"
  $: project_id = $page.params.project_id!
  $: agentInfo.set({
    name: "Add Tools",
    description: `Add tools to project ID ${project_id}. Choose from local MCP, remote MCP, sub-agents (Kiln task tools), and pre-made tool servers.`,
  })

  type BaseMcpServer = {
    name: string
    subtitle: string
    /** Fills in the server's description on the page that connects it. */
    description: string
    /** Shows in the list of examples when the description is too long for it. */
    short_description?: string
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
      short_description: "Run Linux commands in a sandbox.",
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

  // The id of each option is the page it opens.
  let kiln_tools: OptionListItem[]
  $: kiln_tools = [
    {
      id: `/docs/rag_configs/${project_id}/add_search_tool`,
      name: "Search Tool (RAG)",
      description: "Let your agent search your documents.",
      icon: SearchIcon,
    },
    {
      id: `/tools/${project_id}/add_tools/code_tool`,
      name: "Code Tool",
      description: "Write a Python function as a tool.",
      icon: CodeIcon,
    },
    {
      id: add_sub_agent_link(project_id),
      name: "Kiln Task as Sub-Agent",
      description: "Let your agent call another task.",
      icon: SubAgentsIcon,
    },
  ]

  let servers: OptionListItem[]
  $: servers = [
    {
      id: `/tools/${project_id}/add_tools/remote_mcp`,
      name: "Remote MCP Server",
      description: "Connect to an MCP server on the web.",
      icon: CloudIcon,
    },
    {
      id: `/tools/${project_id}/add_tools/local_mcp`,
      name: "Local MCP Server",
      description: "Run an MCP server on this computer.",
      icon: LaptopIcon,
    },
    {
      id: `/tools/${project_id}/add_tools/openenv`,
      name: "OpenEnv Server",
      description: "Connect to a running OpenEnv server.",
      icon: CubeIcon,
    },
  ]

  const example_tools: (BaseMcpServer & { on_click: () => void })[] = [
    ...sampleLocalMcpServers.map((server) => ({
      ...server,
      on_click: () => connectLocalMcp(server),
    })),
    ...sampleRemoteMcpServers.map((server) => ({
      ...server,
      on_click: () => connectRemoteMcp(server),
    })),
    {
      name: "Math Tools Demo",
      subtitle: "by Kiln",
      description: "Try tool calling with simple math, in one click.",
      on_click: enable_demo_tools,
    },
  ]

  // Between these widths of the page's content, the cards next to the list of
  // examples are so narrow that some of their texts take two lines. All of them
  // get that height then, so that the rows of the two columns line up.
  let content_width = 0
  $: two_line_descriptions = content_width >= 926 && content_width < 1100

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
      show_error_alert("Failed to Enable Demo Tools", error)
    }
  }
</script>

<div class="max-w-[1400px]">
  <AppPage
    title="Add Tools"
    subtitle="Give your agents new abilities."
    sub_subtitle="Read the Docs"
    sub_subtitle_link="https://docs.kiln.app/docs/tools-and-mcp#connecting-tools"
    breadcrumbs={[
      run_configs_breadcrumb(project_id, $ui_state.current_task_id),
      {
        label: "Tools",
        href: `/tools/${project_id}`,
      },
    ]}
  >
    <div class="choices" bind:clientWidth={content_width}>
      <div class="layout">
        <div class="cards">
          <section class="flex flex-col gap-3">
            <SettingsHeader title="Kiln Tools" show_divider={false} />
            <OptionList
              options={kiln_tools}
              select_option={goto}
              {two_line_descriptions}
            />
          </section>
          <section class="flex flex-col gap-3">
            <SettingsHeader title="Connect a Server" show_divider={false} />
            <OptionList
              options={servers}
              select_option={goto}
              {two_line_descriptions}
            />
          </section>
        </div>
        <section class="flex flex-col gap-3">
          <SettingsHeader title="Example Tools" show_divider={false} />
          <ul class="divide-y overflow-hidden rounded-lg border">
            {#each example_tools as { name, subtitle, description, short_description, on_click }}
              <li>
                <button
                  type="button"
                  class="w-full px-4 py-3 text-left text-sm hover:bg-base-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-primary/50"
                  on:click={on_click}
                >
                  <span class="font-medium">{name}</span>
                  <span class="whitespace-nowrap text-xs text-gray-500"
                    >{subtitle}</span
                  >
                  <span class="mt-0.5 block text-gray-500"
                    >{short_description ?? description}</span
                  >
                </button>
              </li>
            {/each}
          </ul>
        </section>
      </div>
    </div>
  </AppPage>
</div>

<style>
  .choices {
    container-type: inline-size;
  }

  .layout {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: 3rem;
  }

  .cards {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    align-items: start;
    gap: 2rem 1.5rem;
  }

  /* The narrowest page that fits two columns of cards with every text on one
     line. The Assistant panel narrows the page, so the window's width doesn't
     tell. */
  @container (min-width: 796px) {
    .cards {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }
  }

  @container (min-width: 926px) {
    .layout {
      grid-template-columns: minmax(0, 1fr) 16rem;
    }
  }
</style>
