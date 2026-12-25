// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/svelte"
import { tick } from "svelte"
import { beforeEach, describe, expect, it, vi } from "vitest"
import type { ComparisonRow, TaskRunConfig } from "$lib/types"
import {
  change,
  comparison_row,
  NOT_RUN,
  NOT_SIGNIFICANT,
  run_cell,
  under_cell,
} from "$lib/utils/compare/__tests__/comparison_fixtures"

vi.mock("$lib/components/compare_radar_chart.svelte", async () => ({
  default: (await import("./__tests__/radar_chart_stub.svelte")).default,
}))

const CompareChartCard = (await import("./compare_chart_card.svelte")).default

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
const under_target = row("Under target", change("same"), {
  cells: { ...cells, a: under_cell(0.7) },
})
const not_run = comparison_row("Not run", {
  cells: { base: run_cell(0.5), a: NOT_RUN, b: NOT_RUN },
})

function render_card(props: Record<string, unknown> = {}) {
  return render(CompareChartCard, {
    props: {
      rows: [worse, better, better_p0, chance, same, not_run],
      baseline_id: "base",
      candidate_ids: ["a", "b"],
      confidence: "medium",
      view_tag: null,
      run_configs,
      model_info: null,
      prompts: null,
      eval_scores: { scores: {}, errors: {}, loading: {} },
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

function focus(button: HTMLButtonElement, by: "keyboard" | "click") {
  // jsdom can't tell the two apart.
  vi.spyOn(button, "matches").mockReturnValue(by === "keyboard")
  button.focus()
}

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

  it("shows every score that a candidate has when nothing is filtered", () => {
    render_card({ confidence: "all" })
    expect(radar().axes).toBe(
      "Better P0,Better,Chance,Worse,Same,Cost Efficiency,Speed",
    )
    expect(screen.queryByText(/did not change/)).toBeNull()
  })

  it("is a radar from one changed score up", () => {
    render_card({ rows: [better, same] })
    expect(radar().axes).toBe("Better,Cost Efficiency,Speed")
  })

  it.each([
    { view_tag: null, control: "Evals: All" },
    { view_tag: "core", control: "Filter Unmeasurable: Off" },
  ])("points to $control when nothing changed", ({ view_tag, control }) => {
    render_card({ rows: [chance, same, not_run], view_tag })
    expect(screen.getByText("No measurable change.")).toBeTruthy()
    expect(
      screen.getByText(
        `Select "${control}" to see scores without a statistically significant change.`,
      ),
    ).toBeTruthy()
    expect(screen.queryByTestId("radar-stub")).toBeNull()
    expect(screen.queryAllByRole("listitem")).toHaveLength(0)
  })

  it("says that nothing changed when every row is under target", () => {
    render_card({ rows: [under_target] })
    expect(screen.getByText("No measurable change.")).toBeTruthy()
  })

  it.each(["medium", "all"])(
    "has nothing to compare when no candidate ran, at %s",
    (confidence) => {
      render_card({ rows: [not_run], confidence })
      expect(screen.getByText("No scores to compare.")).toBeTruthy()
      expect(screen.queryByText(/^Select/)).toBeNull()
      expect(screen.queryByTestId("radar-stub")).toBeNull()
    },
  )

  it.each([
    { view_tag: null, title: "All evals are hidden." },
    { view_tag: "core", title: "All evals with this tag are hidden." },
  ])("says so when $title", ({ view_tag, title }) => {
    render_card({ rows: [], view_tag })
    expect(screen.getByText(title)).toBeTruthy()
    expect(screen.getByText(/^Select "Hidden Evals"/)).toBeTruthy()
    expect(screen.queryByText("No scores to compare.")).toBeNull()
  })

  it.each([
    {
      rows: [better, worse, chance, same, not_run],
      expected: "2 did not change in a statistically significant manner",
    },
    {
      rows: [better, chance, same, under_target],
      expected: "3 did not change in a statistically significant manner",
    },
    { rows: [better, worse, not_run], expected: null },
  ])("counts what did not change: $expected", ({ rows, expected }) => {
    render_card({ rows })
    const line = screen.queryByText(/did not change/)
    expect(line?.textContent?.trim() ?? null).toBe(expected)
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

  it("goes back to the focused run config when the pointer leaves another", async () => {
    render_card()
    focus(legend_button(1), "keyboard")
    await fireEvent.mouseEnter(legend_button(2))
    expect(radar().highlighted).toBe("b")
    await fireEvent.mouseLeave(legend_button(2))
    expect(radar().highlighted).toBe("a")
  })

  it("keeps the run config under the pointer when another loses focus", async () => {
    render_card()
    focus(legend_button(1), "keyboard")
    await fireEvent.mouseEnter(legend_button(2))
    legend_button(1).blur()
    await tick()
    expect(radar().highlighted).toBe("b")
  })

  it("lets go of a run config that was clicked once the pointer leaves", async () => {
    render_card()
    await fireEvent.mouseEnter(legend_button(1))
    focus(legend_button(1), "click")
    await fireEvent.mouseLeave(legend_button(1))
    expect(radar().highlighted).toBe("")
  })

  it("lets go of a run config that was removed under the pointer", async () => {
    const { component } = render_card()
    await fireEvent.mouseEnter(legend_button(2))
    await component.$set({ candidate_ids: ["a"] })
    expect(radar().highlighted).toBe("")
    focus(legend_button(1), "keyboard")
    await tick()
    expect(radar().highlighted).toBe("a")
  })

  it("shows a hidden run config that was removed and picked again", async () => {
    const { component } = render_card()
    await fireEvent.click(legend_button(2))
    await component.$set({ candidate_ids: ["a"] })
    await component.$set({ candidate_ids: ["a", "b"] })
    expect(pressed()).toEqual([true, true, true])
  })
})
