// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest"
import {
  render,
  cleanup,
  fireEvent,
  screen,
  within,
} from "@testing-library/svelte"
import { tick } from "svelte"

// ---------------------------------------------------------------------------
// Module-level mocks — must come before the dynamic page import
// ---------------------------------------------------------------------------

const {
  mockPage,
  mockClientGET,
  mockClientPOST,
  mockClientPATCH,
  setEvalsResponse,
  setSpecsResponse,
  setTaskResponse,
  failCopilotVerify,
  holdDraftCheck,
  isDraftHeld,
  setDraftResumable,
  isDraftResumable,
} = vi.hoisted(() => {
  type PageValue = {
    params: Record<string, string>
    url: URL
  }
  const pageValue: PageValue = {
    params: { project_id: "proj1", task_id: "task1" },
    url: new URL("http://localhost/specs/proj1/task1"),
  }
  const mockPage = {
    subscribe(fn: (value: PageValue) => void) {
      fn(pageValue)
      return () => {}
    },
  }

  const default_evals_response = {
    evals: [
      {
        id: "eval1",
        name: "Test Eval",
        created_at: "2024-01-01T00:00:00Z",
        output_scores: [],
      },
    ],
    load_error_count: 0,
  }
  let evals_response: Record<string, unknown> = default_evals_response
  const setEvalsResponse = (v: Record<string, unknown> | null) => {
    evals_response = v ?? default_evals_response
  }

  let specs_response: Record<string, unknown>[] = []
  const setSpecsResponse = (v: Record<string, unknown>[]) => {
    specs_response = v
  }

  let task_response: Record<string, unknown> | null = null
  const setTaskResponse = (v: Record<string, unknown> | null) => {
    task_response = v
  }

  // Makes the studio server's copilot check reject, the way an unreachable
  // local server does — nothing on the page should notice.
  let copilot_verify_fails = false
  const failCopilotVerify = (fails: boolean) => {
    copilot_verify_fails = fails
  }

  const mockClientGET = vi.fn().mockImplementation((path: string) => {
    if (path.endsWith("/evals")) {
      return Promise.resolve({ data: evals_response, error: null })
    }
    if (path.endsWith("/specs")) {
      return Promise.resolve({ data: specs_response, error: null })
    }
    if (path === "/api/providers/models") {
      return Promise.resolve({ data: { models: {} }, error: null })
    }
    if (path.endsWith("/tasks/{task_id}")) {
      return Promise.resolve({ data: task_response, error: null })
    }
    if (path.endsWith("/eval_configs")) {
      return Promise.resolve({ data: [{ id: "judge" }], error: null })
    }
    if (path.endsWith("/run_configs")) {
      const run_config_properties = { type: "mcp", tool_reference: {} }
      const run_config = { id: "rc", name: "v1", run_config_properties }
      return Promise.resolve({ data: [run_config], error: null })
    }
    if (copilot_verify_fails && path.includes("verify_kiln_copilot_api_key")) {
      return Promise.reject(new Error("studio server unreachable"))
    }
    return Promise.resolve({ data: null, error: null })
  })

  const mockClientPOST = vi.fn()
  const mockClientPATCH = vi.fn()

  // Keeps the IndexedDB draft peek pending forever, which is what a real
  // browser does when open() fires `blocked` — index_db_store resolves on
  // success and error but not on that, so the promise never settles.
  let draft_held = false
  const holdDraftCheck = (held: boolean) => {
    draft_held = held
  }
  const isDraftHeld = () => draft_held

  // A stored draft with authoring work in it, which is what makes the create
  // button offer to continue it rather than start a new eval.
  let draft_resumable = false
  const setDraftResumable = (resumable: boolean) => {
    draft_resumable = resumable
  }
  const isDraftResumable = () => draft_resumable

  return {
    mockPage,
    mockClientGET,
    mockClientPOST,
    mockClientPATCH,
    setEvalsResponse,
    setSpecsResponse,
    setTaskResponse,
    failCopilotVerify,
    holdDraftCheck,
    isDraftHeld,
    setDraftResumable,
    isDraftResumable,
  }
})

