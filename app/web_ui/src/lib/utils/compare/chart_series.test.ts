import { describe, expect, it } from "vitest"
import type { ProviderModels, TaskRunConfig } from "$lib/types"
import { chart_series } from "./chart_series"

const agent = (id: string, name: string) =>
  ({
    id,
    name,
    run_config_properties: {
      type: "kiln_agent",
      model_name: "demo_model",
      model_provider_name: "openai",
      prompt_id: "simple_prompt_builder",
      structured_output_mode: "default",
    },
  }) as TaskRunConfig

const model_info: ProviderModels = {
  models: { demo_model: { id: "demo_model", name: "Demo Model" } },
} as unknown as ProviderModels

describe("chart_series", () => {
  it("keeps the order, and tells two run configs with one name apart", () => {
    const configs = [agent("a", "v14"), agent("b", "v14"), agent("c", "v15")]
    const series = chart_series(["c", "b", "a"], configs, model_info, null)
    expect(
      series.map(({ run_config_id, name }) => [run_config_id, name]),
    ).toEqual([
      ["c", "v15"],
      ["b", "v14"],
      ["a", "v14"],
    ])
    expect(new Set(series.map(({ color }) => color)).size).toBe(3)
  })

  it("describes a run config by its model and prompt", () => {
    const [series] = chart_series(["a"], [agent("a", "v14")], model_info, null)
    expect(series.details[0]).toMatch(/^Model: Demo Model/)
    expect(series.details[1]).toMatch(/^Prompt: /)
  })

  it("describes an MCP run config by its tool", () => {
    const mcp = {
      id: "a",
      name: "Search",
      run_config_properties: {
        type: "mcp",
        tool_reference: { tool_name: "search_orders" },
      },
    } as TaskRunConfig
    const [series] = chart_series(["a"], [mcp], null, null)
    expect(series.details).toEqual(["Tool: search_orders"])
  })

  it("dashes the tenth series, whose color is the first one's", () => {
    const ids = Array.from({ length: 10 }, (_, i) => `rc_${i}`)
    const series = chart_series(
      ids,
      ids.map((id) => agent(id, id)),
      null,
      null,
    )
    expect(series.map(({ dashed }) => dashed)).toEqual([
      ...Array(9).fill(false),
      true,
    ])
    expect(series[9].color).toBe(series[0].color)
  })
})
