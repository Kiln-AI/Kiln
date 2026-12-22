import { describe, expect, it } from "vitest"
import {
  read_compare_url,
  write_compare_url,
  type CompareUrlState,
} from "./compare_url"

const read = (query: string) => read_compare_url(new URLSearchParams(query))

describe("read_compare_url", () => {
  it("starts with two empty columns, Medium and the Changes view", () => {
    expect(read("")).toEqual({
      run_config_ids: [null, null],
      hidden_eval_ids: [],
      confidence: "medium",
      view_tag: null,
    })
  })

  it.each([
    ["columns=3&models=a,b,c", ["a", "b", "c"]],
    ["columns=3&models=a,,c", ["a", null, "c"]],
    ["columns=3&models=a", ["a", null, null]],
    ["columns=2&models=a,b,c", ["a", "b"]],
    ["models=a,b,c", ["a", "b", "c"]],
    ["columns=1&models=a", ["a", null]],
    ["columns=lots&models=a,b", ["a", "b"]],
    ["columns=2.5&models=a,b", ["a", "b"]],
    ["columns=3&models=a,a,b", ["a", null, "b"]],
  ])("reads %s", (query, expected) => {
    expect(read(query).run_config_ids).toEqual(expected)
  })

  it("has at most ten columns", () => {
    expect(read("columns=40").run_config_ids).toHaveLength(10)
  })

  it("drops the usage section and repeats from the hidden evals", () => {
    expect(
      read("hidden_evals=e1,kiln_cost_section,,e2,e1").hidden_eval_ids,
    ).toEqual(["e1", "e2"])
  })

  it.each([
    ["high", "high"],
    ["all", "all"],
    ["medium", "medium"],
    ["certain", "medium"],
  ])("reads confidence %s as %s", (value, expected) => {
    expect(read(`confidence=${value}`).confidence).toBe(expected)
  })
})

describe("write_compare_url", () => {
  it("reads back what it wrote", () => {
    const state: CompareUrlState = {
      run_config_ids: ["a", null, "c"],
      hidden_eval_ids: ["e1", "e2"],
      confidence: "high",
      view_tag: "order & refunds",
    }
    const written = write_compare_url(new URLSearchParams(), state).toString()
    expect(read(written)).toEqual(state)
  })

  it("leaves out defaults and keeps other parameters", () => {
    const params = new URLSearchParams(
      "from=optimize&confidence=high&view_tag=core&hidden_evals=e1",
    )
    const written = write_compare_url(params, {
      run_config_ids: ["a", null],
      hidden_eval_ids: [],
      confidence: "medium",
      view_tag: null,
    })
    expect(Object.fromEntries(written)).toEqual({
      from: "optimize",
      columns: "2",
      models: "a,",
    })
    expect(params.get("confidence")).toBe("high")
  })
})
