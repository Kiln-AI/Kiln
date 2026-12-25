// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/svelte"
import { readable, writable } from "svelte/store"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

const env = vi.hoisted(() => ({}) as Record<string, string>)
vi.mock("$env/dynamic/public", () => ({ env }))

vi.mock("$app/navigation", () => ({ beforeNavigate: vi.fn(), goto: vi.fn() }))
vi.mock("$app/stores", () => ({
  page: readable({ url: new URL("http://localhost/dataset/p/t") }),
}))
vi.mock("$lib/utils/update", () => ({
  update_update_store: vi.fn(),
  update_info: readable({ update_result: null }),
}))
vi.mock("$lib/stores/jobs_store", () => ({
  jobs: readable([]),
  active_jobs_count: readable(0),
  synced: readable(true),
  connection: readable("open"),
}))

const is_narrow = writable(false)
vi.mock("$lib/stores/viewport", () => ({
  isLg: readable(true),
  isNarrowViewport: is_narrow,
}))

const stub = vi.hoisted(
  () => () => import("./__tests__/sidebar_rail_progress_widget_stub.svelte"),
)
vi.mock("./chat_bar.svelte", stub)
vi.mock("./select_tasks_menu.svelte", stub)
vi.mock("$lib/ui/progress_widget.svelte", stub)
vi.mock("$lib/ui/data_guide_progress_widget.svelte", stub)

const Layout = (await import("./+layout.svelte")).default

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () {
    this.setAttribute("open", "")
  }
})

afterEach(() => {
  cleanup()
  delete env.PUBLIC_ENABLE_JOBS
})

const jobs_entry = () => screen.queryByRole("button", { name: "Jobs" })
const jobs_dialog = () =>
  screen
    .queryAllByRole("dialog", { hidden: true })
    .find(
      (dialog) => dialog.querySelector("h3")?.textContent?.trim() === "Jobs",
    )

describe.each([
  { sidebar: "full sidebar", narrow: false },
  { sidebar: "rail", narrow: true },
])("Jobs in the $sidebar", ({ narrow }) => {
  beforeEach(() => is_narrow.set(narrow))

  it.each([undefined, "true"])(
    "has an entry that opens the dialog when PUBLIC_ENABLE_JOBS is %s",
    async (value) => {
      if (value) env.PUBLIC_ENABLE_JOBS = value
      render(Layout)
      const rail = screen.queryByRole("navigation", { name: "Primary" })
      expect(rail !== null).toBe(narrow)
      expect(jobs_dialog()?.hasAttribute("open")).toBe(false)
      await fireEvent.click(jobs_entry()!)
      expect(jobs_dialog()?.hasAttribute("open")).toBe(true)
    },
  )

  it('is hidden when PUBLIC_ENABLE_JOBS is "false"', () => {
    env.PUBLIC_ENABLE_JOBS = "false"
    render(Layout)
    expect(jobs_entry()).toBeNull()
    expect(jobs_dialog()).toBeUndefined()
  })
})
