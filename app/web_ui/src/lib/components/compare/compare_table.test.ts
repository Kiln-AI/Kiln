// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/svelte"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { ComparisonRow, Eval, TaskRunConfig } from "$lib/types"
import {
  change,
  comparison_row,
  demo_eval,
  eval_scores_summary,
  MEDIUM_ONLY,
  NOT_RUN,
  run_cell,
} from "$lib/utils/compare/__tests__/comparison_fixtures"
import { KilnError } from "$lib/utils/error_handlers"

const { mock_goto } = vi.hoisted(() => ({ mock_goto: vi.fn() }))
vi.mock("$app/navigation", () => ({ goto: mock_goto }))
vi.mock("posthog-js", () => ({ default: { capture: vi.fn() } }))
vi.mock("$lib/api_client", () => ({ base_url: "http://localhost" }))

const CompareTable = (await import("./compare_table.svelte")).default

const run_configs = [
  { id: "base", name: "v12" },
  { id: "a", name: "v13" },
  { id: "b", name: "v13-mini" },
].map(
  (config) =>
    ({
      ...config,
      run_config_properties: {
        type: "kiln_agent",
        model_name: "gpt_5_4_mini",
        model_provider_name: "openai",
        prompt_id: "simple_prompt_builder",
        structured_output_mode: "default",
      },
    }) as TaskRunConfig,
)

const rows: ComparisonRow[] = [
  comparison_row("Refunds", {
    tags: ["core"],
    dataset_size: 8,
    cells: { base: run_cell(0.25), a: run_cell(0.75), b: run_cell(0.25) },
    changes: { a: change("better"), b: change("same") },
  }),
  comparison_row("Tone", {
    tags: ["core"],
    score_key: "warmth",
    score_name: "Warmth",
    cells: { base: run_cell(0.7), a: run_cell(0.5), b: run_cell(0.9) },
    changes: {
      a: change("worse", { significant: MEDIUM_ONLY }),
      b: change("better"),
    },
  }),
  comparison_row("Tone", {
    tags: ["core"],
    score_key: "grammar",
    score_name: "Grammar",
    cells: { base: run_cell(0.95), a: run_cell(0.95), b: run_cell(0.95) },
    changes: { a: change("same"), b: change("same") },
  }),
  comparison_row("Gift cards", {
    cells: { base: run_cell(0.5), a: NOT_RUN, b: NOT_RUN },
  }),
]

function render_table(props: Record<string, unknown> = {}) {
  return render(CompareTable, {
    props: {
      project_id: "p",
      task_id: "t",
      run_configs,
      model_info: null,
      prompts: null,
      evals: [] as Eval[],
      baseline_id: "base",
      candidate_ids: ["a", "b"],
      rows,
      has_changes: true,
      confidence: "medium",
      view_tag: null,
      reloading: false,
      error: null,
      eval_scores: { scores: {}, errors: {}, loading: {} },
      on_run_complete: () => {},
      ...props,
    },
  })
}

const text = (element: Element | null | undefined) =>
  element?.textContent?.replace(/\s+/g, " ").trim() ?? ""
const heads = () =>
  screen
    .getAllByRole("button", { expanded: undefined })
    .filter((b) => b.hasAttribute("aria-expanded"))
    .map((b) => `${text(b)}${b.ariaExpanded === "true" ? "" : " (closed)"}`)
const head = (name: RegExp) => screen.getByRole("button", { name })
const row_named = (name: string | RegExp) =>
  screen.getByRole("rowheader", { name }).closest("tr") as HTMLElement
/** A row's cells after its name and priority. */
const value_cells = (name: string | RegExp) =>
  Array.from(row_named(name).querySelectorAll("td")).slice(1)
const values = (name: string | RegExp) => value_cells(name).map(text)
const case_buttons = () =>
  screen.getAllByRole("button", { name: /Show the cases that changed/ })

beforeEach(() => {
  cleanup()
  mock_goto.mockReset()
})

