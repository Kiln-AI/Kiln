// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/svelte"
import { get, writable } from "svelte/store"

const { mock_capture, mock_get, mock_goto, mock_post, mock_uncache } =
  vi.hoisted(() => ({
    mock_capture: vi.fn(),
    mock_get: vi.fn(),
    mock_goto: vi.fn(),
    mock_post: vi.fn(),
    mock_uncache: vi.fn(),
  }))

const page = writable({ params: { project_id: "proj1" }, url: new URL("a:b") })

// The page loads its data from onMount.
vi.mock("svelte", async (importOriginal) =>
  (await import("$lib/test_support/browser_svelte")).browser_svelte(
    importOriginal,
  ),
)
vi.mock("$app/stores", () => ({
  page: { subscribe: (fn: never) => page.subscribe(fn) },
}))
vi.mock("$app/navigation", () => ({
  goto: mock_goto,
  beforeNavigate: vi.fn(),
}))
vi.mock("$lib/agent", () => ({ agentInfo: { set: vi.fn() } }))
vi.mock("$lib/stores", () => ({
  ui_state: writable({ current_task_id: "task1" }),
  uncache_available_tools: mock_uncache,
}))
vi.mock("$lib/api_client", () => ({
  client: { GET: mock_get, POST: mock_post },
}))
vi.mock("posthog-js", () => ({ default: { capture: mock_capture } }))
vi.mock(
  "$lib/ui/run_config_component/saved_run_configs_dropdown.svelte",
  async () => ({
    default: (
      await import("./__tests__/saved_run_configs_dropdown_stub.svelte")
    ).default,
  }),
)
vi.mock(
  "$lib/ui/run_config_component/create_new_run_config_dialog.svelte",
  async () => ({
    default: (
      await import(
        "$lib/ui/run_config_component/__tests__/create_new_run_config_dialog_stub.svelte"
      )
    ).default,
  }),
)

const Page = (await import("./+page.svelte")).default

const PREFILLED =
  "?name=reply_checker&description=Checks+replies.&task_id=task2&run_config_id=rc_9"

async function open_page(query = "") {
  page.set({
    ...get(page),
    url: new URL(`http://localhost/sub_agents/proj1/add${query}`),
  })
  render(Page)
  await vi.waitFor(() => expect(mock_get).toHaveBeenCalled())
}

const name_field = () => screen.getByLabelText<HTMLInputElement>("Name")
const when_to_use_it_field = () =>
  screen.getByLabelText<HTMLTextAreaElement>("When to Use It")
const submit_button = () =>
  screen.getByRole("button", { name: /^Add Sub-Agent/ })
const submit = () => fireEvent.click(submit_button())

function expect_added_once() {
  expect(mock_goto.mock.calls).toEqual([["/sub_agents/proj1"]])
  expect(mock_uncache.mock.calls).toEqual([["proj1"]])
  expect(mock_capture.mock.calls).toEqual([
    ["added_kiln_task_tool", { created_run_config_in_page: false }],
  ])
}

function expect_nothing_added() {
  expect(mock_goto).not.toHaveBeenCalled()
  expect(mock_uncache).not.toHaveBeenCalled()
  expect(mock_capture).not.toHaveBeenCalled()
}

