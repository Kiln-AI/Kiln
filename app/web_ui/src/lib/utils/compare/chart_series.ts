import {
  isMcpRunConfig,
  type PromptResponse,
  type ProviderModels,
  type TaskRunConfig,
} from "$lib/types"
import { CHART_PALETTE } from "$lib/utils/chart_palette"
import {
  getRunConfigInputTransformSummaryLabel,
  getRunConfigModelDisplayName,
  getRunConfigPromptDisplayName,
} from "$lib/utils/run_config_formatters"

/** How a chart shows a run config. Two of them can have the same name. */
export type ChartSeries = {
  run_config_id: string
  name: string
  /** The lines under its name, such as its model and prompt. */
  details: string[]
  color: string
  /** Tells it apart from an earlier series with the same color. */
  dashed: boolean
}

/** A series for each run config, in order. */
export function chart_series(
  run_config_ids: string[],
  run_configs: TaskRunConfig[],
  model_info: ProviderModels | null,
  prompts: PromptResponse | null,
): ChartSeries[] {
  return run_config_ids.map((id, i) => {
    const config = run_configs.find((config) => config.id === id)
    return {
      run_config_id: id,
      name: config?.name ?? "Unknown",
      details: config ? details_of(config, model_info, prompts) : [],
      color: CHART_PALETTE[i % CHART_PALETTE.length],
      dashed: i >= CHART_PALETTE.length,
    }
  })
}

function details_of(
  config: TaskRunConfig,
  model_info: ProviderModels | null,
  prompts: PromptResponse | null,
): string[] {
  const properties = config.run_config_properties
  if (isMcpRunConfig(properties)) {
    return [`Tool: ${properties.tool_reference.tool_name ?? "MCP Tool"}`]
  }
  const prompt = getRunConfigPromptDisplayName(config, prompts)
  const input_transform = getRunConfigInputTransformSummaryLabel(config)
  return [
    `Model: ${getRunConfigModelDisplayName(config, model_info) ?? "Unknown"}`,
    ...(prompt ? [`Prompt: ${prompt}`] : []),
    ...(input_transform ? [`Input Transform: ${input_transform}`] : []),
  ]
}
