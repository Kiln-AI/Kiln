import { get } from "svelte/store"
import { expect, it } from "vitest"
import { create_latest_loader } from "./latest_loader"

/** A request that waits to be answered. */
function pending_request() {
  let resolve: (value: string) => void = () => {}
  let signal: AbortSignal | null = null
  return {
    request: (s: AbortSignal) => {
      signal = s
      return new Promise<string>((r) => (resolve = r))
    },
    answer: (value: string) => resolve(value),
    is_cancelled: () => signal?.aborted,
  }
}

it("holds the latest request's data, and cancels the one before", async () => {
  const loader = create_latest_loader<string>()
  const old = pending_request()
  const latest = pending_request()
  const loads = [loader.load(old.request), loader.load(latest.request)]
  expect(old.is_cancelled()).toBe(true)
  expect(get(loader)).toEqual({ loading: true, error: null, data: null })

  latest.answer("new")
  old.answer("old")
  await Promise.all(loads)
  expect(get(loader)).toEqual({ loading: false, error: null, data: "new" })
})

it("keeps old data during a reload only when asked", async () => {
  const loader = create_latest_loader<string>()
  await loader.load(async () => "first")
  const kept = loader.load(async () => "second", { keep_data: true })
  expect(get(loader)).toEqual({ loading: true, error: null, data: "first" })
  await kept
  const dropped = loader.load(async () => "third")
  expect(get(loader).data).toBeNull()
  await dropped
})

it("holds the error of a request that failed", async () => {
  const loader = create_latest_loader<string>()
  await loader.load(async () => {
    throw { message: "It broke." }
  })
  expect(get(loader)).toEqual({
    loading: false,
    error: "It broke.",
    data: null,
  })
})

it("drops the answer to a cancelled request", async () => {
  const loader = create_latest_loader<string>()
  const { request, answer } = pending_request()
  const load = loader.load(request)
  loader.cancel()
  answer("late")
  await load
  expect(get(loader)).toEqual({ loading: false, error: null, data: null })
})

it("ignores the error of a request that a newer one cancelled", async () => {
  const loader = create_latest_loader<string>()
  const cancelled = loader.load(
    (signal) =>
      new Promise((_, reject) =>
        signal.addEventListener("abort", () => reject(new Error("Aborted"))),
      ),
  )
  const latest = pending_request()
  const load = loader.load(latest.request)
  await cancelled
  expect(get(loader)).toEqual({ loading: true, error: null, data: null })
  latest.answer("new")
  await load
  expect(get(loader).data).toBe("new")
})
