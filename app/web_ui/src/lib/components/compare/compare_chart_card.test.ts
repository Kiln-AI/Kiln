// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/svelte"
import { beforeEach, describe, expect, it, vi } from "vitest"
import type { ComparisonRow, TaskRunConfig } from "$lib/types"
import {
  change,
  comparison_row,
  NOT_SIGNIFICANT,
  run_cell,
} from "$lib/utils/compare/__tests__/comparison_fixtures"

vi.mock("$lib/components/compare_radar_chart.svelte", async () => ({
  default: (await import("./__tests__/radar_chart_stub.svelte")).default,
}))

const CompareChartCard = (await import("./compare_chart_card.svelte")).default

// Two of them have the same name.
const run_configs = [
  { id: "base", name: "v12" },
  { id: "a", name: "v13" },
  { id: "b", name: "v13" },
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

const cells = { base: run_cell(0.5), a: run_cell(0.7), b: run_cell(0.7) }
const row = (
  eval_id: string,
  a: ReturnType<typeof change>,
  overrides: Partial<ComparisonRow> = {},
) =>
  comparison_row(eval_id, {
    cells,
    changes: { a, b: change("same") },
    ...overrides,
  })

const worse = row("Worse", change("worse"), { priority: 0 })
const better = row("Better", change("better"))
const better_p0 = row("Better P0", change("better"), { priority: 0 })
const chance = row("Chance", change("better", { significant: NOT_SIGNIFICANT }))
const same = row("Same", change("same"))

function render_card(props: Record<string, unknown> = {}) {
  return render(CompareChartCard, {
    props: {
      rows: [worse, better, better_p0, chance, same],
      baseline_id: "base",
      candidate_ids: ["a", "b"],
      confidence: "medium",
      view_tag: null,
      run_configs,
      model_info: null,
      prompts: null,
      eval_scores: { scores: {}, errors: {}, loading: {} },
      reloading: false,
      ...props,
    },
  })
}

const radar = () => screen.getByTestId("radar-stub").dataset
const legend_items = () => screen.getAllByRole("listitem")
const legend_button = (i: number) =>
  legend_items()[i].querySelector("button") as HTMLButtonElement
const pressed = () =>
  legend_items().map((_, i) => legend_button(i).ariaPressed === "true")

beforeEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe("CompareChartCard", () => {
  it("shows the changed scores on a radar, in the order of the sections", () => {
    render_card()
    expect(screen.getByText("Radar Chart")).toBeTruthy()
    expect(radar()).toMatchObject({
      axes: "Better P0,Better,Worse,Cost Efficiency,Speed",
      series: "base,a,b",
    })
  })

  it("follows a tag view's order, which has no sections", () => {
    render_card({ view_tag: "core" })
    expect(radar().axes).toBe("Better P0,Worse,Better,Cost Efficiency,Speed")
  })

  it.each([
    { name: "two", rows: [better, worse, same] },
    { name: "one", rows: [better, same] },
  ])("uses a slope chart when $name changed", ({ rows }) => {
    render_card({ rows })
    expect(screen.getByText("Slope Chart")).toBeTruthy()
    expect(screen.queryByTestId("radar-stub")).toBeNull()
    expect(
      screen.getAllByRole("group", { name: "v12 compared with v13" }),
    ).toHaveLength(2)
  })

  it.each([
    {
      confidence: "high",
      rows: [chance, same],
      title: "No measurable change at High confidence.",
      message: "Select All to see less significant changes.",
    },
    {
      confidence: "medium",
      rows: [chance, same],
      title: "No measurable change at Medium confidence.",
      message: "Select All to see less significant changes.",
    },
    { confidence: "all", rows: [same], title: "No change.", message: null },
  ])("says so when nothing changed at $confidence", (state) => {
    const { confidence, rows, title, message } = state
    render_card({ confidence, rows })
    expect(screen.getByText(title)).toBeTruthy()
    expect(screen.queryByText(/^Select All/)?.textContent ?? null).toBe(message)
    expect(screen.queryAllByRole("listitem")).toHaveLength(0)
  })

  it.each([
    {
      confidence: "medium",
      rows: [better, worse, chance, same],
      expected: "2 did not change in a statistically significant manner",
    },
    {
      confidence: "all",
      rows: [better, worse, chance, same],
      expected: "1 did not change",
    },
    { confidence: "medium", rows: [better, worse], expected: null },
  ])("counts what did not change: $expected", (state) => {
    const { confidence, rows, expected } = state
    render_card({ confidence, rows })
    const line = screen.queryByText(/did not change/)
    expect(line?.textContent?.trim() ?? null).toBe(expected)
  })

  it.each([
    { panels: "in one row", width: 1000, expected: "items-center" },
    { panels: "in two rows", width: 600, expected: "items-start" },
  ])("aligns the legend with panels $panels", ({ width, expected }) => {
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(width)
    render_card({ rows: [better, worse] })
    const legend = screen.getByRole("list").parentElement
    expect(legend?.parentElement?.className).toContain(expected)
  })

  it("hides one of two run configs with the same name, and shows it again", async () => {
    render_card()
    const { axes } = radar()
    await fireEvent.click(legend_button(2))
    expect(radar().hidden).toBe("b")
    expect(radar().axes).toBe(axes)
    expect(pressed()).toEqual([true, true, false])

    await fireEvent.click(legend_button(2))
    expect(radar().hidden).toBe("")
  })

  it("brings out the run config that the legend is pointed at", async () => {
    render_card()
    await fireEvent.mouseEnter(legend_button(1))
    expect(radar().highlighted).toBe("a")
    await fireEvent.mouseLeave(legend_button(1))
    expect(radar().highlighted).toBe("")
  })

  it("shows a hidden run config that was removed and picked again", async () => {
    const { component } = render_card()
    await fireEvent.click(legend_button(2))
    await component.$set({ candidate_ids: ["a"] })
    await component.$set({ candidate_ids: ["a", "b"] })
    expect(pressed()).toEqual([true, true, true])
  })
})
