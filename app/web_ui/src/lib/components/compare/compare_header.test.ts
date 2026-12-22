// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/svelte"
import { tick } from "svelte"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { get_task_composite_id, model_info } from "$lib/stores"
import { run_configs_by_task_composite_id } from "$lib/stores/run_configs_store"
import type { ProviderModels, Task, TaskRunConfig } from "$lib/types"
import { MAX_COLUMNS } from "$lib/utils/compare/compare_url"
import { slots_from_ids } from "$lib/utils/compare/config_slots"
import type { EvalsFilter } from "$lib/utils/compare/evals_filter"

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
      view_tag: null,
      confidence: "medium",
      tags: [],
      hidden_evals: [],
      ...props,
    },
  }).component
}

const selector = (name: string) => screen.getByRole("listbox", { name })
const picked = () =>
  screen
    .getAllByRole("listbox", { name: /^(Baseline|Candidate)/ })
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
  it("names the baseline, and the candidates only for screen readers", async () => {
    render_header(["a", "b", null])
    await tick()
    expect(screen.getByText("Baseline")).toBeTruthy()
    expect(screen.queryByText(/^Candidate/)).toBeNull()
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

  it("shows its layout, but can't be used, until the task loads", async () => {
    const component = render_header(["a", "b"], { task: null })
    const card = selector("Candidate 1").closest<HTMLElement>(".border.p-5")
    expect(card?.contains(selector("Evals"))).toBe(true)
    expect(card?.inert).toBe(true)
    expect(picked()).toEqual(["", ""])

    component.$set({ task })
    await tick()
    expect(card?.inert).toBe(false)
    expect(picked()).toEqual(["Config a", "Config b"])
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

describe("the filter", () => {
  const changed: EvalsFilter = { view_tag: null, confidence: "medium" }
  const all: EvalsFilter = { view_tag: null, confidence: "all" }
  const core: EvalsFilter = { view_tag: "core", confidence: "medium" }
  const all_core: EvalsFilter = { view_tag: "core", confidence: "all" }
  const tags = [
    { tag: "core", n_evals: 13 },
    { tag: "tone", n_evals: 1 },
  ]
  const text = (element: Element | undefined) =>
    element?.textContent?.replace(/\s+/g, " ").trim()
  /** What each of the filter's selects says. */
  const selects = () =>
    screen
      .getAllByRole("listbox", { name: /^(Evals|Filter Unmeasurable)$/ })
      .map(text)

  function render_filter(filter: EvalsFilter) {
    const component = render_header(["a", "b"], { tags, ...filter })
    const on_filter = vi.fn()
    component.$on("filter", (e) => on_filter(e.detail))
    return { component, on_filter }
  }
  async function pick(select: string, name: string) {
    await fireEvent.click(selector(select))
    await fireEvent.mouseDown(option(name))
  }

  it("explains what it hides in two paragraphs", () => {
    render_header(["a", "b"])
    const paragraphs = [
      ...screen.getByRole("tooltip", { hidden: true }).querySelectorAll("p"),
    ].map(text)
    expect(paragraphs.filter(Boolean)).toEqual([
      "We suggest filtering to only evals with statistically significant changes.",
      "Uses the mid-p McNemar test for pass/fail scores and the mid-p signed-rank test for five-star scores. A change is significant when p < 0.1.",
    ])
  })

  it.each([
    { filter: changed, expected: ["Evals: Changed"] },
    { filter: all, expected: ["Evals: All"] },
    {
      filter: core,
      expected: ["Evals: core", "Filter Unmeasurable: On"],
    },
    {
      filter: all_core,
      expected: ["Evals: core", "Filter Unmeasurable: Off"],
    },
  ])("shows $expected", ({ filter, expected }) => {
    render_filter(filter)
    expect(selects()).toEqual(expected)
  })

  it("names the tag of a link while the tags load", () => {
    render_header(["a", "b"], core)
    expect(selects()).toEqual(["Evals: core", "Filter Unmeasurable: On"])
  })

  it("lists Changed, All and the eval tags with their counts", async () => {
    render_filter(changed)
    await fireEvent.click(selector("Evals"))
    expect(screen.getByText("Measurable Change")).toBeTruthy()
    expect(screen.getByText("Eval Tags")).toBeTruthy()
    expect(screen.getAllByRole("option").map(text)).toEqual([
      "Changed Filter to evals showing statistically significant changes",
      "All Shows all evals, even if changes are not statistically significant",
      "core 13 evals",
      "tone 1 eval",
    ])
  })

  it("has no tags to pick on a task with no eval tags", async () => {
    render_header(["a", "b"])
    await fireEvent.click(selector("Evals"))
    expect(screen.queryByText("Eval Tags")).toBeNull()
    expect(screen.getAllByRole("option")).toHaveLength(2)
  })

  it.each([
    { from: changed, option: "Shows all evals", expected: all },
    { from: all_core, option: "Changed", expected: changed },
    { from: all, option: "core", expected: core },
    {
      from: all_core,
      option: "tone",
      expected: { view_tag: "tone", confidence: "all" },
    },
  ])("asks for $expected", async ({ from, option, expected }) => {
    const { on_filter } = render_filter(from)
    await pick("Evals", option)
    expect(on_filter).toHaveBeenCalledOnce()
    expect(on_filter).toHaveBeenCalledWith(expected)
  })

  it("turns the filter of a tag off and on", async () => {
    const { component, on_filter } = render_filter(core)
    await fireEvent.click(selector("Filter Unmeasurable"))
    expect(screen.getAllByRole("option").map(text)).toEqual([
      "On Filter to only evals with statistically significant changes",
      "Off No filter for statistical significance",
    ])
    await fireEvent.mouseDown(option("Off"))
    expect(on_filter).toHaveBeenLastCalledWith(all_core)

    await component.$set(all_core)
    await pick("Filter Unmeasurable", "Filter to only evals")
    expect(on_filter).toHaveBeenLastCalledWith(core)
    expect(on_filter).toHaveBeenCalledTimes(2)
  })

  it("follows a filter that's changed from outside", async () => {
    const { component, on_filter } = render_filter(all_core)
    await component.$set(changed)
    expect(selects()).toEqual(["Evals: Changed"])
    expect(on_filter).not.toHaveBeenCalled()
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
