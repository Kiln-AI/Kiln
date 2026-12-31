// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/svelte"
import TableToolbar from "./table_toolbar.svelte"

afterEach(cleanup)

const button_names = () =>
  [...document.querySelectorAll("div > button")].map((button) =>
    button.textContent?.trim(),
  )

describe("TableToolbar", () => {
  it("offers Select when there's a handler for it", async () => {
    const onToggleSelectMode = vi.fn()
    render(TableToolbar, { props: { onToggleSelectMode } })
    expect(button_names()).toEqual(["Select"])
    await fireEvent.click(screen.getByText("Select"))
    expect(onToggleSelectMode).toHaveBeenCalledOnce()
  })

  it("leaves Select out without one, but not the way out of selecting", async () => {
    const onCancelSelection = vi.fn()
    const { rerender } = render(TableToolbar, { props: { onCancelSelection } })
    expect(button_names()).toEqual([])
    expect(screen.getByAltText("filter")).toBeTruthy()

    await rerender({ select_mode: true })
    expect(button_names()).toEqual(["Cancel Selection"])
    await fireEvent.click(screen.getByText("Cancel Selection"))
    expect(onCancelSelection).toHaveBeenCalledOnce()
  })
})