// jsdom has no IndexedDB, so the real store takes its non-browser branch and
// hands back an already-resolved promise — the async path a real browser takes
// is never exercised. This mock restores it, and can hold it open.
vi.mock("$lib/stores/index_db_store", async () => {
  const { writable } = await import("svelte/store")
  return {
    indexedDBStore: <T>(_key: string, initial: T) => ({
      store: writable(
        isDraftResumable()
          ? ({ ...initial, description: "a draft in progress" } as T)
          : initial,
      ),
      initialized: isDraftHeld()
        ? new Promise<void>(() => {})
        : Promise.resolve(),
      persist: () => Promise.resolve(),
    }),
  }
})

// Svelte 4 async onMount callbacks do not execute in jsdom/vitest, and the page keeps
// its loading state until the onMount copilot check settles. Run the callback inline.
vi.mock("svelte", async (importOriginal) => {
  const actual = await importOriginal<typeof import("svelte")>()
  return {
    ...actual,
    // @testing-library/svelte probes this Svelte 5 only export to pick a mount strategy.
    mount: undefined,
    onMount: (fn: () => unknown) => void fn(),
  }
})

vi.mock("$app/stores", () => ({
  page: mockPage,
}))

vi.mock("$env/dynamic/public", () => ({ env: {} }))

vi.mock("$app/navigation", () => ({
  beforeNavigate: vi.fn(),
  goto: vi.fn(),
  replaceState: vi.fn(),
}))

vi.mock("$lib/api_client", () => ({
  client: {
    GET: mockClientGET,
    POST: mockClientPOST,
    PATCH: mockClientPATCH,
  },
}))

vi.mock("$lib/agent", () => ({
  agentInfo: { set: vi.fn() },
}))

vi.mock("posthog-js", () => ({
  default: { capture: vi.fn() },
}))

vi.mock("../../../app_page.svelte", async () => {
  const Stub = await import("./__tests__/app_page_stub.svelte")
  return { default: Stub.default }
})

// Dynamic import after all mocks
const SpecsPage = (await import("./+page.svelte")).default

const EXPECTED_TOOLTIP =
  "You may need to update Kiln. Some evals could not be opened by this version of Kiln."

// Mirrors the page's own bound on the draft peek. Kept in step by the test
// below, which fails if the page waits any longer than this.
const DRAFT_CHECK_TIMEOUT_MS = 2000

async function render_page() {
  const result = render(SpecsPage)
  // The page has three independent loaders (specs, evals, the draft peek) and only
  // renders its body once all three settle.
  await settle()
  return result
}

async function settle() {
  for (let i = 0; i < 5; i++) {
    await new Promise((r) => setTimeout(r, 0))
    await tick()
  }
}

