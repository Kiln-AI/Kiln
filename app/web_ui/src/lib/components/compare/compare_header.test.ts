// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/svelte"
import { tick } from "svelte"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { get_task_composite_id, model_info } from "$lib/stores"
import { run_configs_by_task_composite_id } from "$lib/stores/run_configs_store"
import type { ProviderModels, Task, TaskRunConfig } from "$lib/types"
import { MAX_COLUMNS } from "$lib/utils/compare/compare_url"
import { slots_from_ids } from "$lib/utils/compare/config_slots"

// The run config lists only open on a mounted control.
vi.mock("svelte", async (importOriginal) =>
  (await import("$lib/test_support/browser_svelte")).browser_svelte(
    importOriginal,
  ),
)
vi.mock("$app/navigation", () => ({ goto: vi.fn() }))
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
}))

// jsdom has no ResizeObserver, which places the open list.
vi.stubGlobal(
  "ResizeObserver",
  vi.fn(() => ({ observe() {}, unobserve() {}, disconnect() {} })),
)

const CompareHeader = (await import("./compare_header.svelte")).default

const task = { id: "t", name: "Task" } as Task

function saved_config(id: string): TaskRunConfig {
  return {
    id,
    name: `Config ${id}`,
    run_config_properties: {
      type: "kiln_agent",
      model_name: "gpt_5_4_mini",
      model_provider_name: "openai",
      prompt_id: "simple_prompt_builder",
      structured_output_mode: "default",
    },
  } as TaskRunConfig
}

function render_header(
  run_config_ids: (string | null)[],
  props: Record<string, unknown> = {},
) {
  return render(CompareHeader, {
    props: {
      project_id: "p",
      task,
      slots: slots_from_ids(run_config_ids),
      confidence: "medium",
      view_tag: null,
      tags: [],
      hidden_evals: [],
      ...props,
    },
  }).component
}

const selector = (name: string) => screen.getByRole("listbox", { name })
const picked = () =>
  screen
    .getAllByRole("listbox")
    .map((s) => s.textContent?.replace(/\s+/g, " ").trim())
const option = (name: string) =>
  screen.getAllByRole("option").find((o) => o.textContent?.includes(name))!
const button = (name: string | RegExp) => screen.getByRole("button", { name })

beforeEach(() => {
  cleanup()
  model_info.set({ models: [] } as unknown as ProviderModels)
  run_configs_by_task_composite_id.set({
    [get_task_composite_id("p", "t")]: ["a", "b", "c"].map(saved_config),
  })
})

describe("run config selectors", () => {
  it("names the baseline and numbers the candidates", async () => {
    render_header(["a", "b", null])
    await tick()
    expect(selector("Baseline").textContent).toContain("Config a")
    expect(selector("Candidate 1").textContent).toContain("Config b")
    expect(selector("Candidate 2").textContent).toContain("Select run config")
  })

  it("doesn't offer a run config that another selector has", async () => {
    render_header(["a", "b"])
    await tick()
    await fireEvent.click(selector("Candidate 1"))
    expect(option("Config a").getAttribute("aria-disabled")).toBe("true")
    expect(option("Config a").textContent).toContain("in use")
    expect(option("Config b").getAttribute("aria-disabled")).toBe("false")

    await fireEvent.mouseDown(option("Config c"))
    await tick()
    expect(selector("Candidate 1").textContent).toContain("Config c")
  })

  it("adds a candidate with its list open", async () => {
    render_header(["a", "b"])
    await fireEvent.click(button("+ Config"))
    expect(selector("Candidate 2")).toBeTruthy()
    expect((await screen.findAllByRole("option")).length).toBeGreaterThan(0)
  })

  it("has no + Config at the maximum", () => {
    render_header(Array(MAX_COLUMNS).fill(null))
    expect(screen.queryByRole("button", { name: "+ Config" })).toBeNull()
  })

  it("removes a candidate and empties the last one, which stays", async () => {
    render_header(["a", "b", "c"])
    await tick()
    expect(screen.queryByRole("button", { name: "Remove Baseline" })).toBeNull()

    await fireEvent.click(button("Remove Candidate 1"))
    await tick()
    expect(picked()).toEqual(["Config a", "Config c"])
    expect(document.activeElement).toBe(selector("Candidate 1"))

    await fireEvent.click(button("Remove Candidate 1"))
    await tick()
    expect(picked()).toEqual(["Config a", "Select run config"])
    expect(document.activeElement).toBe(selector("Candidate 1"))
    expect(
      screen.queryByRole("button", { name: "Remove Candidate 1" }),
    ).toBeNull()
  })

  it("moves focus to + Config when the last of several is removed", async () => {
    render_header(["a", "b", "c"])
    await tick()
    await fireEvent.click(button("Remove Candidate 2"))
    await tick()
    expect(document.activeElement).toBe(button("+ Config"))
  })

  it("greys the text of an empty selector", async () => {
    render_header(["a", null])
    await tick()
    expect(selector("Baseline").classList).not.toContain("text-gray-500")
    expect(selector("Candidate 1").classList).toContain("text-gray-500")
  })

  it("asks for a new run config for the selector it was picked in", async () => {
    const component = render_header(["a", null])
    const on_create = vi.fn()
    component.$on("create_run_config", (e) => on_create(e.detail))
    await tick()
    await fireEvent.click(selector("Candidate 1"))
    await fireEvent.mouseDown(option("New Run Configuration"))
    await tick()
    expect(on_create).toHaveBeenCalledWith({ slot_key: 1 })
  })
})

