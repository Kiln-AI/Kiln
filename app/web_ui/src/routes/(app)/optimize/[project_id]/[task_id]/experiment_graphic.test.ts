// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/svelte"
import { afterEach, describe, expect, it } from "vitest"
import {
  CHANGE_KIND_COLORS,
  DIMMED_OPACITY,
} from "$lib/utils/lineage/lineage_glyph"
import ExperimentGraphic from "./experiment_graphic.svelte"

afterEach(cleanup)

const squares = (container: HTMLElement) => [
  ...container.querySelectorAll("g[clip-path]"),
]

describe("ExperimentGraphic", () => {
  it("is one image with one text for screen readers", () => {
    render(ExperimentGraphic)
    expect(
      screen.getByRole("img", {
        name: "Experiments branch from your agent and merge into better versions.",
      }),
    ).toBeTruthy()
  })

  it("goes from one starting point to two labeled endings", () => {
    const { container } = render(ExperimentGraphic)
    expect(
      [...container.querySelectorAll("text")].map((text) => text.textContent),
    ).toEqual(["Today", "Best quality", "Cheapest"])
    expect(container.querySelectorAll(".fill-secondary")).toHaveLength(1)
    expect(squares(container)).toHaveLength(14)
  })

  it("has every color of Experiment Evolution, and no other", () => {
    const { container } = render(ExperimentGraphic)
    const colors = [...container.querySelectorAll("rect[fill]")].map((rect) =>
      rect.getAttribute("fill"),
    )
    expect(new Set(colors)).toEqual(new Set(Object.values(CHANGE_KIND_COLORS)))
  })

  it("dims the dead ends, whose lines are the only ones at rest", () => {
    const { container } = render(ExperimentGraphic)
    const dimmed = squares(container).filter(
      (square) => square.getAttribute("opacity") === `${DIMMED_OPACITY}`,
    )
    const lines = (selector: string) =>
      container.querySelector(selector)?.getAttribute("d")?.match(/M/g) ?? []

    expect(dimmed).toHaveLength(3)
    expect(lines(".stroke-base-300")).toHaveLength(3)
    // One line to each of the other ten experiments, and one more to the merge.
    expect(lines(".stroke-secondary")).toHaveLength(11)
  })
})
