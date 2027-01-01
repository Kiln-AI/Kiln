import { describe, expect, it } from "vitest"
import { KilnError, server_message } from "./error_handlers"

describe("server_message", () => {
  it.each([
    { error: { message: "Disk full" }, message: "Disk full" },
    { error: new Error("Failed to fetch"), message: "Failed to fetch" },
    { error: new KilnError("Name is taken."), message: "Name is taken." },
    {
      error: new KilnError(null, ["Disk full", "An eval may be in your list."]),
      message: "Disk full.\nAn eval may be in your list.",
    },
    { error: "nothing to read", message: null },
  ])("of $error is $message", ({ error, message }) => {
    expect(server_message(error)).toBe(message)
  })
})
