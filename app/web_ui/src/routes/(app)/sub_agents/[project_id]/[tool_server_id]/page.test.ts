// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/svelte"
import { readable, writable } from "svelte/store"

const { mock_get, mock_goto, mock_patch } = vi.hoisted(() => ({
  mock_get: vi.fn(),
  mock_goto: vi.fn(),
  mock_patch: vi.fn(),
}))

const page_params = (tool_server_id: string) => ({
  params: { project_id: "proj1", tool_server_id },
  url: new URL(`http://localhost/sub_agents/proj1/${tool_server_id}`),
})
const page_store = writable(page_params("ts_1"))
vi.mock("$app/stores", () => ({
  page: {
    subscribe: (...args: Parameters<typeof page_store.subscribe>) =>
      page_store.subscribe(...args),
  },
}))
vi.mock("$app/navigation", () => ({ goto: mock_goto }))
vi.mock("$lib/agent", () => ({ agentInfo: { set: vi.fn() } }))
vi.mock("$lib/api_client", () => ({
  client: { GET: mock_get, PATCH: mock_patch },
}))
vi.mock("$lib/stores", async (importOriginal) => ({
  ...(await importOriginal<typeof import("$lib/stores")>()),
  ui_state: readable({ current_task_id: "task1" }),
  load_available_models: vi.fn().mockResolvedValue(undefined),
  load_model_info: vi.fn().mockResolvedValue(undefined),
  load_available_tools: vi.fn().mockResolvedValue(undefined),
}))
vi.mock("$lib/stores/prompts_store", async (importOriginal) => ({
  ...(await importOriginal<typeof import("$lib/stores/prompts_store")>()),
  load_task_prompts: vi.fn().mockResolvedValue(undefined),
}))
vi.mock("$lib/stores/run_configs_store", async (importOriginal) => ({
  ...(await importOriginal<typeof import("$lib/stores/run_configs_store")>()),
  load_task_run_configs: vi.fn().mockResolvedValue(undefined),
}))

const Page = (await import("./+page.svelte")).default

const properties = {
  name: "refund_checker",
  description: "Checks refunds & says why.",
  task_id: "task2",
  run_config_id: "rc_1",
  is_archived: false,
}

function respond_with(tool_server: object) {
  mock_get.mockImplementation(async (path: string) => {
    if (path === "/api/projects/{project_id}/tool_servers/{tool_server_id}") {
      return tool_server
    }
    if (path === "/api/projects/{project_id}/tasks/{task_id}") {
      return { data: { id: "task2", name: "Refund Check" } }
    }
    return { data: [] }
  })
}

const respond_with_properties = (changed: Partial<typeof properties> = {}) =>
  respond_with({
    data: {
      id: "ts_1",
      type: "kiln_task",
      name: properties.name,
      description: properties.description,
      created_at: null,
      created_by: null,
      properties: { ...properties, ...changed },
      available_tools: [],
      missing_secrets: [],
    },
  })

