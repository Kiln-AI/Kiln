import { describe, it, expect, beforeEach } from "vitest"
import { get } from "svelte/store"
import { alert_dialog, show_alert } from "./alert_dialog_store"

describe("alert_dialog_store", () => {
  beforeEach(() => {
    alert_dialog.dismiss()
  })

  it("starts with no alert after dismiss", () => {
    expect(get(alert_dialog.current)).toBeNull()
  })

  it("show_alert sets the title and message", () => {
    show_alert({ title: "Error", message: "Something failed." })
    const current = get(alert_dialog.current)
    expect(current?.title).toBe("Error")
    expect(current?.message).toBe("Something failed.")
  })

  it("gives a repeated alert a new id so the dialog re-shows", () => {
    show_alert({ title: "Error", message: "Same" })
    const first = get(alert_dialog.current)?.id
    show_alert({ title: "Error", message: "Same" })
    const second = get(alert_dialog.current)?.id
    expect(first).toBeDefined()
    expect(second).not.toBe(first)
  })

  it("dismiss clears the alert", () => {
    show_alert({ title: "Error", message: "Gone soon" })
    alert_dialog.dismiss()
    expect(get(alert_dialog.current)).toBeNull()
  })
})
