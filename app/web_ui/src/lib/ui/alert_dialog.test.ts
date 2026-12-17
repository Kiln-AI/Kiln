// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from "vitest"
import { render, cleanup } from "@testing-library/svelte"
import { tick } from "svelte"
import { get } from "svelte/store"
import AlertDialog from "./alert_dialog.svelte"
import { alert_dialog, show_alert } from "$lib/stores/alert_dialog_store"

let show_modal: ReturnType<typeof vi.fn<[], void>>

beforeEach(() => {
  alert_dialog.dismiss()
  // jsdom doesn't implement HTMLDialogElement.showModal/close.
  show_modal = vi.fn(function (this: HTMLDialogElement) {
    this.setAttribute("open", "")
  })
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  ;(HTMLDialogElement.prototype as any).showModal = show_modal
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  ;(HTMLDialogElement.prototype as any).close = function (
    this: HTMLDialogElement,
  ) {
    this.removeAttribute("open")
    this.dispatchEvent(new Event("close"))
  }
})

afterEach(cleanup)

function dialog_el(container: HTMLElement): HTMLDialogElement {
  const el = container.querySelector("dialog")
  if (!el) throw new Error("no dialog rendered")
  return el
}

describe("AlertDialog", () => {
  it("stays closed until an alert is raised", () => {
    const { container } = render(AlertDialog)
    expect(dialog_el(container).open).toBe(false)
    expect(show_modal).not.toHaveBeenCalled()
  })

  it("opens with the alert's title and message", async () => {
    const { container, getByText } = render(AlertDialog)
    show_alert({ title: "Failed to Remove Project", message: "Not found." })
    await tick()
    expect(dialog_el(container).open).toBe(true)
    expect(getByText("Failed to Remove Project")).toBeTruthy()
    expect(getByText("Not found.")).toBeTruthy()
  })

  it("shows an alert raised before it mounted", async () => {
    show_alert({ title: "Early", message: "Raised first." })
    const { container, getByText } = render(AlertDialog)
    await tick()
    expect(dialog_el(container).open).toBe(true)
    expect(getByText("Raised first.")).toBeTruthy()
  })

  it("acknowledges with a single primary OK button", async () => {
    const { getByRole, queryByRole } = render(AlertDialog)
    show_alert({ title: "Error", message: "Something failed." })
    await tick()
    expect(getByRole("button", { name: "OK" }).className).toContain(
      "btn-primary",
    )
    expect(queryByRole("button", { name: "Cancel" })).toBeNull()
  })

  it("clears the store when closed and keeps the text while fading", async () => {
    const { container, getByText } = render(AlertDialog)
    show_alert({ title: "Error", message: "Something failed." })
    await tick()
    dialog_el(container).close()
    await tick()
    expect(get(alert_dialog.current)).toBeNull()
    expect(getByText("Something failed.")).toBeTruthy()
  })

  it("re-opens for the same message raised again after closing", async () => {
    const { container } = render(AlertDialog)
    show_alert({ title: "Error", message: "Same" })
    await tick()
    dialog_el(container).close()
    await tick()
    show_alert({ title: "Error", message: "Same" })
    await tick()
    expect(show_modal).toHaveBeenCalledTimes(2)
    expect(dialog_el(container).open).toBe(true)
  })
})
