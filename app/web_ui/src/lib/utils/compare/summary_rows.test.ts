import { describe, expect, it } from "vitest"
import {
  change,
  comparison_row,
  run_cell,
  usage_summary,
} from "./__tests__/comparison_fixtures"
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
      cells: [
        { text: "1", change: "better", arrow: "up", is_empty: false },
        { text: "0", change: "none", arrow: "up", is_empty: true },
      ],
    })
  })

  it("leaves out cost and latency when no candidate has a percentage", () => {
    const counts = ["Improved Evals", "Evals Without Measurable Change"]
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
})