describe("confidence", () => {
  it("marks the level in use and changes it", async () => {
    render_header(["a", "b"])
    const group = within(screen.getByRole("group", { name: "Confidence" }))
    const pressed = () =>
      group
        .getAllByRole("button")
        .filter((b) => b.getAttribute("aria-pressed") === "true")
        .map((b) => b.textContent?.trim())

    expect(pressed()).toEqual(["Medium"])
    await fireEvent.click(group.getByRole("button", { name: "All" }))
    expect(pressed()).toEqual(["All"])
  })
})

describe("view menu", () => {
  const tags = [
    { tag: "core", n_evals: 13 },
    { tag: "tone", n_evals: 1 },
  ]

  it("lists the eval tags with their counts and picks one", async () => {
    const component = render_header(["a", "b"], { tags })
    const on_view = vi.fn()
    component.$on("view", (e) => on_view(e.detail))

    await fireEvent.click(button(/^View Changes/))
    expect(button("Changes (default)").getAttribute("aria-current")).toBe(
      "true",
    )
    expect(button(/^tone · 1 eval$/)).toBeTruthy()
    await fireEvent.click(button(/^core · 13 evals$/))
    expect(on_view).toHaveBeenCalledWith({ tag: "core" })
  })

  it("moves focus back to its button after a choice", async () => {
    render_header(["a", "b"], { tags })
    await fireEvent.click(button(/^View Changes/))
    await fireEvent.click(button(/^core/))
    expect(document.activeElement).toBe(button(/^View /))
  })

  it("shows the tag in use and goes back to Changes", async () => {
    const component = render_header(["a", "b"], { tags, view_tag: "core" })
    const on_view = vi.fn()
    component.$on("view", (e) => on_view(e.detail))

    await fireEvent.click(button(/^View Tag: core/))
    await fireEvent.click(button("Changes (default)"))
    expect(on_view).toHaveBeenCalledWith({ tag: null })
  })

  it("only has Changes on a task with no eval tags", async () => {
    render_header(["a", "b"])
    await fireEvent.click(button(/^View Changes/))
    expect(screen.queryByText("Eval tags")).toBeNull()
  })
})

describe("hidden evals", () => {
  it("has no button until an eval is hidden", () => {
    render_header(["a", "b"])
    expect(screen.queryByRole("button", { name: /Hidden Evals/ })).toBeNull()
  })

  it("shows one eval again, or all of them", async () => {
    const component = render_header(["a", "b"], {
      hidden_evals: [
        { eval_id: "e1", name: "Tone" },
        { eval_id: "e2", name: "Refunds" },
      ],
    })
    const on_show = vi.fn()
    const on_show_all = vi.fn()
    component.$on("show_eval", (e) => on_show(e.detail))
    component.$on("show_all_evals", on_show_all)

    await fireEvent.click(button("Hidden Evals (2)"))
    await fireEvent.click(button("Refunds"))
    expect(on_show).toHaveBeenCalledWith({ eval_id: "e2" })

    await fireEvent.click(button("Hidden Evals (2)"))
    await fireEvent.click(button("Show All"))
    expect(on_show_all).toHaveBeenCalledOnce()
  })

  it("has no Show All for a single eval", async () => {
    render_header(["a", "b"], {
      hidden_evals: [{ eval_id: "e1", name: "Tone" }],
    })
    await fireEvent.click(button("Hidden Evals (1)"))
    expect(screen.queryByRole("button", { name: "Show All" })).toBeNull()
  })
})
