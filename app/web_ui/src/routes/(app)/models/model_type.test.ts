import { describe, it, expect } from "vitest"
import { is_decision_model } from "./model_type"

describe("is_decision_model", () => {
  it("is true only for the decision type", () => {
    expect(is_decision_model({ model_type: "decision" })).toBe(true)
  })

  it.each([
    ["llm", { model_type: "llm" }],
    ["an unrecognised type", { model_type: "embedding_v9" }],
    ["null", { model_type: null }],
    ["a missing field", {}],
  ])("is false for %s", (_label, model) => {
    expect(is_decision_model(model)).toBe(false)
  })
})
