import { describe, it, expect, vi, beforeEach } from "vitest"
import { get } from "svelte/store"

vi.mock("$lib/api_client", () => ({
  client: { POST: vi.fn() },
}))

import { client } from "$lib/api_client"
import { alert_dialog } from "$lib/stores/alert_dialog_store"
import { view_logs } from "./logs"

describe("view_logs", () => {
  beforeEach(() => {
    alert_dialog.dismiss()
    vi.mocked(client.POST).mockReset()
  })

  it("shows no alert when the logs folder opens", async () => {
    vi.mocked(client.POST).mockResolvedValueOnce({
      data: {},
      error: undefined,
      response: new Response(),
    })
    await view_logs()
    expect(get(alert_dialog.current)).toBeNull()
  })

  it("shows the server's reason when the logs folder fails to open", async () => {
    vi.mocked(client.POST).mockResolvedValueOnce({
      data: undefined,
      error: { message: "No file browser available." },
      response: new Response(),
    })
    await view_logs()
    const current = get(alert_dialog.current)
    expect(current?.title).toBe("Failed to Open Logs")
    expect(current?.message).toBe("No file browser available.")
  })

  it("shows the network error when the request throws", async () => {
    vi.mocked(client.POST).mockRejectedValueOnce(
      new TypeError("Failed to fetch"),
    )
    await view_logs()
    expect(get(alert_dialog.current)?.message).toBe("Failed to fetch")
  })
})
