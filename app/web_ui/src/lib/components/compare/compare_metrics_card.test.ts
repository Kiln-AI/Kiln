// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/svelte"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { ComparisonRow, TaskRunConfig } from "$lib/types"
import {
  comparison_row,
  NOT_RUN,
  run_cell,
  usage_summary,
} from "$lib/utils/compare/__tests__/comparison_fixtures"

// The lists only open on a mounted control.
vi.mock("svelte", async (importOriginal) =>
  (await import("$lib/test_support/browser_svelte")).browser_svelte(
    importOriginal,
  ),
)
vi.mock("./compare_metrics_chart.svelte", async () => ({
  default: (await import("./__tests__/metrics_chart_stub.svelte")).default,
}))

const CompareMetricsCard = (await import("./compare_metrics_card.svelte"))
  .default

const run_configs = ["a", "b", "c"].map(
  (id) =>
    ({
      id,
      name: `Config ${id}`,
      run_config_properties: {
        type: "kiln_agent",
        model_name: "gpt_5_4_mini",
        model_provider_name: "openai",
        prompt_id: "simple_prompt_builder",
        structured_output_mode: "default",
      },
    }) as TaskRunConfig,
)

const row = (
  eval_id: string,
  ran: string[],
  overrides: Partial<ComparisonRow> = {},
) =>
  comparison_row(eval_id, {
    score_name: eval_id,
    cells: Object.fromEntries(
      ["a", "b", "c"].map((id) => [
        id,
        ran.includes(id) ? run_cell(0.5) : NOT_RUN,
      ]),
    ),
    ...overrides,
  })
const core = row("Refunds", ["a", "b"], { tags: ["core"] })
const orders = row("Orders", ["a", "b", "c"])
const never_run = row("Gift cards", [], { tags: ["gifts"] })

const usage = Object.fromEntries(
  ["a", "b", "c"].map((id) => [id, usage_summary(0.02, 900)]),
)
const eval_scores = (overrides = {}) => ({
  scores: usage,
  errors: {},
  loading: {},
  ...overrides,
})
const on_retry = vi.fn()

function render_card(props: Record<string, unknown> = {}) {
  return render(CompareMetricsCard, {
    props: {
      rows: [core, orders, never_run],
      run_configs,
      model_info: null,
      prompts: null,
      eval_scores: eval_scores(),
      loading: false,
      load_error: null,
      compare_href: "/compare",
      on_retry,
      x_axis: null,
      y_axis: null,
      x_log: true,
      y_log: false,
      ...props,
    },
  })
}

const chart = () => ({ ...screen.getByTestId("metrics-stub").dataset })
const retry_button = () =>
  screen.getByRole<HTMLButtonElement>("button", { name: "Retry" })
const select = (axis: "X Axis" | "Y Axis") =>
  screen.getByRole("listbox", { name: axis })
const text_of = (element: Element) =>
  element.textContent?.replace(/\s+/g, " ").trim()
const log_scale = (axis: "X Axis" | "Y Axis") =>
  screen.getByRole<HTMLInputElement>("checkbox", { name: `Log scale, ${axis}` })
async function open(axis: "X Axis" | "Y Axis") {
  await fireEvent.click(select(axis))
  return screen.findAllByRole("option")
}
async function pick(axis: "X Axis" | "Y Axis", label: string) {
  const options = await open(axis)
  await fireEvent.mouseDown(
    options.find((option) => text_of(option)?.startsWith(label))!,
  )
}