describe("Add Sub-Agent +page.svelte", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "ResizeObserver",
      vi.fn(() => ({ observe() {}, unobserve() {}, disconnect() {} })),
    )
    mock_get.mockResolvedValue({
      data: [{ id: "task2", name: "Refund Check" }],
    })
    mock_post.mockResolvedValue({ data: {} })
  })

  afterEach(() => {
    cleanup()
    mock_capture.mockReset()
    mock_get.mockReset()
    mock_goto.mockReset()
    mock_post.mockReset()
    mock_uncache.mockReset()
    vi.unstubAllGlobals()
  })

  it("is under Run Configs and Sub-Agents", async () => {
    await open_page()
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(
      "Add Sub-Agent",
    )
    const breadcrumbs = document.querySelectorAll(".breadcrumbs a")
    expect(
      [...breadcrumbs].map((a) => [a.textContent, a.getAttribute("href")]),
    ).toEqual([
      ["Run Configs", "/run_configs/proj1/task1"],
      ["Sub-Agents", "/sub_agents/proj1"],
    ])
  })

  it("asks for a task first, and has a submit button once there is one", async () => {
    await open_page()
    // Without the app's CSS, only the class tells.
    const has_submit = () => !submit_button().classList.contains("hidden")
    const task_field = screen.getByRole("listbox", { name: "Task" })
    expect(task_field.textContent).toContain("Select a task")
    expect(has_submit()).toBe(false)

    // Off until the tasks load.
    await vi.waitFor(() => expect(task_field.tabIndex).toBe(0))
    await fireEvent.click(task_field)
    await fireEvent.mouseDown(
      await screen.findByRole("option", { name: /Refund Check/ }),
    )
    await vi.waitFor(() => expect(has_submit()).toBe(true))
    expect(name_field().value).toBe("refund_check")
    expect(
      screen.getByRole("button", { name: "Run Config" }).textContent?.trim(),
    ).toBe("Select a run config")
  })

  it("adds the sub-agent that a clone link fills in, and opens the list", async () => {
    await open_page(PREFILLED)
    await vi.waitFor(() => expect(name_field().value).toBe("reply_checker"))
    expect(when_to_use_it_field().value).toBe("Checks replies.")

    await submit()
    await vi.waitFor(() => expect(mock_post).toHaveBeenCalledOnce())
    expect(mock_post.mock.calls[0]).toEqual([
      "/api/projects/{project_id}/kiln_task_tool",
      {
        params: { path: { project_id: "proj1" } },
        body: {
          name: "reply_checker",
          description: "Checks replies.",
          task_id: "task2",
          run_config_id: "rc_9",
          is_archived: false,
        },
      },
    ])
    await vi.waitFor(expect_added_once)
  })

  it.each([
    {
      failure: "the server refuses it",
      fail_once: () =>
        mock_post.mockResolvedValueOnce({ error: { message: "Disk full" } }),
    },
    {
      failure: "the server can't be reached",
      fail_once: () => mock_post.mockRejectedValueOnce(new Error("Disk full")),
    },
  ])(
    "says why and keeps the form filled in when $failure, and can try again",
    async ({ fail_once }) => {
      fail_once()
      await open_page(PREFILLED)
      await vi.waitFor(() => expect(name_field().value).toBe("reply_checker"))
      await fireEvent.input(when_to_use_it_field(), {
        target: { value: "Checks replies and their tone." },
      })

      await submit()
      expect(await screen.findByText(/Disk full/)).toBeTruthy()
      expect_nothing_added()
      expect(name_field().value).toBe("reply_checker")
      expect(when_to_use_it_field().value).toBe(
        "Checks replies and their tone.",
      )
      expect(
        screen.getByRole("button", { name: "Run Config" }).textContent,
      ).toContain("rc_9")

      await submit()
      await vi.waitFor(expect_added_once)
      expect(mock_post).toHaveBeenCalledTimes(2)
      expect(mock_post.mock.calls[1]).toEqual(mock_post.mock.calls[0])
      expect(screen.queryByText(/Disk full/)).toBeNull()
    },
  )

  it("takes as long a description as the server does, and no longer", async () => {
    await open_page(PREFILLED)
    await vi.waitFor(() => expect(name_field().value).toBe("reply_checker"))

    await fireEvent.input(when_to_use_it_field(), {
      target: { value: "a".repeat(129) },
    })
    await submit()
    expect(
      await screen.findByText(
        '"When to Use It" is too long. Max length is 128 characters.',
      ),
    ).toBeTruthy()
    expect(mock_post).not.toHaveBeenCalled()

    await fireEvent.input(when_to_use_it_field(), {
      target: { value: "a".repeat(128) },
    })
    await submit()
    await vi.waitFor(expect_added_once)
    expect(mock_post.mock.calls[0][1].body.description).toBe("a".repeat(128))
  })

  it("doesn't add one without a description of when to use it", async () => {
    await open_page("?task_id=task2&run_config_id=rc_9")
    // The name starts as the task's.
    await vi.waitFor(() => expect(name_field().value).toBe("refund_check"))

    await submit()
    await vi.waitFor(() =>
      expect(when_to_use_it_field().classList.contains("textarea-error")).toBe(
        true,
      ),
    )
    expect(screen.getByText("Please describe when to use it.")).toBeTruthy()
    expect(mock_post).not.toHaveBeenCalled()
  })
})
