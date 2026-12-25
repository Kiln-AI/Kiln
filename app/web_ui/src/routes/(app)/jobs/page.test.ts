// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/svelte"
import { readable } from "svelte/store"
import { afterEach, expect, it, vi } from "vitest"
import type { JobRecord } from "$lib/stores/jobs_api"

const job: JobRecord = {
  id: "j_1",
  type: "eval",
  status: "running",
  supports_pause: true,
  created_at: "2026-01-01T10:00:00Z",
}

vi.mock("$app/navigation", () => ({ goto: vi.fn() }))
vi.mock("$lib/stores/jobs_store", () => ({
  jobs: readable([job]),
  synced: readable(true),
  connection: readable("open"),
}))

const Page = (await import("./+page.svelte")).default

afterEach(cleanup)

it("lists the project's jobs, and has nothing that starts one", () => {
  render(Page)
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Jobs")
  expect(screen.getByText("ID: j_1")).toBeTruthy()
  expect(screen.queryByRole("button", { name: /start/i })).toBeNull()
})
