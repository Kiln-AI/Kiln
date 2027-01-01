// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest"
import {
  render,
  fireEvent,
  cleanup,
  waitFor,
  screen,
} from "@testing-library/svelte"
import type { ToolSetApiDescription } from "$lib/types"

const { page_store, mocks } = vi.hoisted(() => {
  const value = {
    params: { project_id: "proj1", task_id: "task1" },
    url: new URL("http://localhost/"),
  }
  return {
    page_store: {
      value,
      subscribe(run: (page: typeof value) => void) {
        run(value)
        return () => {}
      },
    },
    mocks: {
      goto: vi.fn(),
      delete_eval: vi.fn(),
      create_evaluator: vi.fn(),
      create_eval_config: vi.fn(),
      set_current_eval_config: vi.fn(),
    },
  }
})

vi.mock("svelte", async (importOriginal) =>
  (await import("$lib/test_support/browser_svelte")).browser_svelte(
    importOriginal,
  ),
)
vi.mock("$app/stores", async () => ({
  page: page_store,
  navigating: (await import("svelte/store")).readable(null),
}))
vi.mock("$app/navigation", () => ({
  goto: mocks.goto,
  beforeNavigate: vi.fn(),
}))
vi.mock("$lib/api_client", () => ({
  client: {
    GET: vi.fn().mockResolvedValue({ data: [] }),
    POST: vi.fn(),
    DELETE: mocks.delete_eval,
  },
}))
vi.mock("$lib/stores", async () => {
  const { writable } = await import("svelte/store")
  const tools: ToolSetApiDescription[] = [
    {
      type: "mcp",
      set_name: "Demo",
      tools: [
        {
          id: "mcp::remote::demo::search_docs",
          name: "search_docs",
          description: "Search the docs",
          function_name: "search_docs",
        },
      ],
    },
  ]
  return {
    load_task: vi.fn().mockResolvedValue({ id: "task1", name: "Task" }),
    available_tools: writable({ proj1: tools }),
    load_available_tools: vi.fn(),
  }
})
vi.mock("$lib/stores/evals_store", () => ({
  set_current_eval_config: mocks.set_current_eval_config,
}))
vi.mock("posthog-js", () => ({ default: { capture: vi.fn() } }))
vi.mock("$lib/api/v2_eval_api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("$lib/api/v2_eval_api")>()),
  createEvaluator: mocks.create_evaluator,
  createEvalConfig: mocks.create_eval_config,
  checkAddCodeTrust: vi.fn().mockResolvedValue({ trusted: true }),
  fetchTaskRuns: vi.fn().mockResolvedValue([]),
}))
vi.mock(
  "../../../../app_page.svelte",
  () => import("../__tests__/app_page_stub.svelte"),
)
vi.mock(
  "$lib/components/code_editor.svelte",
  () => import("$lib/components/eval_types/__tests__/code_editor_stub.svelte"),
)
vi.mock(
  "$lib/ui/dialog.svelte",
  () => import("$lib/components/eval_types/__tests__/dialog_stub.svelte"),
)
vi.mock(
  "$lib/ui/run_config_component/tools_selector.svelte",
  () => import("./__tests__/empty_stub.svelte"),
)

const SpecBuilderPage = (await import("./+page.svelte")).default

const type_in = (label: string, value: string) =>
  fireEvent.input(screen.getByLabelText(label), { target: { value } })

/** One setting for each judge type, and how it's saved. */
const JUDGES: [type: string, fill: () => Promise<unknown>, saved: object][] = [
  [
    "exact_match",
    () => type_in("Expected Value", "yes"),
    { expected_value: "yes" },
  ],
  [
    "contains",
    () => type_in("Expected Substring", "sorry"),
    { substring: "sorry" },
  ],
  [
    "pattern_match",
    () => type_in("Expected Pattern (Regex)", "^no"),
    { pattern: "^no" },
  ],
  [
    "set_check",
    async () => {
      const input = screen.getByPlaceholderText("Type a value and press Enter")
      await fireEvent.input(input, { target: { value: "red" } })
      await fireEvent.keyDown(input, { key: "Enter" })
    },
    { expected_set: ["red"] },
  ],
  [
    "tool_call_check",
    async () => {
      await fireEvent.click(screen.getByLabelText("Tool"))
      await fireEvent.mouseDown(await screen.findByText("search_docs"))
    },
    { expected_tools: [{ tool_name: "search_docs", expected_args: null }] },
  ],
  ["step_count_check", () => type_in("Minimum", "2"), { min_count: 2 }],
  [
    "code_eval",
    () =>
      fireEvent.input(screen.getByTestId("code-editor-textarea"), {
        target: { value: "def score(): return {}" },
      }),
    { code: "def score(): return {}" },
  ],
]

const refusal = { message: "Disk full" }

const FAILURES: [step: string, fail: () => void][] = [
  ["the eval", () => mocks.create_evaluator.mockRejectedValueOnce(refusal)],
  ["the judge", () => mocks.create_eval_config.mockRejectedValueOnce(refusal)],
  [
    "the default judge",
    () => mocks.set_current_eval_config.mockRejectedValueOnce(refusal),
  ],
  [
    "the judge, and then the clean-up,",
    () => {
      mocks.create_eval_config.mockRejectedValueOnce(refusal)
      mocks.delete_eval.mockResolvedValueOnce({ error: refusal })
    },
  ],
]

beforeEach(() => {
  // jsdom has none, and the open list of a select watches its size.
  vi.stubGlobal(
    "ResizeObserver",
    vi.fn(() => ({ observe: vi.fn(), disconnect: vi.fn() })),
  )
  mocks.create_evaluator.mockResolvedValue({ id: "eval1" })
  mocks.create_eval_config.mockResolvedValue({ id: "config1" })
  mocks.set_current_eval_config.mockResolvedValue({})
  mocks.delete_eval.mockResolvedValue({})
})

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
  vi.unstubAllGlobals()
})

describe.each(JUDGES)(
  "Create Eval with a %s judge",
  (type, fill_in_judge, saved) => {
    it.each(FAILURES)(
      "keeps the settings when %s can't be saved, and saves them on the next try",
      async (_, fail) => {
        page_store.value.url = new URL(
          `http://localhost/specs/proj1/task1/spec_builder?judge=${type}`,
        )
        render(SpecBuilderPage)
        await screen.findByLabelText("Eval Name")
        await type_in("Eval Name", "My Eval")
        await fill_in_judge()
        const save = () => screen.getByRole("button", { name: /Save Eval/ })

        fail()
        await fireEvent.click(save())
        await screen.findByText(/Disk full/)
        expect(mocks.goto).not.toHaveBeenCalled()

        mocks.create_eval_config.mockClear()
        await fireEvent.click(save())
        await waitFor(() => expect(mocks.goto).toHaveBeenCalledTimes(1))
        expect(mocks.create_evaluator.mock.lastCall?.[2]).toMatchObject({
          name: "My Eval",
        })
        expect(
          mocks.create_eval_config.mock.lastCall?.[3].properties,
        ).toMatchObject(saved)
      },
    )
  },
)