// The create button is LABELLED from loaders that settle at different times
// ("Create Eval" vs "Continue Eval Draft"), so a button painted before they
// all land rewrites itself a few ms later — a flash on every page load. The
// button is held with the body instead: one spinner, then both together.
describe("specs page — the create button waits for the body", () => {
  afterEach(() => {
    cleanup()
    holdDraftCheck(false)
    setDraftResumable(false)
    setEvalsResponse(null)
  })

  function app_page(container: HTMLElement) {
    return container.querySelector("[data-testid='app-page-stub']")!
  }

  it("renders no action button while any loader is still outstanding", async () => {
    // Specs and evals land; the draft peek does not, and its answer is what
    // the button is called. The evals list is non-empty, so the button would
    // render on its own were it gated only on there being something to show.
    holdDraftCheck(true)
    const { container } = await render_page()

    expect(app_page(container).getAttribute("data-action-button-count")).toBe(
      "0",
    )
    // And the body is still the spinner, so nothing has arrived early.
    expect(container.querySelector(".loading-spinner")).not.toBeNull()
  })

  it("renders the button once everything has landed, labelled and ready", async () => {
    const { container } = await render_page()

    expect(app_page(container).getAttribute("data-action-button-count")).toBe(
      "1",
    )
    expect(app_page(container).getAttribute("data-action-button-labels")).toBe(
      "Create Eval",
    )
    expect(container.querySelector(".loading-spinner")).toBeNull()
  })

  it("offers the stored draft, knowing nothing about any connection", async () => {
    setDraftResumable(true)
    const { container } = await render_page()

    expect(app_page(container).getAttribute("data-action-button-labels")).toBe(
      "Continue Eval Draft",
    )
  })

  // The draft peek is the one loader with no network timeout behind it, and
  // IndexedDB can hang outright rather than fail. Holding the page on it would
  // trade a mislabelled button for a screen that never arrives, so the peek is
  // bounded and gives up.
  it("gives up on a draft peek that never settles instead of holding the page", async () => {
    holdDraftCheck(true)
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      const { container } = render(SpecsPage)

      // The API loaders land; the peek does not, so the page is still waiting.
      await vi.advanceTimersByTimeAsync(50)
      expect(container.querySelector(".loading-spinner")).not.toBeNull()

      // Past its deadline the peek is abandoned, and the page arrives with the
      // default label — the honest answer when no draft could be read.
      await vi.advanceTimersByTimeAsync(DRAFT_CHECK_TIMEOUT_MS)
      await tick()
      expect(container.querySelector(".loading-spinner")).toBeNull()
      expect(
        app_page(container).getAttribute("data-action-button-labels"),
      ).toBe("Create Eval")
    } finally {
      vi.useRealTimers()
    }
  })
})

describe("specs page — eval load error line", () => {
  afterEach(() => {
    cleanup()
    setEvalsResponse(null)
  })

  it("renders the plural error line and tooltip when several evals fail to load", async () => {
    setEvalsResponse({
      evals: [{ id: "eval1", name: "Test Eval", output_scores: [] }],
      load_error_count: 2,
    })

    const { container } = await render_page()

    const error_line = container.querySelector(".text-error")
    expect(error_line).not.toBeNull()
    expect(error_line?.textContent).toContain("2 evals failed to load")
    expect(error_line?.textContent).toContain(EXPECTED_TOOLTIP)
    expect(container.querySelector("[role='tooltip']")?.textContent).toContain(
      EXPECTED_TOOLTIP,
    )
  })

  it("renders the singular error line when exactly one eval fails to load", async () => {
    setEvalsResponse({
      evals: [{ id: "eval1", name: "Test Eval", output_scores: [] }],
      load_error_count: 1,
    })

    const { container } = await render_page()

    expect(container.textContent).toContain("1 eval failed to load")
    expect(container.textContent).not.toContain("1 evals failed to load")
    expect(container.textContent).toContain(EXPECTED_TOOLTIP)
  })

  it("renders nothing when no evals fail to load", async () => {
    setEvalsResponse({
      evals: [{ id: "eval1", name: "Test Eval", output_scores: [] }],
      load_error_count: 0,
    })

    const { container } = await render_page()

    expect(container.textContent).not.toContain("failed to load")
    expect(container.textContent).not.toContain(EXPECTED_TOOLTIP)
    expect(container.querySelector(".text-error")).toBeNull()
  })
})

// The evals do not need Copilot to load, and nothing on this page asks
// whether it is connected: a copilot route that fails or times out must not
// touch the list.
describe("specs page — a failing copilot check", () => {
  afterEach(() => {
    cleanup()
    failCopilotVerify(false)
  })

  it("leaves the evals list on screen", async () => {
    failCopilotVerify(true)
    const { container } = await render_page()

    expect(container.querySelector("table")).not.toBeNull()
    expect(container.textContent).toContain("Test Eval")
    expect(container.querySelector(".text-error")).toBeNull()
    expect(container.querySelector(".loading-spinner")).toBeNull()
  })
})

