import { describe, expect, it } from "vitest"
import {
  read_chart_url,
  write_chart_url,
  type ChartUrlState,
} from "./chart_url"

const read = (query: string) => read_chart_url(new URLSearchParams(query))

const DEFAULTS: ChartUrlState = {
  x_axis: null,
  y_axis: null,
  x_log: true,
  y_log: false,
}

describe("read_chart_url", () => {
  it("starts with the default metrics, and a log scale for x only", () => {
    expect(read("")).toEqual(DEFAULTS)
  })

  it.each([
    ["x_scale=linear&y_scale=log", { x_log: false, y_log: true }],
    ["x_scale=log&y_scale=linear", { x_log: true, y_log: false }],
    ["x_scale=round&y_scale=round", { x_log: true, y_log: false }],
  ])("reads %s", (query, expected) => {
    expect(read(query)).toMatchObject(expected)
  })
})

describe("write_chart_url", () => {
  it("reads back what it wrote", () => {
    const state: ChartUrlState = {
      x_axis: "usage:mean_total_llm_latency_ms",
      y_axis: "score:e1:overall",
      x_log: false,
      y_log: true,
    }
    const written = write_chart_url(new URLSearchParams(), state).toString()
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
    const written = write_chart_url(new URLSearchParams(), {
      ...DEFAULTS,
      ...axes,
    })
    const opened = new URL(`http://localhost/run_configs?${written}`)
    expect(read_chart_url(opened.searchParams)).toMatchObject(axes)
  })

  it("leaves out defaults and keeps other parameters", () => {
    const params = new URLSearchParams(
      "other=1&x_axis=a&y_axis=b&x_scale=linear&y_scale=log",
    )
    const written = write_chart_url(params, DEFAULTS)
    expect(Object.fromEntries(written)).toEqual({ other: "1" })
    expect(params.get("x_axis")).toBe("a")
  })
})