describe("sections", () => {
  it("shows the summary, the sections with rows, and usage", () => {
    render_table()
    expect(heads()).toEqual([
      "Summary · Compared with v12",
      "1 Improved",
      "1 Mixed",
      "1 Not run (closed)",
      "1 No measurable change (closed)",
      "Average Usage & Cost",
    ])
  })

  it("moves rows when the confidence changes, and keeps what was opened", async () => {
    const { component } = render_table()
    await fireEvent.click(head(/no measurable change/i))
    await fireEvent.click(head(/1 improved/i))
    await component.$set({ confidence: "high" })
    expect(heads()).toEqual([
      "Summary · Compared with v12",
      "2 Improved (closed)",
      "1 Not run (closed)",
      "1 No measurable change",
      "Average Usage & Cost",
    ])
  })

  it("counts each candidate in the summary, and splits Mixed", () => {
    render_table()
    expect(values("Improved")).toEqual(["–", "1", "0"])
    expect(values("Mixed")).toEqual(["–", "1 · 1 worse", "1 · 1 better"])
    expect(values("Regressed")).toEqual(["–", "0", "0"])
    expect(values("Not run")).toEqual(["–", "1", "1"])
    expect(values("No measurable change")).toEqual(["–", "1", "2"])
  })

  it("has no Mixed row in the summary with one candidate", () => {
    render_table({ candidate_ids: ["a"] })
    expect(screen.queryByRole("rowheader", { name: "Mixed" })).toBeNull()
  })

  it("shows one block for a tag, open again for each new tag", async () => {
    const core = rows.filter((row) => row.tags.includes("core"))
    const { component } = render_table({ rows: core, view_tag: "core" })
    expect(heads()).toEqual([
      "core · 3 scores from 2 evals",
      "Average Usage & Cost",
    ])
    await fireEvent.click(head(/^core/))
    expect(screen.queryByText("Refunds")).toBeNull()

    await component.$set({ view_tag: "other", rows: core.slice(0, 1) })
    expect(heads()[0]).toBe("other · 1 score from 1 eval")
    expect(screen.getByText("Refunds")).toBeTruthy()
  })
})

describe("rows", () => {
  it("names the score only when the eval has several", () => {
    render_table()
    expect(text(row_named(/^Refunds/).querySelector("th"))).toBe(
      "Refunds 8 cases",
    )
    expect(text(row_named(/^Tone/).querySelector("th"))).toBe(
      "Tone: Warmth 10 cases",
    )
  })

  it("tints significant changes", () => {
    render_table()
    const cells = value_cells(/^Tone/)
    expect(cells.map((cell) => cell.className.match(/bg-\S+/)?.[0])).toEqual([
      undefined,
      "bg-compare-worse-tint",
      "bg-compare-better-tint",
    ])
    expect(text(cells[1])).toBe("50% Likely range 40% to 60%")
    expect(within(cells[0]).getByTestId("score-dot").className).toContain(
      "border-2",
    )
    expect(within(cells[1]).getByTestId("score-dot").className).not.toContain(
      "border-2",
    )
  })

  it("makes only the changed cells buttons, and says which way they went", () => {
    render_table()
    expect(case_buttons().map((button) => button.ariaLabel)).toEqual([
      "Refunds, v13: significantly better. Show the cases that changed.",
      "Tone: Warmth, v13: significantly worse. Show the cases that changed.",
      "Tone: Warmth, v13-mini: significantly better. Show the cases that changed.",
    ])
  })

  it("doesn't call a change significant at All", () => {
    render_table({ confidence: "all" })
    expect(case_buttons()[0].ariaLabel).toBe(
      "Refunds, v13: better. Show the cases that changed.",
    )
  })

  it("asks for the cases of a changed cell", async () => {
    const { component } = render_table()
    const on_show_cases = vi.fn()
    component.$on("show_cases", (e) => on_show_cases(e.detail))
    await fireEvent.click(case_buttons()[1])
    expect(on_show_cases).toHaveBeenCalledWith({
      row: rows[1],
      title: "Tone: Warmth",
      candidate_id: "a",
      change: "worse",
    })
  })

  it("draws no range when there is none", () => {
    render_table({
      candidate_ids: ["a"],
      rows: [
        comparison_row("Stars", {
          score_type: "five_star",
          cells: {
            base: NOT_RUN,
            a: run_cell(4.2, {
              level: { value: 4.2, low: null, high: null, n: 5 },
            }),
          },
          changes: { a: change("better") },
        }),
      ],
    })
    expect(values(/^Stars/)[1]).toBe("4.2")
    expect(screen.queryByTestId("score-range")).toBeNull()
  })

  it("asks to hide an eval and to rename a score", async () => {
    const { component } = render_table()
    const on_hide = vi.fn()
    const on_rename = vi.fn()
    component.$on("hide_eval", (e) => on_hide(e.detail))
    component.$on("rename_score", (e) => on_rename(e.detail))

    await fireEvent.click(screen.getByRole("button", { name: "Hide Refunds" }))
    expect(on_hide).toHaveBeenCalledWith({ eval_id: "Refunds" })
    await fireEvent.click(
      screen.getByRole("button", { name: "Rename score Warmth" }),
    )
    expect(on_rename).toHaveBeenCalledWith({
      eval_id: "Tone",
      score_key: "warmth",
    })
  })
})

