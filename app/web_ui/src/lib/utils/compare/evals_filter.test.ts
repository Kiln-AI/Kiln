import { describe, expect, it } from "vitest"
import { evals_choice, pick_evals, type EvalsFilter } from "./evals_filter"

const changed: EvalsFilter = { view_tag: null, confidence: "medium" }
const all: EvalsFilter = { view_tag: null, confidence: "all" }
const core: EvalsFilter = { view_tag: "core", confidence: "medium" }
const all_core: EvalsFilter = { view_tag: "core", confidence: "all" }

describe("evals_choice", () => {
  it.each([
    [changed, "changed"],
    [all, "all"],
    [core, "tag:core"],
    [all_core, "tag:core"],
    [{ view_tag: "all", confidence: "medium" } as const, "tag:all"],
  ])("shows %j as %s", (filter, expected) => {
    expect(evals_choice(filter)).toBe(expected)
  })
})

describe("pick_evals", () => {
  it("has one setting for Changed and one for All, whatever was picked", () => {
    for (const filter of [changed, all, core, all_core]) {
      expect(pick_evals(filter, "changed")).toEqual(changed)
      expect(pick_evals(filter, "all")).toEqual(all)
    }
  })

  it("starts a tag with the significance filter on", () => {
    expect(pick_evals(changed, "tag:core")).toEqual(core)
    expect(pick_evals(all, "tag:core")).toEqual(core)
  })

  it("keeps the significance filter from one tag to the next", () => {
    expect(pick_evals(core, "tag:a:b")).toEqual({ ...core, view_tag: "a:b" })
    expect(pick_evals(all_core, "tag:a:b")).toEqual({
      ...all_core,
      view_tag: "a:b",
    })
  })
})
