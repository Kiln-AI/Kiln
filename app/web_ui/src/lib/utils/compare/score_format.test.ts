import { describe, expect, it } from "vitest"
import { format_score, score_position } from "./score_format"

describe("format_score", () => {
  it.each([
    ["pass_fail", 0, "0%"],
    ["pass_fail", 0.875, "88%"],
    ["pass_fail", 1, "100%"],
    ["pass_fail_critical", 0.5, "50%"],
    ["five_star", 4.25, "4.3"],
    ["five_star", 5, "5.0"],
    ["custom", 0.1234, "0.12"],
  ] as const)("shows a %s of %s as %s", (score_type, value, expected) => {
    expect(format_score(score_type, value)).toBe(expected)
  })

  it("only says 100% when every case passed", () => {
    expect(format_score("pass_fail", 0.996)).toBe("99%")
  })
})

describe("score_position", () => {
  it.each([
    ["pass_fail", 0.25, 0.25],
    ["five_star", 1, 0],
    ["five_star", 3, 0.5],
    ["five_star", 5, 1],
    ["custom", 1.5, 1],
    ["custom", -1, 0],
  ] as const)("puts a %s of %s at %s", (score_type, value, expected) => {
    expect(score_position(score_type, value)).toBe(expected)
  })
})