describe("evals without a result", () => {
  function render_row(row: Partial<ComparisonRow>, props = {}) {
    render_table({
      candidate_ids: ["a"],
      has_changes: false,
      rows: [
        comparison_row("Eval", {
          cells: { base: run_cell(0.5), a: NOT_RUN },
          ...row,
        }),
      ],
      ...props,
    })
    return within(row_named(/^Eval \d/))
  }
  const button = (name: string) => screen.getByRole("button", { name })

  it("offers to run what hasn't run", () => {
    const row = render_row({})
    expect(row.getByText("Not run")).toBeTruthy()
    expect(row.getByRole("button", { name: "Run" })).toBeTruthy()
  })

  it("offers to finish an incomplete run, with no score", () => {
    const row = render_row({
      cells: {
        base: run_cell(0.5),
        a: run_cell(0.9, { percent_complete: 0.4 }),
      },
    })
    expect(row.getByText("Eval Incomplete")).toBeTruthy()
    expect(row.getByRole("button", { name: "Run Eval" })).toBeTruthy()
    expect(row.queryByText("90%")).toBeNull()
  })

  it.each([
    [undefined, "/specs/p/t/spec_Eval/Eval/eval_configs"],
    ["rag", "/specs/p/t/spec_Eval/Eval/compare_run_configs"],
  ])("sends a judge choice for template %s to %s", async (template, url) => {
    render_row(
      { eval_config_id: null },
      { evals: [demo_eval("Eval", [], { template } as Partial<Eval>)] },
    )
    expect(screen.getByText(/Select a default judge/)).toBeTruthy()
    await fireEvent.click(button("Select Judge"))
    expect(mock_goto).toHaveBeenCalledWith(url)
  })

  it("asks for data before a judge", async () => {
    render_row({ dataset_size: 0, eval_config_id: null })
    expect(screen.queryByText(/Select a default judge/)).toBeNull()
    await fireEvent.click(button("Add Eval Data"))
    expect(mock_goto).toHaveBeenCalledWith(
      expect.stringContaining("/dataset/p/t/add_data"),
    )
  })

  it("doesn't offer to add data that only the eval builder can create", () => {
    render_row(
      { dataset_size: 0 },
      {
        evals: [
          demo_eval("Eval", [], {
            splits: { test: { source: "eval_input", filter_id: "tag::x" } },
          } as Partial<Eval>),
        ],
      },
    )
    expect(screen.getByText(/created by the eval builder/)).toBeTruthy()
    expect(screen.queryByRole("button", { name: "Add Eval Data" })).toBeNull()
  })

  it("says how many cases a score leaves out, never in red", () => {
    const row = render_row({
      cells: {
        base: run_cell(0.5),
        a: run_cell(0.5, {
          n_excluded: 6,
          level: { value: 0.5, low: 0.4, high: 0.6, n: 4 },
        }),
      },
    })
    const tooltip = row.getByText(
      "6 of 10 cases were skipped and are not reflected in this score.",
    )
    expect(tooltip.closest(".text-compare-caution")).not.toBeNull()
    expect(tooltip.closest(".text-error")).toBeNull()
  })
})

