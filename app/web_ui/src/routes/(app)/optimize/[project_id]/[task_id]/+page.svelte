<script lang="ts">
  import { page } from "$app/stores"
  import { agentInfo } from "$lib/agent"
  import FeatureCarousel from "$lib/ui/feature_carousel.svelte"
  import AppPage from "../../../app_page.svelte"
  import { get_optimizers } from "./optimizers"

  $: project_id = $page.params.project_id!
  $: task_id = $page.params.task_id!
  $: features = get_optimizers(project_id, task_id).map(
    ({ title, description, metrics, on_click }) => ({
      name: title,
      description,
      metrics,
      on_click,
    }),
  )
  $: agentInfo.set({
    name: "Optimize",
    description: `Optimization home for project ID ${project_id}, task ID ${task_id}. Shows available optimization options like prompts, models, fine-tuning, skills, and tools. The task's run configurations are on another page, Run Configs.`,
  })
</script>

<AppPage
  title="Optimize"
  subtitle="Find the best way to run your task."
  sub_subtitle="Read the Docs"
  sub_subtitle_link="https://docs.kiln.app/docs/optimizers"
>
  <div class="flex flex-col gap-4">
    <h2 class="text-lg font-medium text-gray-900">Manual Tuning</h2>
    <FeatureCarousel {features} />
  </div>
</AppPage>
