// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/svelte"
import { beforeEach, describe, expect, it, vi } from "vitest"
import type { ComparisonRow } from "$lib/types"
import {
  change,
  comparison_row,
  NOT_RUN,
  run_cell,
} from "$lib/utils/compare/__tests__/comparison_fixtures"
import type { ChartSeries } from "$lib/utils/compare/chart_series"
import SlopeChart from "./slope_chart.svelte"

const one_series = (run_config_id: string, name: string): ChartSeries => ({
  run_config_id,
  name,
  details: [],
  color: "#123456",
  dashed: false,
})

const rows: ComparisonRow[] = [
  comparison_row("Refunds", {
    cells: { base: run_cell(0.25), a: run_cell(0.75), b: NOT_RUN },
    changes: { a: change("better") },
  }),
  comparison_row("Tone", {
    cells: {
      base: run_cell(0.7),
      a: run_cell(0.5),
      b: run_cell(0.6, { percent_complete: 0.5 }),
    },
    changes: { a: change("worse") },
  }),
]

function render_chart(props: Record<string, unknown> = {}, width = 700) {
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(width)
  return render(SlopeChart, {
    props: {
      rows,
      n_scores_by_eval: { Refunds: 1, Tone: 1 },
      baseline: one_series("base", "v12"),
      candidates: [one_series("a", "v13")],
      confidence: "medium",
      hidden_ids: [],
      ...props,
    },
  })
}

const panel = (candidate: string) =>
  screen.getByRole("group", { name: `v12 compared with ${candidate}` })
const text = (element: Element) =>
  element.textContent?.replace(/\s+/g, " ").trim() ?? ""
const lines = () => screen.queryAllByTestId("slope-line")
/** The number that a CSS property is set to in px. */
const px = (element: HTMLElement, property: "left" | "top" | "width") =>
  parseFloat(element.style[property])

beforeEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe("SlopeChart", () => {
  it("labels both ends of each line, and says how it changed", () => {
    render_chart()
    const content = text(panel("v13"))
    expect(content).toContain("Refunds: 25%")
    expect(content).toContain("Tone: 70%")
    expect(content).toContain("75% significantly better Refunds")
    expect(content).toContain("50% significantly worse Tone")
  })

  it("colors each line by its change", () => {
    render_chart()
    expect(lines().map((line) => line.getAttribute("class"))).toEqual([
      "stroke-compare-better-band",
      "stroke-compare-worse-band",
    ])
  })

  it("slopes up to a higher score", () => {
    render_chart({ rows: [rows[0]] })
    const [line] = lines()
    const height = Number(line.getAttribute("y1")) / 0.75
    expect(Number(line.getAttribute("y2"))).toBeCloseTo(height * 0.25)
  })

  it("has axis numbers only when every score is a pass rate", () => {
    render_chart()
    expect(screen.getByText("100%")).toBeTruthy()
    cleanup()

    const stars = comparison_row("Stars", {
      score_type: "five_star",
      cells: { base: run_cell(3), a: run_cell(4) },
      changes: { a: change("better") },
    })
    render_chart({ rows: [rows[0], stars] })
    expect(screen.queryByText("100%")).toBeNull()
    expect(text(panel("v13"))).toContain("4.0 significantly better Stars")
  })

  it("has a panel for each candidate, with no line where one has no result", () => {
    render_chart({
      candidates: [one_series("a", "v13"), one_series("b", "v13-mini")],
    })
    expect(within(panel("v13")).getAllByTestId("slope-line")).toHaveLength(2)
    const mini = panel("v13-mini")
    expect(within(mini).queryAllByTestId("slope-line")).toHaveLength(0)
    expect(text(mini)).toContain("Not run Refunds")
    expect(text(mini)).toContain("Eval Incomplete Tone")
  })

  it("leaves the axis numbers out of a chart as narrow as a phone's", () => {
    render_chart({}, 280)
    expect(screen.queryByText("100%")).toBeNull()
    expect(text(panel("v13"))).toContain("75% significantly better Refunds")
  })

  it.each([280, 400, 540, 700, 1200])(
    "keeps every label inside a chart %ipx wide",
    (width) => {
      render_chart({ baseline: one_series("base", "A long name") }, width)
      const numbers_width = screen.queryByText("100%") ? 62 : 0
      for (const { title } of [{ title: "Refunds" }, { title: "Tone" }]) {
        const label = screen.getByTitle(title).parentElement as HTMLElement
        const right = numbers_width + px(label, "left") + px(label, "width")
        expect(right).toBeLessThanOrEqual(width)
      }
      const name = screen.getByTitle("A long name")
      const left = numbers_width + px(name, "left") - px(name, "width") / 2
      expect(left).toBeGreaterThanOrEqual(0)
    },
  )

  it("keeps two baseline scores of 0% apart, and off the baseline's name", () => {
    const zero = (eval_id: string) =>
      comparison_row(eval_id, {
        cells: { base: run_cell(0), a: run_cell(0.5) },
        changes: { a: change("better") },
      })
    const tops = () =>
      screen
        .getAllByText(/^(Refunds|Tone):$/)
        .map((name) => px(name.parentElement as HTMLElement, "top"))

    render_chart({ rows: [zero("Refunds")] })
    expect(tops()).toEqual([300])
    cleanup()
    render_chart({ rows: [zero("Refunds"), zero("Tone")] })
    expect(tops()).toEqual([280, 300])
  })

  it("takes a hidden candidate's scores out of its panel only", () => {
    render_chart({
      candidates: [one_series("a", "v13"), one_series("b", "v13-mini")],
      hidden_ids: ["a"],
    })
    const hidden = panel("v13")
    expect(within(hidden).queryAllByTestId("slope-line")).toHaveLength(0)
    expect(within(hidden).queryByText("Refunds")).toBeNull()
    expect(within(hidden).getByText("70%")).toBeTruthy()
    expect(within(panel("v13-mini")).getByText("Refunds")).toBeTruthy()
  })

  it("takes a hidden baseline's scores out of every panel", () => {
    render_chart({ hidden_ids: ["base"] })
    expect(lines()).toHaveLength(0)
    expect(screen.queryByText("70%")).toBeNull()
    expect(screen.getByText("Refunds")).toBeTruthy()
  })
})
