// @vitest-environment jsdom
// The dropdown writes its own tooltip copy on the run page, and that write
// lands in the same prop a caller can supply. A caller that brings its own
// copy is explaining something the house text does not — which run config an
// eval is written against, say — so its text has to survive the options
// loading underneath it.
import { cleanup, fireEvent, render } from "@testing-library/svelte"
import { tick } from "svelte"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { model_info } from "$lib/stores"
import { run_configs_by_task_composite_id } from "$lib/stores/run_configs_store"
import { last_used_run_config_store } from "$lib/stores/last_used_run_config_store"
import type { ProviderModels, Task, TaskRunConfig } from "$lib/types"

// The list only opens on a mounted control.
vi.mock("svelte", async (importOriginal) =>
  (await import("$lib/test_support/browser_svelte")).browser_svelte(
    importOriginal,
  ),
)
vi.mock("$app/navigation", () => ({ goto: vi.fn() }))
// The control loads prompts and run configs on mount. Both are stubbed to
// no-ops so the test drives the stores directly and reaches no network — the
// stores themselves are the real ones, seeded below.
vi.mock("$lib/stores/prompts_store", async () => {
  const { writable } = await import("svelte/store")
  return {
    load_task_prompts: vi.fn(),
    prompts_by_task_composite_id: writable({}),
  }
})
vi.mock("$lib/stores/run_configs_store", async (import_original) => ({
  ...(await import_original<Record<string, unknown>>()),
  load_task_run_configs: vi.fn(),
  update_task_default_run_config: vi.fn(async () => undefined),
}))

// jsdom has no ResizeObserver, which places the open list.
vi.stubGlobal(
  "ResizeObserver",
  vi.fn(() => ({ observe() {}, unobserve() {}, disconnect() {} })),
)

const SavedRunConfigsDropdown = (
  await import("./saved_run_configs_dropdown.svelte")
).default
const SavedRunConfigsDropdownHarness = (
  await import("./__tests__/info_description_harness.svelte")
).default

const project_id = "project_1"
const current_task = { id: "task_1", name: "Task" } as Task
const composite_id = `${project_id}:${current_task.id}`

const CALLER_COPY = "The run config this eval tests."
const HOUSE_COPY_WITH_SAVED_CONFIGS =
  "Pick a saved run config, or choose 'Custom' to set up this run yourself."

function saved_config(id: string): TaskRunConfig {
  return {
    id,
    name: id,
    run_config_properties: {
      type: "kiln_agent",
      model_name: "gpt_5_4_mini",
      model_provider_name: "openai",
      prompt_id: "simple_prompt_builder",
      structured_output_mode: "default",
    },
  } as TaskRunConfig
}

beforeEach(() => {
  cleanup()
  // Set, so the mount's model-info load returns early rather than fetching.
  model_info.set({ models: [] } as unknown as ProviderModels)
  // No saved configs yet: the options below arrive after the first render,
  // which is the moment the default copy used to overwrite the caller's.
  run_configs_by_task_composite_id.set({})
  last_used_run_config_store.set({})
})

async function load_two_saved_configs() {
  run_configs_by_task_composite_id.set({
    [composite_id]: [saved_config("rc_1"), saved_config("rc_2")],
  })
  await tick()
  await tick()
}

describe("saved run configs dropdown tooltip", () => {
  it("keeps a caller's tooltip when the options load", async () => {
    const { getByTestId } = render(SavedRunConfigsDropdownHarness, {
      props: { project_id, current_task, info_description: CALLER_COPY },
    })
    await load_two_saved_configs()

    expect(getByTestId("tooltip_copy").textContent).toBe(CALLER_COPY)
  })

  it("still explains itself when the caller supplies no tooltip", async () => {
    const { getByTestId } = render(SavedRunConfigsDropdownHarness, {
      props: { project_id, current_task },
    })
    await load_two_saved_configs()

    expect(getByTestId("tooltip_copy").textContent).toBe(
      HOUSE_COPY_WITH_SAVED_CONFIGS,
    )
  })
})

// A page that passes its own copy of the task (the dataset run page does, for
// a multi-turn conversation) never sees the store reload that follows the
// save, so the control has to show the new default itself.
describe("set as task default", () => {
  it("shows the new default straight away on a page holding its own task", async () => {
    await load_two_saved_configs()
    const task = { ...current_task, default_run_config_id: "rc_1" } as Task
    const { queryByText } = render(SavedRunConfigsDropdown, {
      props: { project_id, current_task: task, selected_run_config_id: "rc_2" },
    })
    await tick()
    const link = queryByText("Set as Task Default")
    expect(link).not.toBeNull()
    await fireEvent.click(link as HTMLElement)
    await tick()
    await tick()
    expect(queryByText("Set as Task Default")).toBeNull()
  })
})

describe("save current options", () => {
  it("is offered for options that aren't saved yet", async () => {
    await load_two_saved_configs()
    const { getByRole } = render(SavedRunConfigsDropdown, {
      props: {
        project_id,
        current_task,
        auto_select_default: false,
        selected_run_config_id: "custom",
      },
    })
    await tick()
    expect(getByRole("button", { name: "Save Current Options" })).toBeTruthy()
  })
})

describe("run configs in use elsewhere", () => {
  async function open_dropdown(props: Record<string, unknown>) {
    await load_two_saved_configs()
    const { getByRole, getAllByRole } = render(SavedRunConfigsDropdown, {
      props: {
        project_id,
        current_task,
        run_page: false,
        auto_select_default: false,
        selected_run_config_id: null,
        ...props,
      },
    })
    await fireEvent.click(getByRole("listbox"))
    const option = (name: string) =>
      getAllByRole("option").find((o) => o.textContent?.includes(name))!
    return { select: getByRole("listbox"), option }
  }

  it("marks them, and doesn't let them be picked", async () => {
    const { select, option } = await open_dropdown({
      in_use_run_config_ids: ["rc_1"],
      empty_label: "Select run config",
    })
    expect(option("rc_1").textContent).toContain("in use")
    expect(option("rc_1").getAttribute("aria-disabled")).toBe("true")
    expect(option("rc_2").textContent).not.toContain("in use")

    await fireEvent.mouseDown(option("rc_1"))
    expect(select.textContent).toContain("Select run config")
    await fireEvent.mouseDown(option("rc_2"))
    expect(select.textContent).toContain("rc_2")
  })

  it("marks none by default", async () => {
    const { select, option } = await open_dropdown({})
    expect(option("rc_1").getAttribute("aria-disabled")).toBe("false")
    expect(option("rc_1").textContent).not.toContain("in use")
    expect(select.textContent).toContain("Select an option")
  })
})
