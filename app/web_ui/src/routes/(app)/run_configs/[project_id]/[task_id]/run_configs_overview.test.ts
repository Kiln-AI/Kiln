// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/svelte"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import type { RunConfigEvalScoresSummary, TaskRunConfig } from "$lib/types"
import { eval_result } from "$lib/utils/compare/__tests__/comparison_fixtures"
import { make_agent_config } from "$lib/utils/lineage/__tests__/lineage_fixtures"
import {
  all_scores,
  BATCH_SCORES,
  demo_evals,
  demo_specs,
  EVALS,
  ONE_CONFIG_SCORES,
  scores_on,
  SPECS,
} from "./__tests__/overview_fixtures"

const { mock_get } = vi.hoisted(() => ({ mock_get: vi.fn() }))

// The evals load in onMount.
vi.mock("svelte", async (importOriginal) =>
  (await import("$lib/test_support/browser_svelte")).browser_svelte(
    importOriginal,
  ),
)
vi.mock("$lib/api_client", () => ({ client: { GET: mock_get } }))
vi.mock("$lib/components/compare/compare_metrics_chart.svelte", async () => ({
  default: (
    await import("$lib/components/compare/__tests__/metrics_chart_stub.svelte")
  ).default,
}))

const RunConfigsOverview = (await import("./run_configs_overview.svelte"))
  .default

type Scores = Record<string, RunConfigEvalScoresSummary>
type Shown = "loading" | "error" | "chart" | "banner" | "other"

const BROKEN = () => ({ error: { message: "Broken file" } })

let respond: Record<string, (run_config_id?: string) => unknown>

const requested = (path: string) =>
  mock_get.mock.calls.filter(([called]) => called === path)

/** Holds back the responses for `path`, until the function returned is called. */
function hold(path: string) {
  const respond_now = respond[path]
  let release: () => void = () => {}
  const released = new Promise<void>((resolve) => (release = resolve))
  respond[path] = (id) => released.then(() => respond_now(id))
  return release
}

const configs = (...ids: string[]): TaskRunConfig[] =>
  ids.map((id) => make_agent_config({ id, name: `Config ${id}` }))

function render_overview(run_configs: TaskRunConfig[] = configs("a", "b")) {
  return render(RunConfigsOverview, {
    props: {
      project_id: "proj1",
      task_id: "task1",
      run_configs,
      model_info: null,
      prompts: null,
      axes: { x_axis: null, y_axis: null, x_log: true, y_log: false },
    },
  })
}

/** Which of the overview's states is on screen. */
function shown(): Shown {
  if (screen.queryByText("Compare Your Run Configs")) return "banner"
  expect(screen.getByText("Compare Overview")).toBeTruthy()
  if (screen.queryByRole("status", { name: "Loading" })) return "loading"
  if (screen.queryByRole("alert")) return "error"
  return screen.queryByTestId("metrics-stub") ? "chart" : "other"
}
const wait_for = (state: Shown) => waitFor(() => expect(shown()).toBe(state))
let observer: MutationObserver | null = null
/** Every state on screen from now on, in order. */
function watch() {
  const states = [shown()]
  observer = new MutationObserver(() => {
    const state = shown()
    if (state !== states.at(-1)) states.push(state)
  })
  observer.observe(document.body, { childList: true, subtree: true })
  return states
}

const banner = () => screen.getByRole("link", { name: /Compare Your/ })
const retry = () =>
  fireEvent.click(screen.getByRole("button", { name: "Retry" }))
const points = () => screen.getByTestId("metrics-stub").dataset.points

/** The scores that the API has, by run config. */
function set_scores(scores: Scores) {
  respond[BATCH_SCORES] = () => ({ data: scores })
  respond[ONE_CONFIG_SCORES] = (id) => ({ data: scores[id!] })
}

afterEach(() => {
  observer?.disconnect()
  cleanup()
  vi.restoreAllMocks()
})

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {})
  respond = {
    [EVALS]: () => ({ data: { evals: demo_evals } }),
    [SPECS]: () => ({ data: demo_specs }),
  }
  set_scores({ a: all_scores(), b: all_scores() })
  mock_get.mockReset()
  mock_get.mockImplementation(async (path: string, options) =>
    respond[path](options.params.path.run_config_id),
  )
})

