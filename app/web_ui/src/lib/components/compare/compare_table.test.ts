// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/svelte"
import { tick } from "svelte"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { ComparisonRow, Eval, TaskRunConfig } from "$lib/types"
import {
  change,
  comparison_row,
  demo_eval,
  eval_scores_summary,
  MEDIUM_ONLY,
  met_cell,
  NOT_RUN,
  NOT_SIGNIFICANT,
  run_cell,
  under_cell,
  usage_summary,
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
/** A row's cells after its name. */
const value_cells = (name: string | RegExp) =>
  Array.from(row_named(name).querySelectorAll("td"))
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
      "Summary",
      "1 Improved",
      "1 Mixed",
      "1 No measurable change (closed)",
      "1 Not run (closed)",
      "Cost, Latency & Token Usage (closed)",
    ])
  })

  it("moves rows when the confidence changes, and keeps what was opened", async () => {
    const { component } = render_table()
    await fireEvent.click(head(/no measurable change/i))
    await fireEvent.click(head(/1 improved/i))
    await component.$set({ confidence: "high" })
    expect(heads()).toEqual([
      "Summary",
      "2 Improved (closed)",
      "1 No measurable change",
      "1 Not run (closed)",
      "Cost, Latency & Token Usage (closed)",
    ])
  })

  it("keeps small changes with the unchanged rows, unless nothing is filtered", async () => {
    const chance = comparison_row("Chance", {
      cells: rows[0].cells,
      changes: { a: change("better", { significant: NOT_SIGNIFICANT }) },
    })
    const { component } = render_table({ rows: [chance, rows[2]] })
    expect(heads()[1]).toBe("2 No measurable change (closed)")
    await component.$set({ confidence: "all" })
    expect(heads().slice(1, 3)).toEqual([
      "1 Improved",
      "1 No measurable change (closed)",
    ])
  })

  it("has no summary or sections when it can't tell what changed", () => {
    render_table({ has_changes: false })
    expect(heads()).toEqual(["Cost, Latency & Token Usage (closed)"])
    expect(row_named(/^Refunds/)).toBeTruthy()
    expect(row_named(/^Gift cards/)).toBeTruthy()
  })
})

describe("unchanged rows under target", () => {
  const SECTION = "4 No Measurable Change, Under Target"
  const INFO =
    "Evals with no statistically significant change from the baseline, where a candidate is under the eval's target."
  const under = (eval_id: string, priority: number, value: number) =>
    comparison_row(eval_id, {
      priority,
      target: { type: "min_pass_rate", value: 0.9 },
      cells: {
        base: under_cell(0.5),
        a: under_cell(value),
        b: met_cell(0.95),
      },
    })
  const under_rows = [
    under("Near", 0, 0.8),
    under("Far", 0, 0.3),
    under("Second", 1, 0.5),
    under("Third", 3, 0.5),
  ]
  const names = () =>
    screen
      .getAllByRole("button", { name: /^Hide / })
      .map((button) => button.getAttribute("aria-label")?.slice(5))

  it("are in priority groups before the other unchanged rows", () => {
    render_table({ rows: [...rows, ...under_rows] })
    expect(heads()).toEqual([
      "Summary",
      "1 Improved",
      "1 Mixed",
      SECTION,
      "P0 · 2",
      "P1 · 1 (closed)",
      "P3 · 1 (closed)",
      "1 No measurable change (closed)",
      "1 Not run (closed)",
      "Cost, Latency & Token Usage (closed)",
    ])
    expect(names()).toEqual(["Refunds", "Tone", "Far", "Near"])
  })

  it("open and close by group and as a section", async () => {
    render_table({ rows: under_rows })
    await fireEvent.click(head(/^P1/))
    await fireEvent.click(head(/^P0/))
    expect(names()).toEqual(["Second"])
    await fireEvent.click(head(/Under Target$/))
    expect(heads()[1]).toBe(`${SECTION} (closed)`)
    expect(screen.queryByRole("button", { name: /^P\d/ })).toBeNull()
    await fireEvent.click(head(/Under Target$/))
    expect(names()).toEqual(["Second"])
  })

  it("open the next group when the first has no rows left", async () => {
    const { component } = render_table({ rows: under_rows })
    await component.$set({ rows: under_rows.slice(2) })
    expect(heads().slice(2, 4)).toEqual(["P1 · 1", "P3 · 1 (closed)"])
    expect(names()).toEqual(["Second"])
  })

  it("keep focus on the next row when the first group's only row is hidden", async () => {
    const shown = [under("Zero", 0, 0.5), under("One", 1, 0.5)]
    const { component } = render_table({ rows: shown })
    component.$on("hide_eval", () => component.$set({ rows: shown.slice(1) }))
    await fireEvent.click(head(/^P1/))
    const button = screen.getByRole("button", { name: "Hide Zero" })
    button.focus()
    await fireEvent.click(button)
    await tick()
    expect(document.activeElement?.getAttribute("aria-label")).toBe("Hide One")
  })

  it("explain their section, and no other section does", () => {
    render_table({ rows: [...rows, ...under_rows] })
    const infos = screen
      .getAllByRole("rowheader")
      .filter((th) => th.querySelector("[role=tooltip]"))
    expect(infos.map(text)).toEqual([`${SECTION} ${INFO}`])
  })
})

