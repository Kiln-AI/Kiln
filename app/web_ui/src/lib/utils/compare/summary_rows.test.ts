import { describe, expect, it } from "vitest"
import {
  change,
  comparison_row,
  met_cell,
  run_cell,
  under_cell,
  usage_summary,
} from "./__tests__/comparison_fixtures"
import type { ComparisonRow } from "$lib/types"
import type { Confidence } from "./compare_rows"
import type { EvalScores } from "./eval_scores"
import { summary_rows } from "./summary_rows"

const improved_on_a = comparison_row("e", {
  cells: { base: run_cell(0.5), a: run_cell(0.9), b: run_cell(0.5) },
  changes: { a: change("better"), b: change("same") },
})

function rows_for(scores: EvalScores, confidence: Confidence = "medium") {
  return summary_rows([improved_on_a], "base", ["a", "b"], confidence, scores)
}
const titles_for = (scores: EvalScores) =>
  rows_for(scores).map(({ title }) => title)

describe("summary_rows", () => {
  it("keeps a 0 next to a candidate with more, without an arrow", () => {
    expect(rows_for({})[0]).toEqual({
      title: "Improved Evals",
      is_neutral_title: false,
      baseline_cell: null,
      cells: [
        { text: "1", change: "better", arrow: "up", is_empty: false },
        { text: "0", change: "none", arrow: "up", is_empty: true },
      ],
    })
  })

  it("leaves out cost and latency when no candidate has a percentage", () => {
    const counts = ["Improved Evals", "No Measurable Change Evals"]
    expect(titles_for({})).toEqual(counts)
    expect(titles_for({ base: usage_summary(1, 1) })).toEqual(counts)
    expect(
      titles_for({ base: usage_summary(null, 0), a: usage_summary(1, 5) }),
    ).toEqual(counts)
  })

  it("points down in green for less, and has a dash for no value", () => {
    const rows = rows_for({ base: usage_summary(2, 1), a: usage_summary(1, 2) })
    const none = { text: "–", change: "none", arrow: "up", is_empty: true }
    expect(rows.slice(-2).map(({ cells }) => cells)).toEqual([
      [
        { text: "-50%", change: "better", arrow: "down", is_empty: false },
        none,
      ],
      [{ text: "+100%", change: "worse", arrow: "up", is_empty: false }, none],
    ])
  })

  describe("Under Target Evals", () => {
    const improved = comparison_row("improved", {
      cells: { base: under_cell(0.5), a: under_cell(0.8), b: met_cell(0.9) },
      changes: { a: change("better"), b: change("better") },
    })
    const regressed = comparison_row("regressed", {
      cells: { base: met_cell(0.9), a: under_cell(0.5), b: met_cell(0.9) },
      changes: { a: change("worse"), b: change("same") },
    })
    const unchanged = comparison_row("unchanged", {
      cells: { base: under_cell(0.5), a: under_cell(0.5), b: met_cell(0.9) },
      changes: { a: change("same"), b: change("same") },
    })
    const base_only = comparison_row("base only", {
      cells: { base: under_cell(0.5), a: met_cell(0.9), b: met_cell(0.9) },
    })
    const summary = (rows: ComparisonRow[]) =>
      summary_rows(rows, "base", ["a", "b"], "medium", {})
    const under_row = (rows: ComparisonRow[]) =>
      summary(rows).find(({ title }) => title === "Under Target Evals")
    const count = (n: number) => ({
      text: String(n),
      change: "none",
      arrow: "up",
      is_empty: n === 0,
    })

    it("counts each run config's own rows, whatever changed", () => {
      expect(under_row([improved, regressed, unchanged, base_only])).toEqual({
        title: "Under Target Evals",
        is_neutral_title: true,
        baseline_cell: count(3),
        cells: [count(3), count(0)],
      })
    })

    it("comes after the changes, and is the only row with a baseline", () => {
      const rows = summary([improved, regressed, unchanged])
      expect(
        rows.map(({ title, baseline_cell }) => [title, baseline_cell?.text]),
      ).toEqual([
        ["Improved Evals", undefined],
        ["Regressed Evals", undefined],
        ["Under Target Evals", "2"],
        ["No Measurable Change Evals", undefined],
      ])
    })

    it("is there when only the baseline is under", () => {
      expect(under_row([base_only])).toMatchObject({
        baseline_cell: count(1),
        cells: [count(0), count(0)],
      })
    })

    it("is left out when no run config is under", () => {
      expect(under_row([improved_on_a])).toBeUndefined()
    })
  })
})