describe("without a comparison", () => {
  it("asks for run configs when none are selected", () => {
    render_table({ baseline_id: null, candidate_ids: [], rows: null })
    expect(
      screen.getByText("Select run configurations to compare"),
    ).toBeTruthy()
    expect(screen.queryByRole("table")).toBeNull()
  })

  it.each([
    ["base", [], "Select a candidate to see what changed."],
    [null, ["a"], "Select a baseline to see what changed."],
  ])("hints at the missing side", (baseline_id, candidate_ids, hint) => {
    render_table({ baseline_id, candidate_ids, has_changes: false })
    expect(screen.getByText(hint)).toBeTruthy()
    expect(heads()).toEqual(["Average Usage & Cost"])
    expect(screen.getByText("Refunds")).toBeTruthy()
  })

  it("shows an error with Retry above the plain scores", async () => {
    const { component } = render_table({
      has_changes: false,
      error: new KilnError("Broken file"),
    })
    const on_retry = vi.fn()
    component.$on("retry", on_retry)
    expect(screen.getByText(/Could not compare.*Broken file/)).toBeTruthy()
    expect(heads()).toEqual(["Average Usage & Cost"])
    await fireEvent.click(screen.getByRole("button", { name: "Retry" }))
    expect(on_retry).toHaveBeenCalledOnce()
  })

  it("says so when a run config's scores didn't load", () => {
    render_table({
      has_changes: false,
      rows: [comparison_row("Eval", { cells: { base: run_cell(0.5) } })],
    })
    expect(values(/^Eval \d/).slice(1)).toEqual(["Error", "Error"])
  })

  it("waits for the first rows, then dims old ones during a reload", async () => {
    const { component } = render_table({ rows: null, reloading: true })
    expect(screen.getByText("Loading evaluation scores...")).toBeTruthy()
    await component.$set({ rows })
    expect(screen.queryByText("Loading evaluation scores...")).toBeNull()
    expect(screen.getByRole("table").getAttribute("aria-busy")).toBe("true")
    expect(screen.getByRole("status", { name: "Loading" })).toBeTruthy()
    expect(screen.getAllByRole("rowgroup")[0].className).toContain("opacity-50")
    expect(row_named(/^Refunds/).closest("tbody")?.className).toContain(
      "opacity-50",
    )
  })
})

describe("usage", () => {
  it("shows the change from the baseline without a tint", () => {
    render_table({
      eval_scores: {
        scores: {
          base: eval_scores_summary([], 1000),
          a: eval_scores_summary([], 1100),
        },
        errors: { b: "Broken file" },
        loading: {},
      },
    })
    expect(values("Total Tokens")).toEqual(["1,000.0", "1,100.0 +10%", "Error"])
    expect(values("Cost (USD)")).toEqual(["–", "–", "Error"])
    expect(row_named("Total Tokens").innerHTML).not.toContain("compare-")
  })

  it("is there for a task with no evals", () => {
    render_table({ rows: [] })
    expect(heads()).toEqual(["Average Usage & Cost"])
  })
})

it("tells run configs with the same name apart", () => {
  render_table({
    run_configs: run_configs.map((config) => ({ ...config, name: "Same" })),
  })
  expect(screen.getAllByRole("columnheader").slice(2).map(text)).toEqual([
    expect.stringMatching(/^Same \(baseline\)/),
    expect.stringMatching(/^Same (?!\(baseline\))/),
    expect.stringMatching(/^Same (?!\(baseline\))/),
  ])
  expect(values("Improved")).toEqual(["–", "1", "0"])
})

