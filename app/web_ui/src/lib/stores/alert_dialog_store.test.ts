import { describe, it, expect, beforeEach } from "vitest"
import { get } from "svelte/store"
import {
  alert_dialog,
  show_alert,
  show_error_alert,
} from "./alert_dialog_store"
import { KilnError } from "$lib/utils/error_handlers"

describe("alert_dialog_store", () => {
  beforeEach(() => {
    alert_dialog.dismiss()
  })

  it("show_alert sets the title and message", () => {
    show_alert({ title: "Error", message: "Something failed." })
    const current = get(alert_dialog.current)
    expect(current?.title).toBe("Error")
    expect(current?.message).toBe("Something failed.")
  })

  it("gives a repeated alert a new id", () => {
    show_alert({ title: "Error", message: "Same" })
    const first = get(alert_dialog.current)?.id
    show_alert({ title: "Error", message: "Same" })
    const second = get(alert_dialog.current)?.id
    expect(first).toBeDefined()
    expect(second).not.toBe(first)
  })

  it("replaces the current alert rather than queueing", () => {
    show_alert({ title: "First", message: "one" })
    show_alert({ title: "Second", message: "two" })
    expect(get(alert_dialog.current)?.title).toBe("Second")
  })

  it("dismiss clears the alert", () => {
    show_alert({ title: "Error", message: "Gone soon" })
    alert_dialog.dismiss()
    expect(get(alert_dialog.current)).toBeNull()
  })

  describe("show_error_alert", () => {
    it("shows the server's message without the Unexpected error prefix", () => {
      show_error_alert("Failed to Remove Project", {
        message: "Project not found.",
      })
      const current = get(alert_dialog.current)
      expect(current?.title).toBe("Failed to Remove Project")
      expect(current?.message).toBe("Project not found.")
    })

    it("uses a thrown Error's message", () => {
      show_error_alert("Failed", new Error("Disk full"))
      expect(get(alert_dialog.current)?.message).toBe("Disk full")
    })

    it("uses a KilnError's message", () => {
      show_error_alert("Failed", new KilnError("Bad request", null))
      expect(get(alert_dialog.current)?.message).toBe("Bad request")
    })

    it("falls back when the error carries no message", () => {
      show_error_alert("Failed", null)
      expect(get(alert_dialog.current)?.message).toBe(
        "An unknown error occurred.",
      )
    })
  })
})
