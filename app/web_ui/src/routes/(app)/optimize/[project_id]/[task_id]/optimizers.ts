import { goto } from "$app/navigation"
import { sub_agents_link } from "$lib/utils/link_builder"

export const METRIC_IMPACT = "Impact"
export const METRIC_COST_EFFICIENCY = "Cost Efficiency"
export const METRIC_EASE = "Ease"

export interface Optimizer {
  title: string
  description: string
  metrics: Record<string, number>
  on_click: () => void
}

/** The ways to tune by hand, in the order of the items under Run Configs. */
export function get_optimizers(
  project_id: string,
  task_id: string,
): Optimizer[] {
  const optimizers: Optimizer[] = [
    {
      title: "Refine Prompt",
      description: "Rewrite it yourself, or generate a new one.",
      metrics: {
        [METRIC_IMPACT]: 5,
        [METRIC_COST_EFFICIENCY]: 4,
        [METRIC_EASE]: 4,
      },
      on_click: () => {
        goto(
          `/prompts/${project_id}/${task_id}/prompt_generators?from=optimize`,
        )
      },
    },
    {
      title: "Try Other Models",
      description: "Find the best mix of quality, cost, and speed.",
      metrics: {
        [METRIC_IMPACT]: 3,
        [METRIC_COST_EFFICIENCY]: 4,
        [METRIC_EASE]: 2,
      },
      on_click: () => {
        goto(`/models`)
      },
    },
    {
      title: "Add Tools (MCP)",
      description: "Web search, code sandboxes, and more.",
      metrics: {
        [METRIC_IMPACT]: 3,
        [METRIC_COST_EFFICIENCY]: 3,
        [METRIC_EASE]: 2,
      },
      on_click: () => {
        goto(`/tools/${project_id}`)
      },
    },
    {
      title: "Add Sub-Agents",
      description: "Hand off work to other tasks.",
      metrics: {
        [METRIC_IMPACT]: 4,
        [METRIC_COST_EFFICIENCY]: 4,
        [METRIC_EASE]: 2,
      },
      on_click: () => {
        goto(sub_agents_link(project_id))
      },
    },
    {
      title: "Add Skills",
      description: "Reusable instructions, loaded only when needed.",
      metrics: {
        [METRIC_IMPACT]: 3,
        [METRIC_COST_EFFICIENCY]: 4,
        [METRIC_EASE]: 2,
      },
      on_click: () => {
        goto(
          `/skills/${project_id}/create?from=optimize&task_id=${encodeURIComponent(task_id)}`,
        )
      },
    },
    {
      title: "Add Docs & Search (RAG)",
      description: "Answer from your own documents.",
      metrics: {
        [METRIC_IMPACT]: 4,
        [METRIC_COST_EFFICIENCY]: 4,
        [METRIC_EASE]: 3,
      },
      on_click: () => {
        goto(`/docs/${project_id}`)
      },
    },
    {
      title: "Fine-Tune",
      description: "Train a custom model for your task.",
      metrics: {
        [METRIC_IMPACT]: 3,
        [METRIC_COST_EFFICIENCY]: 4,
        [METRIC_EASE]: 1,
      },
      on_click: () => {
        goto(`/fine_tune/${project_id}/${task_id}`)
      },
    },
  ]
  return optimizers
}
