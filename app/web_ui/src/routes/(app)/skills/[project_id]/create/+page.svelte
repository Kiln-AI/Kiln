<script lang="ts">
  import AppPage from "../../../app_page.svelte"
  import SkillForm from "../../skill_form.svelte"
  import { page } from "$app/stores"
  import { ui_state } from "$lib/stores"
  import { run_configs_breadcrumb } from "$lib/utils/link_builder"

  import { agentInfo } from "$lib/agent"
  $: project_id = $page.params.project_id!
  $: redirect_from = $page.url.searchParams.get("from")
  $: redirect_task_id = $page.url.searchParams.get("task_id")
  $: agentInfo.set({
    name: "Create Skill",
    description: `Create a new skill for project ID ${project_id}. Add reusable instructions for agents.`,
  })
</script>

<div class="max-w-2xl">
  <AppPage
    title="Add Skill"
    subtitle="Add reusable instructions for your agents, loaded into context only when needed."
    sub_subtitle="Read the Docs"
    sub_subtitle_link="https://docs.kiln.app/docs/skills"
    breadcrumbs={[
      run_configs_breadcrumb(project_id, $ui_state.current_task_id),
      {
        label: "Skills",
        href: `/skills/${project_id}`,
      },
    ]}
  >
    <SkillForm {project_id} {redirect_from} {redirect_task_id} />
  </AppPage>
</div>
