import { show_error_alert } from "$lib/stores/alert_dialog_store"
import { client } from "$lib/api_client"

/**
 * Opens the application logs folder in the system file browser
 */
export async function view_logs(): Promise<void> {
  try {
    const { error } = await client.POST("/api/open_logs", {})
    if (error) {
      throw error
    }
  } catch (e) {
    show_error_alert("Failed to Open Logs", e)
  }
}
