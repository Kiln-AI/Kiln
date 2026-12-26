import { describe, expect, it } from "vitest"
import {
  read_compare_url,
  write_compare_url,
  type CompareUrlState,
} from "./compare_url"

const read = (query: string) => read_compare_url(new URLSearchParams(query))

describe("read_compare_url", () => {
  it("starts with two empty columns and only significant changes", () => {
    expect(read("")).toEqual({
      run_config_ids: [null, null],
      hidden_eval_ids: [],
      confidence: "medium",
      view_tag: null,
      x_axis: null,
      y_axis: null,
      x_log: true,
      y_log: false,
    })
  })

  it.each([
    ["x_scale=linear&y_scale=log", { x_log: false, y_log: true }],
    ["x_scale=log&y_scale=linear", { x_log: true, y_log: false }],
    ["x_scale=round&y_scale=round", { x_log: true, y_log: false }],
  ])("reads %s", (query, expected) => {
    expect(read(query)).toMatchObject(expected)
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
    ["all", "all"],
    ["high", "medium"],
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
      confidence: "all",
      view_tag: "order & refunds",
      x_axis: "usage:mean_total_llm_latency_ms",
      y_axis: "score:e1:overall",
      x_log: false,
      y_log: true,
    }
    const written = write_compare_url(new URLSearchParams(), state).toString()
    expect(read(written)).toEqual(state)
  })

  it.each([
    "order&refunds=1",
    "50%,c++#1?/\\",
    "%2B%26",
    "tag:core",
    "\ttab\nline\u00a0",
    "退款🙂é",
  ])("keeps an axis with the tag %j", (tag) => {
    const axes = { x_axis: `tag:${tag}`, y_axis: `tag:${tag}` }
    const written = write_compare_url(new URLSearchParams(), {
      ...read(""),
      ...axes,
    })
    const opened = new URL(`http://localhost/compare?${written}`)
    expect(read_compare_url(opened.searchParams)).toMatchObject(axes)
  })

  it("leaves out defaults and keeps other parameters", () => {
    const params = new URLSearchParams(
      "from=optimize&confidence=all&view_tag=core&hidden_evals=e1&x_axis=a&y_axis=b&x_scale=linear&y_scale=log",
    )
    const written = write_compare_url(params, {
      run_config_ids: ["a", null],
      hidden_eval_ids: [],
      confidence: "medium",
      view_tag: null,
      x_axis: null,
      y_axis: null,
      x_log: true,
      y_log: false,
    })
    expect(Object.fromEntries(written)).toEqual({
      from: "optimize",
      columns: "2",
      models: "a,",
    })
    expect(params.get("confidence")).toBe("all")
  })
})