describe("the head", () => {
  /** Each row of the head: its cells, and how many columns each spans. */
  const head_rows = () =>
    Array.from(document.querySelectorAll("thead tr")).map((row) =>
      Array.from(row.querySelectorAll("th")).map(
        (th) => `${text(th).split(" Model ID")[0]} x${th.colSpan}`,
      ),
    )

  it("groups the candidates as what's compared to the baseline", () => {
    render_table()
    expect(head_rows()).toEqual([
      ["Eval x1", "Baseline x1", "Compared to Baseline x2"],
      ["v12 x1", "v13 x1", "v13-mini x1"],
    ])
  })

  it("has no group for a side that isn't selected", async () => {
    const { component } = render_table({ candidate_ids: [] })
    expect(head_rows()).toEqual([["Eval x1", "Baseline x1"], ["v12 x1"]])
    await component.$set({ baseline_id: null, candidate_ids: ["a", "b"] })
    expect(head_rows()).toEqual([["Eval x1", "v13 x1", "v13-mini x1"]])
  })
})

describe("the summary", () => {
  /** Each cell's arrow: its color, and "up" or "down". */
  const arrows = (name: string) =>
    value_cells(name).map((cell) => {
      const arrow = cell.querySelector("svg")
      if (!arrow) return null
      const color = /compare-(better|worse)/.exec(arrow.classList.value)?.[1]
      const is_up = arrow.innerHTML.includes("M6 0l6 10H0z")
      return `${color} ${is_up ? "up" : "down"}`
    })
  const row_titles = () =>
    screen
      .getAllByRole("rowheader")
      .map(text)
      .filter((title) => / Evals$|^Avg /.test(title))

  it("counts each candidate's own results, also in a mixed row", () => {
    render_table()
    expect(values("Improved Evals")).toEqual(["–", "1", "1"])
    expect(values("Regressed Evals")).toEqual(["–", "1", "0"])
    expect(values("Not Run Evals")).toEqual(["–", "1", "1"])
    expect(values("No Measurable Change Evals")).toEqual(["–", "1", "2"])
  })

  it("counts the baseline's rows under target, and only those", () => {
    const target = { type: "min_pass_rate", value: 0.9 } as const
    render_table({
      rows: [
        ...rows,
        comparison_row("Under on both", {
          target,
          cells: { base: under_cell(0.5), a: under_cell(0.5), b: NOT_RUN },
        }),
        comparison_row("Under on the baseline", {
          target,
          cells: { base: under_cell(0.5), a: met_cell(1), b: met_cell(1) },
        }),
      ],
    })
    expect(values("Under Target Evals")).toEqual(["2", "1", "0"])
    expect(arrows("Under Target Evals")).toEqual([null, null, null])
    expect(values("Improved Evals")[0]).toBe("–")
    expect(values("No Measurable Change Evals")[0]).toBe("–")
  })

  it("has an arrow only for a candidate with changes, and mutes a 0", () => {
    render_table()
    expect(arrows("Improved Evals")).toEqual([null, "better up", "better up"])
    expect(arrows("Regressed Evals")).toEqual([null, "worse down", null])
    expect(arrows("No Measurable Change Evals")).toEqual([null, null, null])
    expect(
      within(row_named("Regressed Evals")).getByText("0").className,
    ).toContain("text-gray-500")
  })

  it("leaves out the rows that are 0 for every candidate", () => {
    render_table({ rows: rows.slice(0, 1) })
    expect(row_titles()).toEqual([
      "Improved Evals",
      "No Measurable Change Evals",
    ])
  })

  it("compares cost and latency, where down is better", () => {
    render_table({
      eval_scores: {
        scores: {
          base: usage_summary(0.01, 1000),
          a: usage_summary(0.005, 1200),
          b: usage_summary(null, 1000),
        },
        errors: {},
        loading: {},
      },
    })
    expect(values("Avg Cost")).toEqual(["–", "-50% better", "–"])
    expect(arrows("Avg Cost")).toEqual([null, "better down", null])
    expect(values("Avg Latency")).toEqual(["–", "+20% worse", "even"])
    expect(arrows("Avg Latency")).toEqual([null, "worse up", null])
  })

  it("closes", async () => {
    render_table()
    await fireEvent.click(head(/^Summary/))
    expect(
      screen.queryByRole("rowheader", { name: "Improved Evals" }),
    ).toBeNull()
  })
})