describe("RunConfigsOverview", () => {
  it.each([EVALS, SPECS, BATCH_SCORES])(
    "has the chart's card loading until it has %s",
    async (path) => {
      const release = hold(path)
      render_overview()
      const states = watch()
      await waitFor(() => expect(requested(path)).toHaveLength(1))
      await new Promise((resolve) => setTimeout(resolve))
      expect(shown()).toBe("loading")

      release()
      await wait_for("chart")
      expect(points()).toBe("a,b")
      expect(states).toEqual(["loading", "chart"])
    },
  )

  it("links the chart to Compare, with no run config selected", async () => {
    render_overview()
    const link = screen.getByRole("link", { name: "detailed comparison view" })
    expect(link.getAttribute("href")).toBe(
      "/specs/proj1/task1/compare?from=run_configs",
    )
  })

  describe("before two run configs have a score", () => {
    it("asks for an eval when the task has none", async () => {
      respond[EVALS] = () => ({ data: { evals: [] } })
      set_scores({ a: scores_on(), b: scores_on() })
      render_overview()
      await wait_for("banner")
      expect(
        screen.getByText(
          "Create an eval, and score at least two run configs with it to start comparing.",
        ),
      ).toBeTruthy()
      expect(banner().textContent).toContain("Create an Eval")
      expect(banner().getAttribute("href")).toBe(
        "/specs/proj1/task1/select_template",
      )
    })

    const half_run = {
      ...scores_on(),
      eval_results: [
        eval_result("tone", {
          eval_config_result: {
            ...eval_result("tone").eval_config_result!,
            percent_complete: 0.5,
          },
        }),
      ],
    }
    it.each<{ name: string; scores: Scores }>([
      { name: "there's no run config", scores: {} },
      { name: "they only have a cost", scores: { a: scores_on(), b: scores_on() } }, // prettier-ignore
      { name: "only one has run an eval", scores: { a: all_scores(), b: scores_on() } }, // prettier-ignore
      { name: "one eval is still running", scores: { a: all_scores(), b: half_run } }, // prettier-ignore
    ])("asks for scores when $name", async ({ scores }) => {
      set_scores(scores)
      render_overview(configs(...Object.keys(scores)))
      await wait_for("banner")
      expect(
        screen.getByText(
          "Score at least two run configs with an eval to start comparing.",
        ),
      ).toBeTruthy()
      expect(banner().textContent).toContain("Open Evals")
      expect(banner().getAttribute("href")).toBe("/specs/proj1/task1")
    })
  })

  it("has the chart for two run configs with a score on different evals", async () => {
    set_scores({ a: scores_on("tone"), b: scores_on("refunds") })
    render_overview()
    await wait_for("chart")
  })

  describe("when something doesn't load", () => {
    it.each([EVALS, SPECS])(
      "says so for %s, and loads it again on Retry",
      async (path) => {
        const { [path]: loaded } = respond
        respond[path] = BROKEN
        render_overview()
        await wait_for("error")
        expect(screen.getByText("Could not load the evals.")).toBeTruthy()
        expect(screen.getByText("Broken file")).toBeTruthy()

        respond[path] = loaded
        const states = watch()
        await retry()
        await wait_for("chart")
        expect(states).toEqual(["error", "loading", "chart"])
      },
    )

    it("ends with the banner when a Retry shows that there are too few scores", async () => {
      const { [EVALS]: loaded } = respond
      set_scores({ a: scores_on(), b: scores_on() })
      respond[EVALS] = BROKEN
      render_overview()
      await wait_for("error")
      respond[EVALS] = loaded
      await retry()
      await wait_for("banner")
    })

    /** Only these run configs' scores load. The request for all of them fails. */
    function only_load(scores: Scores) {
      respond[BATCH_SCORES] = BROKEN
      respond[ONE_CONFIG_SCORES] = (id) =>
        scores[id!] ? { data: scores[id!] } : BROKEN()
    }

    it("keeps the chart, with a Retry, when one run config's scores fail", async () => {
      only_load({ a: all_scores() })
      render_overview()
      await wait_for("chart")
      expect(points()).toBe("a")
      expect(
        screen.getByText(
          "1 of 2 run configs isn't shown because its scores didn't load.",
        ),
      ).toBeTruthy()

      only_load({ a: all_scores(), b: all_scores() })
      await retry()
      await waitFor(() => expect(points()).toBe("a,b"))
    })

    it.each<{ name: string; scores: Scores; after_retry: Shown }>([
      { name: "any", scores: {}, after_retry: "chart" },
      {
        name: "one, and the other has nothing to chart",
        scores: { a: { ...scores_on(), mean_usage: null } },
        after_retry: "banner",
      },
    ])(
      "says so when the scores don't load for $name",
      async ({ scores, after_retry }) => {
        only_load(scores)
        render_overview()
        await wait_for("error")
        expect(screen.getByText("Could not load the scores.")).toBeTruthy()

        set_scores({ a: all_scores(), b: all_scores() })
        await retry()
        await wait_for(after_retry)
      },
    )
  })

  it.each<{ state: Shown; b: RunConfigEvalScoresSummary }>([
    { state: "chart", b: all_scores() },
    { state: "banner", b: scores_on() },
  ])(
    "keeps the $state while a new run config's scores load",
    async ({ state, b }) => {
      set_scores({ a: all_scores(), b })
      const { component } = render_overview()
      await wait_for(state)

      const states = watch()
      set_scores({ c: all_scores() })
      const release = hold(ONE_CONFIG_SCORES)
      await component.$set({ run_configs: configs("a", "b", "c") })
      await waitFor(() => expect(requested(ONE_CONFIG_SCORES)).toHaveLength(1))
      expect(shown()).toBe(state)

      release()
      await wait_for("chart")
      await waitFor(() => expect(points()).toContain("c"))
      expect(states).not.toContain("loading")
      expect(requested(BATCH_SCORES)).toHaveLength(1)
    },
  )
})
