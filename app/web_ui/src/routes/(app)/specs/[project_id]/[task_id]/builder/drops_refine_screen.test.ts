// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from "vitest"
import { render, cleanup, fireEvent } from "@testing-library/svelte"
import DropsRefineScreen from "./drops_refine_screen.svelte"

afterEach(() => cleanup())

function setup(
  dropped: number,
  planned: number,
  on_back_to_plan: (() => void) | null = null,
  fit: number | null = null,
  unchecked: number = 0,
) {
  const on_refine_plan = vi.fn()
  const { container } = render(DropsRefineScreen, {
    props: {
      dropped,
      planned,
      fit,
      unchecked,
      noun: "conversation",
      on_refine_plan,
      on_back_to_plan,
    },
  })
  return { container, on_refine_plan }
}

describe("DropsRefineScreen", () => {
  it("says none of the plan fit when every item dropped", () => {
    const { container } = setup(8, 8)
    expect(container.textContent).toContain("None of the Plan Fit")
    expect(container.textContent).toContain(
      "None of the 8 planned conversations fit your OpenEnv server.",
    )
  })

  it("says none of the plan fit when every checked case dropped but some never reached the check", () => {
    // 10 approved, 3 generated, all 3 dropped: nothing is usable.
    const { container } = setup(3, 10, null, 0)
    expect(container.textContent).toContain("None of the Plan Fit")
    expect(container.textContent).toContain(
      "None of the 3 conversations Kiln checked fit your OpenEnv server.",
    )
    expect(container.textContent).not.toContain("too many for a useful eval")
  })

  it("tells unchecked cases apart from ones that didn't fit", () => {
    const { container } = setup(13, 26, null, null, 8)
    expect(container.textContent).toContain("Too Much of the Plan Dropped")
    expect(container.textContent).toContain(
      "5 didn't fit your OpenEnv server, and Kiln couldn't finish checking 8.",
    )
  })

  it("says most of the plan didn't fit when some items are left", () => {
    const { container } = setup(5, 8)
    expect(container.textContent).toContain("Most of the Plan Didn't Fit")
    expect(container.textContent).not.toContain("Align the Judge")
  })

  it("offers Refine Plan as its only action", async () => {
    const { container, on_refine_plan } = setup(8, 8)
    const buttons = Array.from(container.querySelectorAll("button"))
    expect(buttons.map((b) => b.textContent?.trim())).toEqual(["Refine Plan"])
    await fireEvent.click(buttons[0])
    expect(on_refine_plan).toHaveBeenCalledOnce()
  })

  it("offers Back to Plan before Refine Plan when given one", async () => {
    const on_back_to_plan = vi.fn()
    const { container, on_refine_plan } = setup(8, 8, on_back_to_plan)
    const buttons = Array.from(container.querySelectorAll("button"))
    expect(buttons.map((b) => b.textContent?.trim())).toEqual([
      "Back to Plan",
      "Refine Plan",
    ])
    expect(buttons[0].className).not.toContain("btn-primary")
    expect(buttons[1].className).toContain("btn-primary")
    await fireEvent.click(buttons[0])
    expect(on_back_to_plan).toHaveBeenCalledOnce()
    expect(on_refine_plan).not.toHaveBeenCalled()
  })
})
