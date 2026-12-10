import { writable } from "svelte/store"
import { server_message } from "$lib/utils/error_handlers"

export type AlertMessage = {
  title: string
  message: string
}

// A new alert replaces the one on screen rather than queueing behind it. The
// fresh id lets the host re-show the dialog when the same message is raised twice.
type ShownAlert = AlertMessage & { id: number }

// Channel for the app-wide alert dialog, the in-app replacement for the
// browser's alert(). The dialog is mounted once in routes/+layout.svelte, so
// pages in both route groups and lib utilities can raise it.
function createAlertDialog() {
  const current = writable<ShownAlert | null>(null)
  let next_id = 1

  function show(alert: AlertMessage) {
    current.set({ ...alert, id: next_id++ })
  }

  function dismiss() {
    current.set(null)
  }

  return {
    current: { subscribe: current.subscribe },
    show,
    dismiss,
  }
}

const channel = createAlertDialog()

// The host's view of the channel. Callers raise alerts with show_alert or
// show_error_alert.
export const alert_dialog = {
  current: channel.current,
  dismiss: channel.dismiss,
}

export const show_alert = channel.show

// For a failed action: the title names the action, the body is the server's own
// reason without createKilnError's "Unexpected error:" framing.
export function show_error_alert(title: string, error: unknown) {
  channel.show({
    title,
    message: server_message(error) ?? "An unknown error occurred.",
  })
}