describe("runs", () => {
  const rows_to_run: ComparisonRow[] = [
    comparison_row("Tone", {
      score_key: "warmth",
      score_name: "Warmth",
      cells: { base: run_cell(0.5), a: NOT_RUN, b: run_cell(0.9) },
      changes: { b: change("better", { significant: MEDIUM_ONLY }) },
    }),
    comparison_row("Tone", {
      score_key: "grammar",
      score_name: "Grammar",
      cells: { base: run_cell(0.5), a: NOT_RUN, b: run_cell(0.9) },
      changes: { b: change("better") },
    }),
  ]
  const progress = (done: number, errors: number) =>
    `data: ${JSON.stringify({ progress: done, total: 10, errors })}\n\n`

  let send: (chunk: string | null) => void

  beforeEach(() => {
    HTMLDialogElement.prototype.showModal = function () {
      this.setAttribute("open", "")
    }
    HTMLDialogElement.prototype.close = function () {
      this.removeAttribute("open")
    }
    const encoder = new TextEncoder()
    const stream = new ReadableStream({
      start(controller) {
        send = (chunk) =>
          chunk === null
            ? controller.close()
            : controller.enqueue(encoder.encode(chunk))
      },
    })
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({ ok: true, status: 200, body: stream })),
    )
  })
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  const settle = () => new Promise((resolve) => setTimeout(resolve, 5))
  const trigger = (score: RegExp) =>
    within(value_cells(score)[1]).getByRole("button")
  const shown_dialog = () => text(document.querySelector("dialog[open]"))
  function close_dialogs() {
    document
      .querySelectorAll("dialog")
      .forEach((dialog) => dialog.removeAttribute("open"))
  }
  async function close_shown_dialog() {
    const dialog = document.querySelector("dialog[open]") as HTMLElement
    dialog.removeAttribute("open")
    await fireEvent(dialog, new Event("close"))
  }

  /** Starts Tone on v13 and gets it to 3 of 10 cases, with its dialog closed. */
  async function start_run() {
    const on_run_complete = vi.fn()
    const { component } = render_table({ rows: rows_to_run, on_run_complete })
    expect(document.querySelectorAll("dialog")).toHaveLength(0)

    await fireEvent.click(trigger(/Warmth/))
    await settle()
    const confirm = document.querySelector("dialog[open]") as HTMLElement
    await fireEvent.click(
      within(confirm).getByRole("button", { name: "Run Eval" }),
    )
    send(progress(3, 0))
    await settle()
    expect(shown_dialog()).toContain("3 of 10")
    close_dialogs()
    return { component, on_run_complete }
  }

  async function finish_with_errors() {
    send(progress(6, 4))
    send("data: complete\n\n")
    await settle()
  }

  it("shows one run on every score of its eval", async () => {
    await start_run()
    for (const score of [/Warmth/, /Grammar/]) {
      expect(text(trigger(score))).toBe("Running...")
      await fireEvent.click(trigger(score))
      await settle()
      expect(shown_dialog()).toContain("3 of 10")
      close_dialogs()
    }
    expect(fetch).toHaveBeenCalledOnce()
  })

  it("gives focus back to the cell when its dialog closes", async () => {
    await start_run()
    await fireEvent.click(trigger(/Grammar/))
    await settle()
    expect(document.activeElement).toBe(document.querySelector("dialog[open]"))
    await close_shown_dialog()
    expect(document.activeElement).toBe(trigger(/Grammar/))
  })

  it("leaves focus alone when the cell is gone", async () => {
    await start_run()
    await fireEvent.click(trigger(/Warmth/))
    await settle()
    await fireEvent.click(head(/improved/i))
    const focused = document.activeElement
    await close_shown_dialog()
    expect(document.activeElement).toBe(focused)
  })

  it("goes on while its section is closed", async () => {
    const { on_run_complete } = await start_run()
    await fireEvent.click(head(/improved/i))
    expect(screen.queryByRole("button", { name: "Running..." })).toBeNull()

    await finish_with_errors()
    expect(on_run_complete).toHaveBeenCalledWith("a")
    await fireEvent.click(head(/improved/i))
    expect(text(trigger(/Warmth/))).toBe("Eval Errors")
    await fireEvent.click(trigger(/Warmth/))
    await settle()
    expect(shown_dialog()).toContain("10 of 10")
    expect(shown_dialog()).toContain("4 errors")
  })

  it("goes on when a confidence change moves its row", async () => {
    const { component, on_run_complete } = await start_run()
    await component.$set({ confidence: "high" })
    expect(screen.queryByRole("rowheader", { name: /Warmth/ })).toBeNull()
    await fireEvent.click(head(/no measurable change/i))
    expect(text(trigger(/Warmth/))).toBe("Running...")
    await fireEvent.click(trigger(/Warmth/))
    await settle()
    expect(shown_dialog()).toContain("3 of 10")

    await finish_with_errors()
    expect(on_run_complete).toHaveBeenCalledOnce()
    expect(shown_dialog()).toContain("4 errors")
    expect(text(trigger(/Warmth/))).toBe("Eval Errors")
  })
})

it("marks the edge of the Eval column once the table is scrolled", async () => {
  render_table()
  const table = screen.getByRole("table")
  const scroller = table.parentElement as HTMLElement
  expect(table.className).not.toContain("shadow")
  scroller.scrollLeft = 40
  await fireEvent.scroll(scroller)
  expect(table.className).toContain("[&_th.sticky]:shadow")
  scroller.scrollLeft = 0
  await fireEvent.scroll(scroller)
  expect(table.className).not.toContain("shadow")
})
