import { writable, type Readable } from "svelte/store"
import { server_message } from "$lib/utils/error_handlers"

export type LoadState<T> = {
  loading: boolean
  /** The server's own message, to go after what couldn't be loaded. */
  error: string | null
  data: T | null
}

export type LatestLoader<T> = Readable<LoadState<T>> & {
  /** `keep_data` keeps the old data in place until the new data is in. */
  load: (
    request: (signal: AbortSignal) => Promise<T>,
    options?: { keep_data?: boolean },
  ) => Promise<void>
  /** Cancels the request that's running, if any. */
  cancel: () => void
}

/** Holds what the latest request returned. A new request cancels the last one. */
export function create_latest_loader<T>(): LatestLoader<T> {
  const { subscribe, set, update } = writable<LoadState<T>>({
    loading: false,
    error: null,
    data: null,
  })
  let latest: AbortController | null = null

  return {
    subscribe,
    async load(request, { keep_data = false } = {}) {
      latest?.abort()
      const current = new AbortController()
      latest = current
      update(({ data }) => ({
        loading: true,
        error: null,
        data: keep_data ? data : null,
      }))
      try {
        const data = await request(current.signal)
        if (current.signal.aborted) return
        set({ loading: false, error: null, data })
      } catch (e) {
        if (current.signal.aborted) return
        set({
          loading: false,
          error: server_message(e) ?? "Unknown error.",
          data: null,
        })
      }
    },
    cancel() {
      latest?.abort()
      latest = null
      update((state) => ({ ...state, loading: false }))
    },
  }
}
