<script lang="ts">
  import { goto } from "$app/navigation"
  import { page } from "$app/stores"
  import { ui_state } from "$lib/stores"
  import AppPage from "../../../../app_page.svelte"
  import CreateExtractorForm from "./create_extractor_form.svelte"
  import { run_configs_breadcrumb } from "$lib/utils/link_builder"
  import { agentInfo } from "$lib/agent"

  $: project_id = $page.params.project_id!
  $: agentInfo.set({
    name: "Create Extractor",
    description: `Create a new document extractor for project ID ${project_id}. Configure extraction settings for processing documents.`,
  })
</script>

<AppPage
  title="Create Document Extractor"
  subtitle="A configuration for extracting data from your documents."
  breadcrumbs={[
    run_configs_breadcrumb(project_id, $ui_state.current_task_id),
    {
      label: "Docs & Search",
      href: `/docs/${project_id}`,
    },
    {
      label: "Extractors",
      href: `/docs/extractors/${project_id}`,
    },
  ]}
>
  <div class="max-w-[900px]">
    <CreateExtractorForm
      on:success={() => {
        goto(`/docs/extractors/${project_id}`)
      }}
    />
  </div>
</AppPage>