describe("specs page — eval tags", () => {
  function eval_with_tags(id: string, name: string, tags: string[]) {
    return { id, name, tags, status: "active", priority: 1, output_scores: [] }
  }

  // Its tags are stale: they were edited on the eval since.
  function spec_of(eval_id: string, name: string) {
    return {
      id: `spec_of_${eval_id}`,
      name,
      eval_id,
      tags: ["from_spec"],
      status: "active",
      priority: 1,
      properties: { spec_type: "desired_behaviour" },
    }
  }

  const refunds = eval_with_tags("refunds", "Refund policy", ["core", "money"])
  const tone = eval_with_tags("tone", "Polite tone", ["core"])
  const no_spec = eval_with_tags("no_spec", "Order tools", ["core", "tools"])

  beforeEach(() => {
    HTMLDialogElement.prototype.showModal = function () {
      this.open = true
    }
    HTMLDialogElement.prototype.close = function () {
      this.open = false
    }
    setSpecsResponse([
      spec_of("refunds", "Refund policy"),
      spec_of("tone", "Polite tone"),
    ])
    setEvalsResponse({ evals: [refunds, tone, no_spec], load_error_count: 0 })
    mockClientPOST.mockReset()
    mockClientPOST.mockResolvedValue({ data: { success: true } })
    mockClientPATCH.mockReset()
    mockClientGET.mockClear()
  })

  afterEach(() => {
    cleanup()
    setSpecsResponse([])
    setEvalsResponse(null)
  })

  function row_of(container: HTMLElement, name: string): HTMLElement {
    return within(container.querySelector("table")!)
      .getByText(name)
      .closest("tr")!
  }

  function text_of(element: HTMLElement): string {
    return (element.textContent ?? "").replace(/\s+/g, " ").trim()
  }

  function open_dialog(container: HTMLElement) {
    return within(container.querySelector("dialog[open]") as HTMLElement)
  }

  function requests_to(path_end: string): number {
    return mockClientGET.mock.calls.filter(([path]) => path.endsWith(path_end))
      .length
  }

  async function select(container: HTMLElement, ...names: string[]) {
    await fireEvent.click(within(container).getByText("Select"))
    for (const name of names) {
      await fireEvent.click(row_of(container, name))
    }
  }

  async function add_tag_to_selected(container: HTMLElement, tag: string) {
    await fireEvent.click(
      within(container.querySelector("ul.menu") as HTMLElement).getByText(
        "Add Tags",
      ),
    )
    const dialog = open_dialog(container)
    const input = dialog.getByPlaceholderText("Add a tag")
    await fireEvent.input(input, { target: { value: tag } })
    await fireEvent.keyUp(input, { key: "Enter" })
    await fireEvent.click(dialog.getByRole("button", { name: "Add Tags" }))
    await settle()
  }

  it("shows the eval's tags on every row, with or without a spec", async () => {
    const { container } = await render_page()

    expect(text_of(row_of(container, "Refund policy"))).toContain(
      "core +1 more",
    )
    expect(text_of(row_of(container, "Order tools"))).toContain("core +1 more")
    expect(container.querySelector("table")?.textContent).not.toContain(
      "from_spec",
    )

    await fireEvent.click(
      within(row_of(container, "Order tools")).getByRole("button", {
        name: /core/,
      }),
    )
    const dialog = open_dialog(container)
    expect(dialog.getByText("core")).toBeTruthy()
    expect(dialog.getByText("tools")).toBeTruthy()
  })

  it("doesn't let an eval without a spec be selected", async () => {
    const { container } = await render_page()
    await select(container, "Order tools", "Polite tone")

    expect(container.textContent).toContain("1 selected")
    expect(row_of(container, "Order tools").querySelector("input")).toBeNull()
  })

  it("adds tags to the selected evals in one request, then reloads them", async () => {
    const { container } = await render_page()
    await select(container, "Refund policy", "Polite tone")
    const loads_before = requests_to("/evals")
    setEvalsResponse({
      evals: [refunds, { ...tone, tags: ["core", "daily"] }, no_spec],
      load_error_count: 0,
    })

    await add_tag_to_selected(container, "daily")

    expect(mockClientPOST.mock.calls).toEqual([
      [
        "/api/projects/{project_id}/tasks/{task_id}/evals/edit_tags",
        {
          params: { path: { project_id: "proj1", task_id: "task1" } },
          body: {
            eval_ids: ["refunds", "tone"],
            add_tags: ["daily"],
            remove_tags: [],
          },
        },
      ],
    ])
    expect(mockClientPATCH).not.toHaveBeenCalled()
    expect(requests_to("/evals")).toBe(loads_before + 1)
    expect(text_of(row_of(container, "Polite tone"))).toContain("core +1 more")
    expect(container.querySelector("dialog[open]")).toBeNull()
    expect(container.textContent).not.toContain("Cancel Selection")
  })

  it("offers the evals' tags to remove, and removes them in one request", async () => {
    const { container } = await render_page()
    await select(container, "Refund policy", "Polite tone")
    await fireEvent.click(
      within(container.querySelector("ul.menu") as HTMLElement).getByText(
        "Remove Tags",
      ),
    )
    const dialog = open_dialog(container)
    expect(dialog.getByText("money (1)")).toBeTruthy()
    expect(dialog.queryByText(/from_spec/)).toBeNull()

    await fireEvent.click(dialog.getByText("core (2)"))
    await fireEvent.click(dialog.getByRole("button", { name: "Remove Tags" }))
    await settle()

    expect(mockClientPOST).toHaveBeenCalledTimes(1)
    expect(mockClientPOST.mock.calls[0][1].body).toEqual({
      eval_ids: ["refunds", "tone"],
      add_tags: [],
      remove_tags: ["core"],
    })
  })

  it("keeps the selection and shows what was saved when some evals aren't found", async () => {
    mockClientPOST.mockResolvedValue({
      error: { message: "Evals not found. IDs: refunds." },
    })
    const { container } = await render_page()
    await select(container, "Refund policy", "Polite tone")
    setEvalsResponse({
      evals: [refunds, { ...tone, tags: ["core", "daily"] }, no_spec],
      load_error_count: 0,
    })

    await add_tag_to_selected(container, "daily")

    expect(open_dialog(container).getByText(/Evals not found/)).toBeTruthy()
    expect(container.textContent).toContain("2 selected")
    expect(text_of(row_of(container, "Polite tone"))).toContain("core +1 more")
  })

  describe("Run Evals", () => {
    const run_evals = () =>
      screen.getByText("Run Evals", { selector: ".btn-mid" })

    function listed(container: HTMLElement): (string | undefined)[] {
      return [
        ...container.querySelectorAll('dialog[open] ul[aria-label="Evals"] li'),
      ].map((row) => row.querySelector("span")?.textContent?.trim())
    }

    beforeEach(() => {
      setTaskResponse({ id: "task1", default_run_config_id: "rc" })
    })

    it("starts with every row of the table", async () => {
      const { container } = await render_page()
      await fireEvent.click(run_evals())
      await settle()
      expect(listed(container)).toEqual([
        "Refund policy",
        "Polite tone",
        "Order tools",
      ])
    })

    it("starts with the selected rows, and ends the selection once they run", async () => {
      const { container } = await render_page()
      await select(container, "Polite tone")
      await fireEvent.click(run_evals())
      await settle()
      expect(listed(container)).toEqual(["Polite tone"])
      expect(container.textContent).toContain("1 selected")

      mockClientPOST.mockResolvedValue({
        data: { items: [{ eval_id: "tone", job_id: "j" }] },
      })
      await fireEvent.click(
        open_dialog(container).getByRole("button", { name: "Run Eval" }),
      )
      await settle()
      expect(container.querySelector("dialog[open]")).toBeNull()
      expect(container.textContent).not.toContain("1 selected")
    })
  })

  it("changes nothing when a selected row's eval didn't load", async () => {
    setEvalsResponse({ evals: [tone, no_spec], load_error_count: 1 })
    const { container } = await render_page()
    expect(text_of(row_of(container, "Refund policy"))).toContain("from_spec")
    await select(container, "Refund policy", "Polite tone")

    await add_tag_to_selected(container, "daily")

    expect(mockClientPOST).not.toHaveBeenCalled()
    expect(
      open_dialog(container).getByText(/couldn't be loaded: Refund policy\./),
    ).toBeTruthy()
  })
})
