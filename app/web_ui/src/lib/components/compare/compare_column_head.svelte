<script context="module" lang="ts">
  /** Sets the baseline's column apart from the run configs compared to it. */
  export const baseline_column_class =
    "border-r border-r-gray-300 bg-gray-50 last:border-r-0"
</script>

<script lang="ts">
  import {
    isKilnAgentRunConfig,
    isMcpRunConfig,
    type PromptResponse,
    type ProviderModels,
    type TaskRunConfig,
  } from "$lib/types"
  import InfoTooltip from "$lib/ui/info_tooltip.svelte"
  import { prompt_link } from "$lib/utils/link_builder"
  import {
    getRunConfigInputTransformSummaryLabel,
    getRunConfigModelDisplayName,
    getRunConfigPromptDisplayName,
    getRunConfigPromptInfoText,
  } from "$lib/utils/run_config_formatters"

  export let project_id: string
  export let task_id: string
  export let run_config: TaskRunConfig
  export let is_baseline: boolean
  export let model_info: ProviderModels | null
  export let prompts: PromptResponse | null

  $: properties = run_config.run_config_properties
  $: model_name = isMcpRunConfig(properties)
    ? properties.tool_reference.tool_name ?? "MCP Tool"
    : getRunConfigModelDisplayName(run_config, model_info) ?? "Unknown Model"
  $: prompt_name = getRunConfigPromptDisplayName(run_config, prompts)
  $: prompt_info = getRunConfigPromptInfoText(run_config, prompts)
  $: prompt_url =
    isKilnAgentRunConfig(properties) && properties.prompt_id
      ? prompt_link(project_id, task_id, properties.prompt_id)
      : undefined
  $: input_transform = getRunConfigInputTransformSummaryLabel(run_config)
</script>

<th
  scope="col"
  class="whitespace-normal border-b bg-gray-50 text-center text-xs font-normal text-gray-500 {is_baseline
    ? baseline_column_class
    : ''}"
>
  <div class="mb-1 break-words text-sm font-medium text-base-content">
    {run_config.name}
  </div>
  <div>{model_name}</div>
  {#if prompt_name}
    <div>
      Prompt:
      {#if prompt_url}
        <a href={prompt_url} class="link">{prompt_name}</a>
      {:else}
        {prompt_name}
      {/if}
      {#if prompt_info}
        <InfoTooltip
          tooltip_text={prompt_info}
          position="bottom"
          no_pad={true}
        />
      {/if}
    </div>
  {/if}
  {#if input_transform}
    <div>Input Transform: {input_transform}</div>
  {/if}
</th>
