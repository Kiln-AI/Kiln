// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/svelte"
import { beforeEach, describe, expect, it } from "vitest"
import ChartNoData from "./chart_no_data.svelte"

const paragraphs = (props: { title?: string; message?: string | null }) =>
  [...render(ChartNoData, { props }).container.querySelectorAll("p")].map(
    (p) => p.textContent,
  )

beforeEach(cleanup)

describe("ChartNoData", () => {
  it("says there's no data unless it's told otherwise", () => {
    expect(paragraphs({})).toEqual([
      "No Data Available",
      "Create and run evals to see a comparison chart.",
    ])
  })

  it("leaves out the second line when there's no message", () => {
    expect(paragraphs({ title: "No change.", message: null })).toEqual([
      "No change.",
    ])
  })
})
