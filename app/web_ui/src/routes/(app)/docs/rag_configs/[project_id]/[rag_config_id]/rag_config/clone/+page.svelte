<script lang="ts">
  import { page } from "$app/stores"
  import { ui_state } from "$lib/stores"
  import AppPage from "../../../../../../app_page.svelte"
  import { goto } from "$app/navigation"
  import { client } from "$lib/api_client"
  import { createKilnError, KilnError } from "$lib/utils/error_handlers"
  import type { RagConfigWithSubConfigs } from "$lib/types"
  import EditRagConfigForm from "../../../create_rag_config/edit_rag_config_form.svelte"
  import { run_configs_breadcrumb } from "$lib/utils/link_builder"

  import { agentInfo } from "$lib/agent"
  $: project_id = $page.params.project_id!
  $: rag_config_id = $page.params.rag_config_id!
  $: agentInfo.set({
    name: "Clone RAG Config",
    description: `Clone RAG search tool configuration from config ID ${rag_config_id} in project ID ${project_id}. Config name: ${rag_config?.name ?? "[loading]"}.`,
  })

  let loading: boolean = true
  let error: KilnError | null = null
  let rag_config: RagConfigWithSubConfigs | null = null

  $: if (project_id && rag_config_id) {
    get_rag_config(project_id, rag_config_id)
  }

  async function get_rag_config(
    req_project_id: string,
    req_rag_config_id: string,
  ) {
    try {
      loading = true
      const { data: rag_config_data, error: get_rag_config_error } =
        await client.GET(
          "/api/projects/{project_id}/rag_configs/{rag_config_id}",
          {
            params: {
              path: {
                project_id: req_project_id,
                rag_config_id: req_rag_config_id,
              },
            },
          },
        )

      if (req_project_id !== project_id || req_rag_config_id !== rag_config_id)
        return

      if (get_rag_config_error) {
        throw get_rag_config_error
      }

      rag_config = rag_config_data
    } catch (e) {
      if (req_project_id !== project_id || req_rag_config_id !== rag_config_id)
        return
      error = createKilnError(e)
    } finally {
      if (
        req_project_id === project_id &&
        req_rag_config_id === rag_config_id
      ) {
        loading = false
      }
    }
  }
</script>

<div class="max-w-[900px]">
  <AppPage
    title="Clone Search Tool (RAG)"
    subtitle="This creates a new search tool, based on the configuration of the existing tool."
    sub_subtitle="Read the Docs"
    sub_subtitle_link="https://docs.kiln.app/docs/documents-and-search-rag#building-a-search-tool"
    breadcrumbs={[
      run_configs_breadcrumb(project_id, $ui_state.current_task_id),
      {
        label: "Docs & Search",
        href: `/docs/${project_id}`,
      },
      {
        label: "Search Tools",
        href: `/docs/rag_configs/${project_id}`,
      },
    ]}
  >
    {#if loading}
      <div class="w-full min-h-[50vh] flex justify-center items-center">
        <div class="loading loading-spinner loading-lg"></div>
      </div>
    {:else if error}
      <div class="w-full min-h-[50vh] flex justify-center items-center">
        <div class="text-red-500">{error.message}</div>
      </div>
    {:else if !rag_config}
      <div class="w-full min-h-[50vh] flex justify-center items-center">
        <div class="text-red-500">Search Tool not found</div>
      </div>
    {:else}
      <EditRagConfigForm
        initial_rag_config={{
          ...rag_config,
          name: `Copy of ${rag_config.name}`,
        }}
        on:success={() => {
          goto(`/docs/rag_configs/${project_id}`)
        }}
      />
    {/if}
  </AppPage>
</div>