describe("rows", () => {
  it("names the score only when the eval has several", () => {
    render_table()
    expect(text(row_named(/^Refunds/).querySelector("th"))).toBe(
      "Refunds P1 · 8 cases",
    )
    expect(text(row_named(/^Tone/).querySelector("th"))).toBe(
      "Tone: Warmth P1 · 10 cases",
    )
  })

  it("has the priority under the name, not in a column", () => {
    render_table({
      has_changes: false,
      rows: [comparison_row("Tone", { priority: 0, dataset_size: 1 })],
    })
    expect(text(row_named(/^Tone/).querySelector("th"))).toBe(
      "Tone P0 · 1 case",
    )
    expect(row_named(/^Tone/).children).toHaveLength(4)
    expect(screen.queryByText("Priority")).toBeNull()
  })

  it("tints significant changes", () => {
    render_table()
    const cells = value_cells(/^Tone/)
    expect(cells.map((cell) => cell.className.match(/bg-\S+/)?.[0])).toEqual([
      "bg-gray-50",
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

  describe("when an eval is hidden", () => {
    // Refunds is in Improved, and both scores of Tone are in Mixed and below.
    async function hide(eval_id: string, shown: ComparisonRow[]) {
      const { component } = render_table({ rows: shown })
      component.$on("hide_eval", () =>
        component.$set({ rows: shown.filter((r) => r.eval_id !== eval_id) }),
      )
      const button = screen.getAllByRole("button", {
        name: `Hide ${eval_id}`,
      })[0]
      button.focus()
      await fireEvent.click(button)
      await tick()
    }
    const focused = () =>
      document.activeElement?.getAttribute("aria-label") ??
      text(document.activeElement)

    it.each([
      { hidden: "Refunds", expected: "Hide Tone" },
      { hidden: "Tone", expected: "Hide Refunds" },
    ])("moves focus to $expected", async ({ hidden, expected }) => {
      await hide(hidden, rows)
      expect(focused()).toBe(expected)
    })

    it("skips the eval's other scores", async () => {
      const { component } = render_table({ has_changes: false })
      component.$on("hide_eval", () =>
        component.$set({ rows: rows.filter((r) => r.eval_id !== "Tone") }),
      )
      const [warmth, grammar] = screen.getAllByRole("button", {
        name: "Hide Tone",
      })
      expect(grammar).toBeTruthy()
      warmth.focus()
      await fireEvent.click(warmth)
      await tick()
      expect(focused()).toBe("Hide Gift cards")
    })

    it("moves focus to the first section when it was the last one", async () => {
      await hide("Refunds", rows.slice(0, 1))
      expect(focused()).toBe("Cost, Latency & Token Usage")
    })

    it("leaves focus alone when the button didn't have it", async () => {
      const { component } = render_table()
      component.$on("hide_eval", () => component.$set({ rows: rows.slice(1) }))
      await fireEvent.click(
        screen.getByRole("button", { name: "Hide Refunds" }),
      )
      await tick()
      expect(document.activeElement).toBe(document.body)
    })
  })
})

describe("targets", () => {
  const PASS_RATE =
    "Minimum pass rate 90%. 8 of 10 test-set cases passed; 9 are needed."
  const target = { type: "min_pass_rate", value: 0.9 } as const
  const improved = comparison_row("Refunds", {
    target,
    cells: { base: met_cell(0.9), a: under_cell(0.8), b: NOT_RUN },
    changes: { a: change("better") },
  })
  const stars = comparison_row("Stars", {
    score_type: "five_star",
    target: { type: "min_mean_score", value: 4 },
    cells: { base: under_cell(3.5), a: met_cell(4.2), b: NOT_RUN },
  })
  const tick = (cell: HTMLElement) => within(cell).queryByTestId("score-target")
  const tooltip = () => screen.queryByTestId("target-tooltip")

  it("are a tick in every cell with a score, and words in one that's under", () => {
    render_table({ rows: [improved] })
    const cells = value_cells(/^Refunds/)
    expect(cells.map((cell) => tick(cell)?.style.left)).toEqual([
      "calc(90% - 0.5px)",
      "calc(90% - 0.5px)",
      undefined,
    ])
    expect(
      cells.map((cell) => within(cell).queryByText(/^Under/)?.textContent),
    ).toEqual([undefined, "Under 90% target", undefined])
    expect(text(cells[1])).toContain(PASS_RATE)
  })

  it("show without a comparison too, on the scale of the score", () => {
    render_table({ rows: [stars], has_changes: false })
    const [base, a] = value_cells(/^Stars/)
    expect(tick(base)?.style.left).toBe("calc(75% - 0.5px)")
    expect(text(base)).toContain("Under 4.0 target")
    expect(text(a)).not.toContain("Under")
    expect(text(a)).toContain(
      "Minimum mean score 4.0. The mean of the 10 test-set cases is 4.2.",
    )
  })

  it("aren't drawn for a score with no target, or an incomplete result", async () => {
    render_table({
      has_changes: false,
      rows: [
        comparison_row("Eval", {
          target,
          cells: {
            base: run_cell(0.5, { percent_complete: 0.4 }),
            a: NOT_RUN,
            b: NOT_RUN,
          },
        }),
        rows[0],
      ],
    })
    for (const cell of [...value_cells(/^Eval P1/), ...value_cells(/^Ref/)]) {
      expect(tick(cell)).toBeNull()
      expect(text(cell)).not.toMatch(/Under|Minimum/)
      await fireEvent.mouseEnter(cell)
      expect(tooltip()).toBeNull()
    }
  })

  it("are explained when the pointer is on a cell", async () => {
    render_table({ rows: [stars], has_changes: false })
    const [base] = value_cells(/^Stars/)
    await fireEvent.mouseEnter(base)
    expect(text(tooltip())).toBe(
      "Minimum mean score 4.0. The mean of the 10 test-set cases is 3.5.",
    )
    await fireEvent.mouseLeave(base)
    expect(tooltip()).toBeNull()
  })

  it.each([
    { by: "the keyboard", focus_visible: true, expected: PASS_RATE },
    { by: "a click", focus_visible: false, expected: "" },
  ])(
    "are explained on a button focused by $by: $expected",
    async ({ focus_visible, expected }) => {
      render_table({ rows: [improved] })
      const [button] = case_buttons()
      // jsdom can't tell the two apart.
      vi.spyOn(button, "matches").mockReturnValue(focus_visible)
      await fireEvent.focus(button)
      expect(text(tooltip())).toBe(expected)
      await fireEvent.blur(button)
      expect(tooltip()).toBeNull()
    },
  )

  it("describe the button of a changed cell", () => {
    render_table({ rows: [improved] })
    const id = case_buttons()[0].getAttribute("aria-describedby") ?? ""
    expect(text(document.getElementById(id))).toBe(PASS_RATE)
    cleanup()
    render_table()
    expect(case_buttons()[0].getAttribute("aria-describedby")).toBeNull()
  })

  it("make way for the tooltip about skipped cases", async () => {
    render_table({
      rows: [
        {
          ...improved,
          cells: {
            ...improved.cells,
            a: { ...under_cell(0.8), n_excluded: 2 },
          },
        },
      ],
    })
    const cell = value_cells(/^Refunds/)[1]
    const icon = cell.querySelector(".text-compare-caution") as HTMLElement
    await fireEvent.mouseEnter(cell)
    expect(tooltip()).toBeTruthy()
    await fireEvent.mouseEnter(icon)
    expect(tooltip()).toBeNull()
    await fireEvent.mouseLeave(icon)
    expect(tooltip()).toBeTruthy()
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
    return within(row_named(/^Eval P1/))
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
    render_table({ baseline_id: null, candidate_ids: [], rows: [] })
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
    expect(heads()).toEqual(["Cost, Latency & Token Usage (closed)"])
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
    expect(heads()).toEqual(["Cost, Latency & Token Usage (closed)"])
    await fireEvent.click(screen.getByRole("button", { name: "Retry" }))
    expect(on_retry).toHaveBeenCalledOnce()
  })

  it("doesn't scroll when a Retry moves focus to the first section", async () => {
    const { component } = render_table()
    const focus = vi.spyOn(head(/^Summary/), "focus")
    await component.focus_after_retry()
    expect(focus).toHaveBeenCalledWith({ preventScroll: true })
  })

  it("leaves focus alone after a Retry when it's somewhere else", async () => {
    const { component } = render_table()
    const improved = head(/1 improved/i)
    improved.focus()
    await component.focus_after_retry()
    expect(document.activeElement).toBe(improved)
  })

  it("says so when a run config's scores didn't load", () => {
    render_table({
      has_changes: false,
      rows: [comparison_row("Eval", { cells: { base: run_cell(0.5) } })],
    })
    expect(values(/^Eval P1/).slice(1)).toEqual(["Error", "Error"])
  })
})

describe("usage", () => {
  it("shows the change from the baseline without a tint", async () => {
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
    expect(screen.queryByRole("rowheader", { name: /Tokens/ })).toBeNull()

    await fireEvent.click(head(/^Cost, Latency/))
    const titles = screen.getAllByRole("rowheader").map(text)
    expect(titles.slice(-5)).toEqual([
      "Avg Cost (USD)",
      "Avg Latency",
      "Avg Input Tokens",
      "Avg Output Tokens",
      "Avg Total Tokens",
    ])
    expect(values("Avg Total Tokens")).toEqual([
      "1,000.0",
      "1,100.0 +10%",
      "Error",
    ])
    expect(values("Avg Cost (USD)")).toEqual(["–", "–", "Error"])
    expect(row_named("Avg Total Tokens").innerHTML).not.toContain("compare-")
  })

  it("is there for a task with no evals", () => {
    render_table({ rows: [] })
    expect(heads()).toEqual(["Cost, Latency & Token Usage (closed)"])
  })
})

it("tells run configs with the same name apart", () => {
  render_table({
    run_configs: run_configs.map((config) => ({ ...config, name: "Same" })),
  })
  expect(screen.getAllByRole("columnheader", { name: /^Same/ })).toHaveLength(3)
  expect(values("Improved Evals")).toEqual(["–", "1", "1"])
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
