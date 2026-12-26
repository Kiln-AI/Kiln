<script lang="ts">
  import AppPage from "../../app_page.svelte"
  import { page } from "$app/stores"
  import { ui_state } from "$lib/stores"
  import MultiIntro from "$lib/ui/multi_intro.svelte"
  import { run_configs_breadcrumb } from "$lib/utils/link_builder"

  import { agentInfo } from "$lib/agent"
  $: project_id = $page.params.project_id!
  $: agentInfo.set({
    name: "Documents & Search",
    description: `Documents and search home page for project ID ${project_id}. Provides access to document library, extractors, and search tool (RAG) configuration.`,
  })
</script>

<AppPage
  title="Documents & Search"
  subtitle="Add searchable knowledge to your tasks"
  limit_max_width
  sub_subtitle="Read the Docs"
  sub_subtitle_link="https://docs.kiln.app/docs/documents-and-search-rag"
  breadcrumbs={[run_configs_breadcrumb(project_id, $ui_state.current_task_id)]}
>
  <MultiIntro
    intros={[
      {
        title: "Document Library",
        description:
          "Add or manage documents. Documents can be queried by Search Tools.",
        action_buttons: [
          {
            label: "Manage Documents",
            href: `/docs/library/${project_id}`,
            primary: true,
          },
        ],
      },
      {
        title: "Search Tools (RAG)",
        description: "Enable tasks to search documents for knowledge.",
        action_buttons: [
          {
            label: "Manage Search Tools",
            href: `/docs/rag_configs/${project_id}`,
            primary: true,
          },
        ],
      },
    ]}
  >
    <div slot="image-0">
      <img src="/images/doc_library.svg" alt="Library" class="w-12 h-12" />
    </div>
    <div slot="image-1">
      <img src="/images/card-search.svg" alt="Search Tool" class="w-12 h-12" />
    </div>
  </MultiIntro>
</AppPage>
