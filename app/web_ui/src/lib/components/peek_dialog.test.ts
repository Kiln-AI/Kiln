// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/svelte"
import { beforeEach, describe, expect, it, vi } from "vitest"
import PeekDialog from "./peek_dialog.svelte"

beforeEach(() => {
  cleanup()
  HTMLDialogElement.prototype.showModal = function () {
    this.setAttribute("open", "")
  }
  HTMLDialogElement.prototype.close = function () {
    this.removeAttribute("open")
    this.dispatchEvent(new Event("close"))
  }
})

function show_dialog(props: Record<string, unknown> = {}) {
  const on_accept = vi.fn()
  const on_cancel = vi.fn()
  const { component } = render(PeekDialog, {
    props: { on_accept, on_cancel, ...props },
  })
  component.show()
  return { component, on_accept, on_cancel }
}
const press = (name: string) =>
  fireEvent.click(screen.getByRole("button", { name }))

describe("PeekDialog", () => {
  it("accepts on Look Anyways only", async () => {
    const { on_accept, on_cancel } = show_dialog()
    await press("Look Anyways")
    expect(on_accept).toHaveBeenCalledOnce()
    expect(on_cancel).not.toHaveBeenCalled()
  })

  it("cancels on any other way out, each time it's shown", async () => {
    const { component, on_accept, on_cancel } = show_dialog()
    await press("Cancel")
    expect(on_cancel).toHaveBeenCalledOnce()

    // As ✕, Escape and a click outside do.
    component.show()
    document.querySelector("dialog")?.close()
    expect(on_cancel).toHaveBeenCalledTimes(2)
    expect(on_accept).not.toHaveBeenCalled()

    component.show()
    await press("Look Anyways")
    component.show()
    await press("Cancel")
    expect(on_cancel).toHaveBeenCalledTimes(3)
  })

  it("suggests the train set only where it can be shown", () => {
    show_dialog()
    expect(screen.queryByText(/suggest viewing the train set/)).toBeNull()
    cleanup()
    show_dialog({ suggest_train: true })
    expect(screen.getByText(/suggest viewing the train set/)).toBeTruthy()
  })
})
