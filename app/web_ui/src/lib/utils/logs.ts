import { show_alert } from "$lib/stores/alert_dialog_store"
import { client } from "$lib/api_client"
import { createKilnError } from "$lib/utils/error_handlers"

/**
 * Opens the application logs folder in the system file browser
 */
export async function view_logs(): Promise<void> {
  try {
    const { error } = await client.POST("/api/open_logs", {})
    if (error) {
      const errorMessage = (error as Record<string, unknown>)?.message
      if (typeof errorMessage === "string") {
        throw new Error(errorMessage)
      } else {
        throw new Error("Unknown error")
      }
    }
  } catch (e) {
    show_alert({
      title: "Failed to Open Logs",
      message: createKilnError(e).getMessage() || "An unknown error occurred.",
    })
  }
}