beforeEach(() => {
  cleanup()
  on_retry.mockReset()
  // jsdom has no ResizeObserver, which places the open list.
  vi.stubGlobal(
    "ResizeObserver",
    vi.fn(() => ({ observe() {}, unobserve() {}, disconnect() {} })),
  )
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe("CompareMetricsCard", () => {
  it("starts with the core tag by cost, and counts who isn't shown", () => {
    render_card()
    expect(
      screen.getByRole("heading", { name: "Compare Overview" }),
    ).toBeTruthy()
    expect(text_of(select("Y Axis"))).toBe("Y Axis: Evals Tagged core")
    expect(text_of(select("X Axis"))).toBe("X Axis: Cost")
    expect(chart()).toMatchObject({
      x: "Avg Cost",
      y: "Avg Score, Evals Tagged core",
      points: "a,b",
      series: "a,b,c",
    })
    expect(
      screen.getByText(
        "1 of 3 run configs isn't shown because it hasn't run the eval tagged core.",
      ),
    ).toBeTruthy()
  })

  it("links to Compare", () => {
    render_card()
    const link = screen.getByRole("link", { name: "Compare in Detail" })
    expect(link.getAttribute("href")).toBe("/compare")
    expect(text_of(link.parentElement!)).toBe(
      "Weigh quality against cost and speed. Compare in Detail",
    )
  })

  it("has the same list for both axes, and can't pick a tag that nobody ran", async () => {
    render_card()
    const labels = (await open("Y Axis")).map(text_of)
    expect(labels.slice(0, 2)).toEqual(["Cost", "Latency"])
    const gifts = screen
      .getAllByRole("option")
      .find((option) => text_of(option)?.startsWith("Evals Tagged gifts"))!
    expect(text_of(gifts)).toContain(
      "1 eval with this tag. No run config has run it.",
    )
    await fireEvent.mouseDown(gifts)
    expect(chart().y).toBe("Avg Score, Evals Tagged core")
    await fireEvent.click(select("Y Axis"))
    expect((await open("X Axis")).map(text_of)).toEqual(labels)
  })

  it("charts the metrics picked", async () => {
    render_card()
    await pick("Y Axis", "Orders")
    await pick("X Axis", "Latency")
    expect(chart()).toMatchObject({
      x: "Avg Latency",
      y: "Orders",
      points: "a,b,c",
    })
    expect(screen.queryByText(/shown because/)).toBeNull()
  })

  it("charts the average of all evals, and counts who hasn't run them all", async () => {
    render_card({ rows: [core, orders] })
    await pick("Y Axis", "All Evals")
    expect(chart()).toMatchObject({
      y: "Avg Score, All Evals",
      points: "a,b",
    })
    expect(
      screen.getByText(
        "1 of 3 run configs isn't shown because it hasn't run all 2 evals.",
      ),
    ).toBeTruthy()
  })

  it("starts with the metrics it's given", () => {
    render_card({ x_axis: "score:Orders:overall", y_axis: "usage:mean_cost" })
    expect(chart()).toMatchObject({ x: "Orders", y: "Avg Cost" })
  })

  it("starts with a tag that no run config has fully run, and says so", () => {
    render_card({ y_axis: "tag:gifts" })
    expect(text_of(select("Y Axis"))).toBe("Y Axis: Evals Tagged gifts")
    expect(
      screen.getByText("No run config has run the eval tagged gifts."),
    ).toBeTruthy()
  })

  it.each([
    { x_axis: "score:gone:overall", y_axis: "tag:gone" },
    { x_axis: null, y_axis: "gone" },
    { x_axis: "gone", y_axis: null },
  ])("starts on the defaults for $x_axis and $y_axis", (axes) => {
    render_card(axes)
    expect(chart()).toMatchObject({
      x: "Avg Cost",
      y: "Avg Score, Evals Tagged core",
    })
  })

  it("keeps what's picked when new scores come in", async () => {
    const { component } = render_card({
      rows: [row("Refunds", ["a"], { tags: ["core"] }), orders],
    })
    expect(chart().y).toBe("Orders")
    await component.$set({ rows: [core, orders] })
    expect(chart().y).toBe("Orders")
  })

  describe("log scale", () => {
    const REASON = "Off because a log scale can't show 0."
    const free = eval_scores({
      scores: { ...usage, a: usage_summary(0, 900) },
    })

    it("can be turned on and off for each axis", async () => {
      render_card()
      expect(log_scale("X Axis").checked).toBe(true)
      expect(log_scale("Y Axis").checked).toBe(false)
      expect(chart().log).toBe("x")

      await fireEvent.click(log_scale("Y Axis"))
      expect(chart().log).toBe("x,y")
      await fireEvent.click(log_scale("X Axis"))
      expect(chart().log).toBe("y")
    })

    it("stays as it is with another metric", async () => {
      render_card({ x_log: false, y_log: true })
      await pick("X Axis", "Latency")
      await pick("Y Axis", "Orders")
      expect(chart()).toMatchObject({ x: "Avg Latency", y: "Orders", log: "y" })
    })

    it("is off, and says why, while a run config is at 0", async () => {
      render_card({ eval_scores: free })
      expect(chart()).toMatchObject({ points: "a,b", log: "" })
      expect(log_scale("X Axis")).toMatchObject({
        checked: false,
        disabled: true,
      })
      expect(screen.getByText(REASON)).toBeTruthy()
      expect(log_scale("Y Axis").disabled).toBe(false)

      await pick("X Axis", "Latency")
      expect(log_scale("X Axis")).toMatchObject({
        checked: true,
        disabled: false,
      })
      expect(screen.queryByText(REASON)).toBeNull()
      expect(chart().log).toBe("x")
    })
  })

  it("says why when no run config has a point", async () => {
    render_card()
    await pick("Y Axis", "Gift cards")
    expect(screen.getByText("No run configs to show.")).toBeTruthy()
    expect(screen.getByText('No run config has run "Gift cards".')).toBeTruthy()
    expect(screen.queryByTestId("metrics-stub")).toBeNull()
    expect(screen.queryByText(/shown because/)).toBeNull()
    expect(select("Y Axis")).toBeTruthy()
  })

  it("has no controls before anything is run, then starts on the defaults", async () => {
    const { component } = render_card({
      rows: [row("Refunds", [], { tags: ["core"] })],
      eval_scores: eval_scores({ scores: {} }),
    })
    expect(
      screen.getByText("Create and run evals to see a comparison chart."),
    ).toBeTruthy()
    expect(screen.queryByRole("listbox")).toBeNull()

    await component.$set({ rows: [core], eval_scores: eval_scores() })
    expect(chart().y).toBe("Avg Score, Evals Tagged core")
  })

  it("has a loading indicator until it has the evals", async () => {
    const { component } = render_card({ rows: [], loading: true })
    expect(screen.getByRole("status", { name: "Loading" })).toBeTruthy()
    expect(screen.queryByRole("listbox")).toBeNull()

    await component.$set({ rows: [core, orders], loading: false })
    expect(screen.queryByRole("status")).toBeNull()
    expect(chart().y).toBe("Avg Score, Evals Tagged core")
  })

  it("says what didn't load instead of a wrong chart, and can retry", async () => {
    const { component } = render_card({
      rows: [],
      load_error: { title: "Could not load the evals.", detail: "Broken" },
    })
    expect(screen.getByRole("alert").textContent).toContain(
      "Could not load the evals.",
    )
    expect(screen.queryByTestId("metrics-stub")).toBeNull()
    await fireEvent.click(retry_button())
    expect(on_retry).toHaveBeenCalledTimes(1)

    await component.$set({ rows: [core, orders], load_error: null })
    expect(chart().y).toBe("Avg Score, Evals Tagged core")
  })

  it.each([
    { name: "without any", y_axis: null },
    { name: "for a metric that's gone", y_axis: "tag:gone" },
  ])(
    "chooses the default $name when a retry has loaded every score",
    async ({ y_axis }) => {
      const failed = (ids: string[], loading: string[]) =>
        eval_scores({
          errors: Object.fromEntries(ids.map((id) => [id, "Broken"])),
          loading: Object.fromEntries(loading.map((id) => [id, true])),
        })
      const only_a = [row("Refunds", ["a"], { tags: ["core"] }), row("Orders", ["a"])] // prettier-ignore
      const { component } = render_card({
        rows: [],
        eval_scores: failed(["a", "b", "c"], ["a", "b", "c"]),
        load_error: { title: "Could not load the scores.", detail: "Broken" },
        y_axis,
      })
      expect(screen.getByRole("status", { name: "Loading" })).toBeTruthy()

      await component.$set({
        rows: only_a,
        eval_scores: failed(["b", "c"], ["b", "c"]),
        load_error: null,
      })
      expect(screen.getByRole("status", { name: "Loading" })).toBeTruthy()
      expect(screen.queryByTestId("metrics-stub")).toBeNull()

      await component.$set({
        rows: [core, orders],
        eval_scores: failed(["c"], []),
      })
      expect(chart().y).toBe("Avg Score, Evals Tagged core")
    },
  )

  describe("when only some scores fail to load", () => {
    const failed = (overrides = {}) =>
      eval_scores({ errors: { c: "Broken file" }, ...overrides })
    const without_c = {
      ...orders,
      cells: { a: orders.cells.a, b: orders.cells.b },
    }
    const text =
      "1 of 3 run configs isn't shown because its scores didn't load."

    it("says so, and keeps the chart in place while it loads them again", async () => {
      const { component } = render_card({
        rows: [without_c],
        eval_scores: failed(),
      })
      expect(screen.getByText(text)).toBeTruthy()
      await fireEvent.click(retry_button())
      expect(on_retry).toHaveBeenCalledTimes(1)

      await component.$set({ eval_scores: failed({ loading: { c: true } }) })
      expect(retry_button().disabled).toBe(true)
      expect(chart().points).toBe("a,b")

      await component.$set({ rows: [orders], eval_scores: eval_scores() })
      expect(chart().points).toBe("a,b,c")
      expect(screen.queryByRole("button", { name: "Retry" })).toBeNull()
    })

    it("says so too when no run config has a point", async () => {
      render_card({ rows: [never_run, without_c], eval_scores: failed() })
      await pick("Y Axis", "Gift cards")
      expect(screen.getByText("No run configs to show.")).toBeTruthy()
      expect(screen.getByText(text)).toBeTruthy()
      expect(retry_button()).toBeTruthy()
    })
  })

  describe("focus after a Retry", () => {
    const load_error = { title: "Could not load the evals.", detail: "Broken" }
    async function retry_with(result: Record<string, unknown>) {
      const { component } = render_card({ load_error })
      on_retry.mockImplementation(async () => {
        await component.$set({ loading: true, load_error: null })
        await component.$set({ loading: false, ...result })
      })
      retry_button().focus()
      await fireEvent.click(retry_button())
    }

    it("goes to the Y axis when it worked", async () => {
      await retry_with({ load_error: null })
      await waitFor(() => expect(document.activeElement).toBe(select("Y Axis")))
    })

    it.each([
      { name: "shows where it is", scrolled_to: 0, preventScroll: false },
      {
        name: "doesn't move the page when the user has scrolled",
        scrolled_to: 50,
        preventScroll: true,
      },
    ])("$name", async ({ scrolled_to, preventScroll }) => {
      const focus = vi.spyOn(HTMLElement.prototype, "focus")
      vi.stubGlobal("scrollY", 0)
      on_retry.mockImplementation(async () => {
        vi.stubGlobal("scrollY", scrolled_to)
      })
      render_card({ load_error })
      await fireEvent.click(retry_button())
      await waitFor(() => expect(focus).toHaveBeenCalledWith({ preventScroll }))
    })

    it("stays where the user moved it", async () => {
      render_card({ load_error })
      const elsewhere = document.body.appendChild(
        document.createElement("button"),
      )
      let finish = () => {}
      on_retry.mockReturnValue(
        new Promise<void>((resolve) => (finish = resolve)),
      )
      await fireEvent.click(retry_button())
      elsewhere.focus()
      finish()
      await new Promise((resolve) => setTimeout(resolve))
      expect(document.activeElement).toBe(elsewhere)
      elsewhere.remove()
    })

    it("goes back to Retry when it failed again", async () => {
      await retry_with({ load_error })
      await waitFor(() => expect(document.activeElement).toBe(retry_button()))
    })
  })
})
