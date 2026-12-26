<script lang="ts">
  import AppPage from "../../../app_page.svelte"
  import AddKilnTaskTool from "./add_kiln_task_tool.svelte"
  import { page } from "$app/stores"
  import { ui_state } from "$lib/stores"
  import {
    run_configs_breadcrumb,
    sub_agents_link,
  } from "$lib/utils/link_builder"
  import { agentInfo } from "$lib/agent"

  $: project_id = $page.params.project_id!
  $: agentInfo.set({
    name: "Add Sub-Agent",
    description: `Add a sub-agent to project ID ${project_id}, from one of its Kiln tasks. Allow tasks to call another Kiln task as a tool (aka subtask). These subtasks have their own context, with the parent only receiving the output of the subtask.`,
  })
</script>

<AppPage
  title="Add Sub-Agent"
  subtitle="Allow your tasks to call another task, as a sub-agent."
  sub_subtitle="Read the Docs"
  sub_subtitle_link="https://docs.kiln.app/docs/agents#multi-actor-interaction-aka-subtasks"
  breadcrumbs={[
    run_configs_breadcrumb(project_id, $ui_state.current_task_id),
    { label: "Sub-Agents", href: sub_agents_link(project_id) },
  ]}
>
  <AddKilnTaskTool />
</AppPage>
