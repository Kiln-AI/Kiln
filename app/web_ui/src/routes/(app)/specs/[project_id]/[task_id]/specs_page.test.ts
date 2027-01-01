// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from "vitest"
import { render, cleanup, fireEvent, waitFor } from "@testing-library/svelte"
import { tick } from "svelte"
import { get } from "svelte/store"
import { alert_dialog } from "$lib/stores/alert_dialog_store"

// ---------------------------------------------------------------------------
// Module-level mocks — must come before the dynamic page import
// ---------------------------------------------------------------------------

const {
  mockPage,
  mockClientGET,
  mockClientPATCH,
  setEvalsResponse,
  setSpecsResponse,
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
    if (copilot_verify_fails && path.includes("verify_kiln_copilot_api_key")) {
      return Promise.reject(new Error("studio server unreachable"))
    }
    return Promise.resolve({ data: null, error: null })
  })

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
    mockClientPATCH: vi.fn(),
    setEvalsResponse,
    setSpecsResponse,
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

vi.mock("$app/navigation", () => ({
  goto: vi.fn(),
  replaceState: (url: URL) => window.history.replaceState({}, "", url),
}))

vi.mock("$lib/api_client", () => ({
  client: {
    GET: mockClientGET,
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
  // renders its body once all three settle, so flush a few macrotask turns.
  for (let i = 0; i < 5; i++) {
    await new Promise((r) => setTimeout(r, 0))
    await tick()
  }
  return result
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

describe("specs page — the Compare banner", () => {
  afterEach(cleanup)

  it("opens Run Configs, which has the chart that the banner draws", async () => {
    const { getByRole } = await render_page()

    const banner = getByRole("link", { name: /Compare Run Configs/ })
    expect(banner.getAttribute("href")).toBe("/run_configs/proj1/task1")
    expect(banner.textContent).toContain(
      "Compare Models, Prompts, Tools, and Fine-Tunes",
    )
  })
})

describe("specs page — a tag filter", () => {
  const spec_named = (name: string, tags: string[]) => ({
    id: `spec_${name}`,
    name,
    tags,
    properties: { spec_type: "issue" },
    priority: 1,
    status: "active",
    created_at: "2024-01-01T00:00:00Z",
  })

  async function open_evals(query: string, specs: Record<string, unknown>[]) {
    window.history.replaceState({}, "", `/specs/proj1/task1${query}`)
    setSpecsResponse(specs)
    setEvalsResponse({ evals: [], load_error_count: 0 })
    return await render_page()
  }
  const names_shown = (container: HTMLElement) =>
    [...container.querySelectorAll("tbody tr")].map((row) =>
      row.children[0].textContent?.trim(),
    )

  afterEach(() => {
    cleanup()
    setSpecsResponse([])
    setEvalsResponse(null)
    window.history.replaceState({}, "", "/")
  })

  it("says that nothing matches, and clears the filter", async () => {
    const { container, queryByText, getByRole, queryByRole } = await open_evals(
      "?tags=refunds&tags=tone",
      [spec_named("Refunds", ["refunds"]), spec_named("Tone", ["tone"])],
    )
    expect(queryByText("Nothing matches this filter.")).toBeTruthy()
    expect(queryByRole("table")).toBeNull()
    const filter_button = () => getByRole("button", { name: /^filter/ })
    expect(filter_button().textContent?.trim()).toBe("2")
    expect(queryByRole("button", { name: "Select" })).toBeNull()

    await fireEvent.click(getByRole("button", { name: "Clear Filter" }))
    expect(queryByText("Nothing matches this filter.")).toBeNull()
    expect(names_shown(container).sort()).toEqual(["Refunds", "Tone"])
    expect(filter_button().textContent?.trim()).toBe("")
    expect(window.location.search).toBe("")

    await fireEvent.click(getByRole("button", { name: "Select" }))
    expect(queryByText("0 selected")).toBeTruthy()
  })

  it("shows just the table when something matches", async () => {
    const { container, queryByText } = await open_evals("?tags=tone", [
      spec_named("Refunds", ["refunds"]),
      spec_named("Tone", ["tone"]),
    ])
    expect(names_shown(container)).toEqual(["Tone"])
    expect(queryByText("Nothing matches this filter.")).toBeNull()
    expect(queryByText("Clear Filter")).toBeNull()
  })

  it("keeps the empty state of a task without evals", async () => {
    const { queryByText } = await open_evals("?tags=tone", [])
    expect(queryByText("Evals Ensure AI Quality")).toBeTruthy()
    expect(queryByText("Nothing matches this filter.")).toBeNull()
  })
})

describe("specs page — a change that the server refuses", () => {
  afterEach(cleanup)

  it.each([
    {
      field: "Priority",
      option: "P3",
      before: "P1",
      body: { priority: 3 },
      title: "Failed to Change Priority",
    },
    {
      field: "Status",
      option: "Future",
      before: "Active",
      body: { status: "future" },
      title: "Failed to Change Status",
    },
  ])(
    "keeps the list and the eval's own $field, and says why in a dialog",
    async ({ field, option, before, body, title }) => {
      mockClientPATCH.mockResolvedValue({ error: { message: "Disk full" } })
      const { getByRole, queryByText } = await render_page()
      const shown = () => getByRole("button", { name: field }).textContent
      expect(shown()).toContain(before)

      await fireEvent.click(getByRole("button", { name: field }))
      await fireEvent.click(getByRole("button", { name: option }))
      await waitFor(() =>
        expect(get(alert_dialog.current)).toMatchObject({
          title,
          message: "Disk full",
        }),
      )
      await waitFor(() => expect(shown()).toContain(before))
      expect(mockClientPATCH.mock.lastCall?.[1].body).toEqual(body)
      expect(queryByText("Test Eval")).toBeTruthy()
    },
  )
})
