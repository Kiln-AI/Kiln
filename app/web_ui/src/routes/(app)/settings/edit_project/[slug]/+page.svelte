<script lang="ts">
  import { page } from "$app/stores"
  import { projects } from "$lib/stores"
  import AppPage from "../../../app_page.svelte"
  import GitSyncStatus from "$lib/git_sync/git_sync_status.svelte"

  import EditProject from "../../../../(fullscreen)/setup/(setup)/create_project/edit_project.svelte"

  import { agentInfo } from "$lib/agent"
  $: project_id = $page.params.slug!
  $: project = $projects?.projects.find((p) => p.id == project_id)
  $: agentInfo.set({
    name: "Edit Project",
    description: `Edit project${project?.name ? ` '${project.name}'` : ""} (project ID ${project_id}). Update project name, description, and settings.`,
  })
</script>

<div class="max-w-[800px]">
  <AppPage
    title="Edit Project"
    subtitle={project?.name}
    breadcrumbs={[{ label: "Settings", href: "/settings" }]}
    sub_subtitle={`ID: ${project_id || "Unknown"}`}
  >
    <EditProject {project} import_link="/settings/import_project" />

    {#if project_id}
      <div class="mt-8">
        <!-- It loads the project's settings once, when it's mounted. -->
        {#key project_id}
          <GitSyncStatus {project_id} />
        {/key}
      </div>
    {/if}
  </AppPage>
</div>