describe("Sub-Agent detail +page.svelte", () => {
  beforeEach(() => {
    page_store.set(page_params("ts_1"))
    respond_with_properties()
  })

  afterEach(() => {
    cleanup()
    mock_get.mockReset()
    mock_goto.mockReset()
    mock_patch.mockReset()
  })

  it("is under Run Configs and Sub-Agents", async () => {
    render(Page)
    expect(await screen.findByText("Refund Check")).toBeTruthy()
    const title = screen.getByRole("heading", { level: 1 })
    expect(title.textContent).toBe("Sub-Agent")
    expect(title.nextElementSibling?.textContent).toBe("refund_checker")
    const breadcrumbs = document.querySelectorAll(".breadcrumbs a")
    expect(
      [...breadcrumbs].map((a) => [a.textContent, a.getAttribute("href")]),
    ).toEqual([
      ["Run Configs", "/run_configs/proj1/task1"],
      ["Sub-Agents", "/sub_agents/proj1"],
    ])
  })

  it("clones into the add page, with its form filled in", async () => {
    render(Page)
    await screen.findByText("Refund Check")
    await fireEvent.click(screen.getByRole("button", { name: "Clone" }))

    const url = new URL(mock_goto.mock.calls[0][0], "http://localhost")
    expect(url.pathname).toBe("/sub_agents/proj1/add")
    expect(Object.fromEntries(url.searchParams)).toEqual({
      name: "refund_checker",
      description: "Checks refunds & says why.",
      task_id: "task2",
      run_config_id: "rc_1",
    })
  })

  it("says that an archived one can be unarchived", async () => {
    respond_with_properties({ is_archived: true })
    render(Page)
    expect(
      await screen.findByText(
        "This sub-agent is archived. Unarchive it to use it again.",
      ),
    ).toBeTruthy()
    expect(screen.getByRole("button", { name: "Unarchive" })).toBeTruthy()
  })

  describe("Archive and Unarchive", () => {
    /** The server's answer to the change, and the state that it's in after it. */
    function change_to(answer: object, is_archived: boolean) {
      mock_patch.mockImplementation(async () => {
        respond_with_properties({ is_archived })
        return answer
      })
    }
    const button = (name: string) =>
      screen.queryByRole<HTMLButtonElement>("button", { name })
    const archived_note = () => screen.queryByText(/This sub-agent is archived/)

    it.each([
      { action: "Archive", is_archived: false, next: "Unarchive" },
      { action: "Unarchive", is_archived: true, next: "Archive" },
    ])(
      "$action changes it, without a warning",
      async ({ action, is_archived, next }) => {
        respond_with_properties({ is_archived })
        render(Page)
        await screen.findByText("Refund Check")
        change_to({ data: {} }, !is_archived)
        await fireEvent.click(button(action)!)

        await vi.waitFor(() => expect(button(next)).toBeTruthy())
        expect(mock_patch.mock.calls[0][1].body).toEqual({
          ...properties,
          is_archived: !is_archived,
        })
        expect(archived_note() !== null).toBe(!is_archived)
        expect(screen.queryByText(/Unexpected error/)).toBeNull()
      },
    )

    it.each([
      { action: "Archive", is_archived: false },
      { action: "Unarchive", is_archived: true },
    ])(
      "$action says so when it fails, shows what the server still has, and can try again",
      async ({ action, is_archived }) => {
        respond_with_properties({ is_archived })
        render(Page)
        await screen.findByText("Refund Check")
        change_to({ error: { message: "Disk full" } }, is_archived)
        await fireEvent.click(button(action)!)

        expect(
          await screen.findByText("Unexpected error: Disk full"),
        ).toBeTruthy()
        await vi.waitFor(() => expect(button(action)?.disabled).toBe(false))
        expect(archived_note() !== null).toBe(is_archived)

        change_to({ data: {} }, !is_archived)
        await fireEvent.click(button(action)!)
        await vi.waitFor(() =>
          expect(archived_note() !== null).toBe(!is_archived),
        )
        expect(screen.queryByText(/Disk full/)).toBeNull()
      },
    )

    it("can try Archive again when the refresh after a failure fails too", async () => {
      render(Page)
      await screen.findByText("Refund Check")
      mock_patch.mockRejectedValueOnce(new Error("Connection lost"))
      respond_with({ error: { message: "Connection lost" } })
      await fireEvent.click(button("Archive")!)
      expect(await screen.findByText("Error Loading Sub-Agent")).toBeTruthy()
      await vi.waitFor(() => expect(button("Archive")?.disabled).toBe(false))

      change_to({ data: {} }, true)
      await fireEvent.click(button("Archive")!)
      await vi.waitFor(() => expect(archived_note()).toBeTruthy())
      expect(screen.queryByText("Error Loading Sub-Agent")).toBeNull()
      expect(screen.queryByText(/Connection lost/)).toBeNull()
    })
  })

  describe("its buttons", () => {
    const buttons = () =>
      ["Clone", "Archive", "Unarchive"].filter((name) =>
        screen.queryByRole("button", { name }),
      )

    it("show once it has loaded", async () => {
      let finish_loading = (_: object) => {}
      respond_with(new Promise((resolve) => (finish_loading = resolve)))
      render(Page)
      await vi.waitFor(() => expect(mock_get).toHaveBeenCalled())
      expect(buttons()).toEqual([])

      finish_loading({
        data: { id: "ts_1", type: "kiln_task", name: "n", properties },
      })
      await vi.waitFor(() => expect(buttons()).toEqual(["Clone", "Archive"]))
    })

    it("aren't there for one that didn't load", async () => {
      respond_with({ error: { message: "No such tool server" } })
      render(Page)
      expect(await screen.findByText("Error Loading Sub-Agent")).toBeTruthy()
      expect(buttons()).toEqual([])
    })
  })

  describe("a link to another sub-agent", () => {
    type Answer = { data?: object; error?: object }
    /** Holds every answer about a sub-agent or its task until it's given. */
    function hold_answers() {
      const held: Record<string, (answer: Answer) => void> = {}
      mock_get.mockImplementation(
        (
          path: string,
          { params }: { params: { path: Record<string, string> } },
        ) => {
          const id = params.path.tool_server_id ?? params.path.task_id
          if (!id || path.endsWith("/run_configs")) return { data: [] }
          return new Promise((resolve) => (held[id] = resolve))
        },
      )
      return async (id: string, answer: Answer) => {
        await vi.waitFor(() => expect(held[id]).toBeTruthy())
        held[id](answer)
        await new Promise((resolve) => setTimeout(resolve))
      }
    }
    const sub_agent = (id: string) => ({
      data: {
        id,
        type: "kiln_task",
        name: `name_${id}`,
        properties: {
          ...properties,
          name: `name_${id}`,
          task_id: `task_${id}`,
        },
      },
    })
    const task_of = (id: string) => ({
      data: { id: `task_${id}`, name: `Task of ${id}` },
    })
    const names = () =>
      ["ts_1", "ts_2"].filter(
        (id) =>
          screen.queryAllByText(`name_${id}`).length > 0 ||
          screen.queryByText(`Task of ${id}`),
      )
    const has_buttons = () =>
      screen.queryAllByRole("button", { name: /Clone|rchive/ }).length > 0

    it("leaves nothing of the first one while it loads", async () => {
      const answer = hold_answers()
      render(Page)
      await answer("ts_1", sub_agent("ts_1"))
      await answer("task_ts_1", task_of("ts_1"))
      expect(names()).toEqual(["ts_1"])

      page_store.set(page_params("ts_2"))
      await vi.waitFor(() => expect(names()).toEqual([]))
      expect(has_buttons()).toBe(false)

      await answer("ts_2", sub_agent("ts_2"))
      await answer("task_ts_2", task_of("ts_2"))
      expect(names()).toEqual(["ts_2"])
      expect(has_buttons()).toBe(true)
    })

    it.each<{ what: string; late: string; answer_late: Answer }>([
      {
        what: "the first one",
        late: "ts_1",
        answer_late: sub_agent("ts_1"),
      },
      {
        what: "the first one's error",
        late: "ts_1",
        answer_late: { error: { message: "Gone" } },
      },
      {
        what: "the first one's task",
        late: "task_ts_1",
        answer_late: task_of("ts_1"),
      },
    ])("ignores a late answer: $what", async ({ late, answer_late }) => {
      const answer = hold_answers()
      render(Page)
      if (late !== "ts_1") await answer("ts_1", sub_agent("ts_1"))
      page_store.set(page_params("ts_2"))
      await answer("ts_2", sub_agent("ts_2"))

      await answer(late, answer_late)
      expect(names()).toEqual(["ts_2"])
      expect(screen.queryByText(/Gone/)).toBeNull()
      expect(has_buttons()).toBe(true)
    })

    it("doesn't take over the first one's failed change", async () => {
      const answer = hold_answers()
      let refuse = (_: Answer) => {}
      mock_patch.mockReturnValue(new Promise((resolve) => (refuse = resolve)))
      render(Page)
      await answer("ts_1", sub_agent("ts_1"))
      await fireEvent.click(screen.getByRole("button", { name: "Archive" }))
      page_store.set(page_params("ts_2"))
      await answer("ts_2", sub_agent("ts_2"))
      const requests = mock_get.mock.calls.length

      refuse({ error: { message: "Disk full" } })
      await new Promise((resolve) => setTimeout(resolve))
      expect(screen.queryByText(/Disk full/)).toBeNull()
      expect(names()).toEqual(["ts_2"])
      expect(mock_get.mock.calls.length).toBe(requests)
      const archive = screen.getByRole<HTMLButtonElement>("button", {
        name: "Archive",
      })
      expect(archive.disabled).toBe(false)
    })
  })

  it("goes back to the list when it didn't load", async () => {
    respond_with({ error: { message: "No such tool server" } })
    render(Page)
    expect(await screen.findByText("Error Loading Sub-Agent")).toBeTruthy()
    await fireEvent.click(
      screen.getByRole("button", { name: "Back to Sub-Agents" }),
    )
    expect(mock_goto.mock.calls).toEqual([["/sub_agents/proj1"]])
  })
})
