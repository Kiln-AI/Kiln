import { writable } from "svelte/store"

export type AlertMessage = {
  title: string
  message: string
}

// Each alert gets a fresh id so the host re-shows the dialog even when the same
// message is raised twice in a row.
type QueuedAlert = AlertMessage & { id: number }

// Channel for the app-wide alert dialog, the in-app replacement for the
// browser's alert(). The dialog is mounted once in routes/+layout.svelte, so
// pages in both route groups and lib utilities can raise it.
function createAlertDialog() {
  const current = writable<QueuedAlert | null>(null)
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

export const alert_dialog = createAlertDialog()

export function show_alert(alert: AlertMessage) {
  alert_dialog.show(alert)
}
