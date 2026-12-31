// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/svelte"
import { readable, writable } from "svelte/store"
import type { TaskRunConfig } from "$lib/types"
import { make_agent_config } from "$lib/utils/lineage/__tests__/lineage_fixtures"

const { mock_load_run_configs, stores } = vi.hoisted(() => ({
  mock_load_run_configs: vi.fn(),
  // Filled by the mock factories, which vitest runs before the page loads.
  stores: {} as {
    run_configs: import("svelte/store").Writable<Record<string, object[]>>
  },
}))

vi.mock("$app/stores", () => ({
  page: readable({
    params: { project_id: "proj1", task_id: "task1", run_config_id: "rc_1" },
    url: new URL("http://localhost/run_configs/proj1/task1/rc_1"),
  }),
}))
vi.mock("$app/navigation", () => ({ goto: vi.fn(), beforeNavigate: vi.fn() }))
vi.mock("$lib/agent", () => ({ agentInfo: { set: vi.fn() } }))
vi.mock("$lib/stores", () => ({
  available_tools: readable({}),
  model_info: readable(null),
  get_task_composite_id: (project_id: string, task_id: string) =>
    `${project_id}:${task_id}`,
  load_available_models: vi.fn(),
  load_available_tools: vi.fn(),
  load_model_info: vi.fn(),
  load_task: vi.fn().mockResolvedValue({ id: "task1", name: "Support Bot" }),
  model_name: (id: string) => id,
  prompt_name_from_id: (id: string) => id,
  provider_name_from_id: (id: string) => id,
}))
vi.mock("$lib/stores/prompts_store", () => ({
  load_task_prompts: vi.fn(),
  prompts_by_task_composite_id: readable({}),
}))
vi.mock("$lib/stores/run_configs_store", () => {
  stores.run_configs = writable({})
  return {
    run_configs_by_task_composite_id: stores.run_configs,
    load_task_run_configs: mock_load_run_configs,
  }
})
vi.mock(
  "$lib/ui/run_config_component/create_new_run_config_dialog.svelte",
  async () => ({
    default: (await import("../../../../__tests__/empty_stub.svelte")).default,
  }),
)

const Page = (await import("./+page.svelte")).default

const button_names = () =>
  screen.queryAllByRole("button").map(({ textContent }) => textContent?.trim())
const subtitle = () =>
  screen.getByRole("heading", { level: 1 }).nextElementSibling?.textContent

/** Lets the page's load end with this run config in the store, or with an error. */
let finish_loading: (loaded: TaskRunConfig | null | Error) => Promise<void>

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true
  }
  stores.run_configs.set({})
  mock_load_run_configs.mockImplementation(
    () =>
      new Promise<void>((resolve, reject) => {
        finish_loading = async (loaded) => {
          if (loaded instanceof Error) {
            reject(loaded)
          } else {
            stores.run_configs.set({ "proj1:task1": loaded ? [loaded] : [] })
            resolve()
          }
          await waitFor(() =>
            expect(document.querySelector(".loading-spinner")).toBeNull(),
          )
        }
      }),
  )
})

afterEach(cleanup)

describe("the page of one run config", () => {
  it("shows its buttons as soon as it has loaded, and not before", async () => {
    render(Page)
    expect(document.querySelector(".loading-spinner")).toBeTruthy()
    expect(button_names()).toEqual([])

    await finish_loading(make_agent_config({ id: "rc_1", name: "Fast" }))
    expect(button_names()).toEqual(["Clone", "Edit"])
    expect(subtitle()).toBe("Fast")

    await fireEvent.click(screen.getByRole("button", { name: "Edit" }))
    expect(
      screen.getByLabelText<HTMLInputElement>(/Run Config Name/).value,
    ).toBe("Fast")
  })

  it.each([
    [
      "doesn't exist",
      null,
      "Run config not found. Refresh the page and try again.",
    ],
    ["fails to load", new Error("Busy"), "Unexpected error: Busy"],
  ])("says so, without buttons, when it %s", async (_, loaded, message) => {
    render(Page)
    await finish_loading(loaded)
    expect(
      [...document.querySelectorAll(".text-error")].map((e) =>
        e.textContent?.trim(),
      ),
    ).toEqual([message])
    expect(button_names()).toEqual([])
  })

  it("says Unnamed for one without a name", async () => {
    render(Page)
    await finish_loading(make_agent_config({ id: "rc_1", name: "" }))
    expect(subtitle()).toBe("Unnamed")
  })
})
