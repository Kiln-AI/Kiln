import { randomUUID } from "node:crypto"
import { createServer } from "node:http"
import type { AddressInfo } from "node:net"
import type { Locator, Page } from "@playwright/test"
import { expect, test } from "./fixtures"
import {
  closeFailure,
  FIRST_LOAD_TIMEOUT,
  followLink,
  hold,
  holdPage,
  openDatasetSlowly,
  refuse,
} from "./page_actions"
import { projectApi } from "./same_page_data"

// A link that leads to the same page with another ID: what the page loaded for the
// first ID must not be shown, or saved, for the second.

type Api = ReturnType<typeof projectApi>

const button = (page: Page, name: string) =>
  page.getByRole("button", { name, exact: true })
const failure = (page: Page) => page.getByText("Disk full")

test.beforeEach(({ page }) => {
  // A changed form asks before it's left.
  page.on("dialog", (dialog) => dialog.accept())
})

/** Adds the MCP server that Kiln's own tests use. It has the tools echo and echo_env. */
async function addMcpServer(api: Api, name: string, description: string) {
  const { id } = await api.post("/connect_local_mcp", {
    name,
    description,
    command: "uv",
    args: ["run", "python", "-m", "kiln_ai.tools.mcp_echo_server_for_tests"],
    is_archived: false,
  })
  return id
}

/** Answers only what Kiln asks before it adds an OpenEnv server. */
const openEnv = createServer((_request, response) => {
  response.setHeader("Content-Type", "application/json")
  response.end(JSON.stringify({ name: "test-env", version: "1" }))
})
const openEnvUrl = () =>
  `http://127.0.0.1:${(openEnv.address() as AddressInfo).port}`

test.beforeAll(async () => {
  await new Promise<void>((resolve) => openEnv.listen(0, "127.0.0.1", resolve))
})
test.afterAll(() => {
  openEnv.closeAllConnections()
  openEnv.close()
})

async function toolIds(api: Api) {
  type ToolSet = { tools: { id: string; name: string }[] }
  const sets = await api.get<ToolSet[]>("/available_tools")
  const tools = sets.flatMap((set) => set.tools)
  return {
    echo: tools.find((tool) => tool.name === "echo")!.id,
    echoEnv: tools.find((tool) => tool.name === "echo_env")!.id,
  }
}

const codeTool = (name: string) => ({
  name,
  tool_function_name: name.toLowerCase().replace(" ", "_"),
  tool_description: `Does ${name}.`,
  parameters_schema: {
    type: "object",
    properties: { input: { type: "string" } },
    required: ["input"],
  },
  code: "def run(input: str) -> str:\n    return input\n",
})

test("Edit Tool Server: a link to another server shows it, and saves only that", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  const api = projectApi(apiRequest, projectId)
  const refunds = await addMcpServer(api, "Refund Tools", "For refunds.")
  const orders = await addMcpServer(api, "Order Tools", "For orders.")
  const stored = async (id: string) => {
    type Server = { name: string; description: string }
    const path = `/tool_servers/${id}/config`
    const { name, description } = await api.get<Server>(path)
    return `${name}: ${description}`
  }
  const name = page.locator("#name")
  const save = page.getByRole("button", { name: /^Save/ })

  await page.goto(`/tools/${projectId}/edit_tool_server/${refunds}`)
  await expect(name).toHaveValue("Refund Tools", {
    timeout: FIRST_LOAD_TIMEOUT,
  })
  await followLink(page, `/tools/${projectId}/edit_tool_server/${orders}`)
  await expect.soft(name).toHaveValue("Order Tools")

  await page.locator("#mcp_description").fill("For all orders.")
  const accept = await refuse(page, "PATCH", /\/api\/.*\/edit_local_mcp\/\d+$/)
  await save.click()
  await expect(failure(page)).toBeVisible()
  expect([await stored(refunds), await stored(orders)]).toEqual([
    "Refund Tools: For refunds.",
    "Order Tools: For orders.",
  ])

  await accept()
  await save.click()
  await page.waitForURL(/\/tool_servers\/\d+$/)
  expect([await stored(refunds), await stored(orders)]).toEqual([
    "Refund Tools: For refunds.",
    "Order Tools: For all orders.",
  ])
})

for (const { title, path, add, archived, alwaysHasButtons } of [
  {
    title: "Code Tool",
    path: "code_tools",
    add: async (api: Api, name: string) =>
      (await api.post("/code_tools", codeTool(name))).id,
    archived: (tool: { is_archived: boolean }) => tool.is_archived,
    alwaysHasButtons: false,
  },
  {
    title: "Tool Server",
    path: "tool_servers",
    add: (api: Api, name: string) => addMcpServer(api, name, "For a test."),
    archived: (server: { properties: { is_archived: boolean } }) =>
      server.properties.is_archived,
    alwaysHasButtons: true,
  },
  {
    title: "OpenEnv Server",
    path: "openenv_servers",
    add: async (api: Api, name: string) =>
      (await api.post(`/openenv_servers`, { name, url: openEnvUrl() })).id,
    archived: (server: { is_archived: boolean }) => server.is_archived,
    alwaysHasButtons: false,
  },
]) {
  test(`${title}: a link to another one shows nothing of the first while it loads, and archives only that`, async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask: {
      project: { id: projectId },
    },
  }) => {
    void registeredUser
    const api = projectApi(apiRequest, projectId)
    const trust = await apiRequest.post(
      `/api/projects/${projectId}/add_code_trust`,
    )
    expect(trust.ok()).toBeTruthy()
    const refunds = await add(api, "Refund Lookup")
    const orders = await add(api, "Order Lookup")
    const stored = async () => {
      const read = async (id: string) =>
        archived(await api.get<never>(`/${path}/${id}`))
      return { refunds: await read(refunds), orders: await read(orders) }
    }
    const shows = (name: string): Locator => page.getByText(name).first()

    await page.goto(`/tools/${projectId}/${path}/${refunds}`)
    await expect(button(page, "Archive")).toBeVisible({
      timeout: FIRST_LOAD_TIMEOUT,
    })
    await expect(shows("Refund Lookup")).toBeVisible()

    const answer = await hold(
      page,
      "GET",
      new RegExp(`/api/.*/${path}/${orders}$`),
    )
    await followLink(page, `/tools/${projectId}/${path}/${orders}`)
    await expect(shows("Refund Lookup")).toHaveCount(0)
    if (!alwaysHasButtons) {
      await expect(button(page, "Archive")).toHaveCount(0)
    }
    await answer()
    await expect(shows("Order Lookup")).toBeVisible()

    const accept = await refuse(page, "POST", /\/api\/.*\/archive$/)
    await button(page, "Archive").click()
    await expect(failure(page)).toBeVisible()
    expect(await stored()).toEqual({ refunds: false, orders: false })

    await accept()
    await button(page, "Archive").click()
    await expect(button(page, "Unarchive")).toBeVisible()
    expect(await stored()).toEqual({ refunds: false, orders: true })
  })
}

test("New Task from Tool: a link to another tool makes the task from that one", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  const api = projectApi(apiRequest, projectId)
  await addMcpServer(api, "Echo Tools", "For a test.")
  const { echo, echoEnv } = await toolIds(api)
  const href = (toolId: string) =>
    `/tools/${projectId}/create_task_from_tool?tool_id=${encodeURIComponent(toolId)}`
  const tasks = async () =>
    (await api.get<{ name: string }[]>("/tasks")).map((task) => task.name)
  const before = await tasks()
  const name = page.locator("#task_name")
  const create = page.getByRole("button", { name: /^Create Task/ })

  await page.goto(href(echo))
  await expect(name).toHaveValue("echo", { timeout: FIRST_LOAD_TIMEOUT })
  await followLink(page, href(echoEnv))
  await expect.soft(name).toHaveValue("echo_env")

  const accept = await refuse(page, "POST", /\/api\/.*\/create_task_from_tool$/)
  await create.click()
  await expect(failure(page)).toBeVisible()
  expect(await tasks()).toEqual(before)

  await accept()
  await create.click()
  await page.waitForURL("/run")
  expect((await tasks()).sort()).toEqual([...before, "echo_env"].sort())
})

test("Add MCP Tool As Run Config: a link to another tool adds that one", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: {
    project: { id: projectId },
    task,
  },
}) => {
  void registeredUser
  const api = projectApi(apiRequest, projectId)
  await addMcpServer(api, "Echo Tools", "For a test.")
  const { echo, echoEnv } = await toolIds(api)
  const href = (toolId: string) =>
    `/tools/${projectId}/add_tool_to_task?tool_id=${encodeURIComponent(toolId)}`
  const stored = async () =>
    (await api.get<{ name: string }[]>(`/tasks/${task.id}/run_configs`)).map(
      (config) => config.name.split(" - ")[0],
    )
  const name = page.locator("#run_config_name")
  const save = page.getByRole("button", { name: /^Save/ })

  await page.goto(href(echo))
  await expect(name).toHaveValue(/^MCP echo - /, {
    timeout: FIRST_LOAD_TIMEOUT,
  })
  await followLink(page, href(echoEnv))
  await expect.soft(name).toHaveValue(/^MCP echo_env - /)

  await page.getByRole("listbox", { name: "Task", exact: true }).click()
  await page.getByRole("option", { name: task.name }).click()
  const accept = await refuse(page, "POST", /\/api\/.*\/mcp_run_config$/)
  await save.click()
  await expect(failure(page)).toBeVisible()
  expect(await stored()).toEqual([])

  await accept()
  await save.click()
  await page.waitForURL(/\/run\?run_config_id=/)
  expect(await stored()).toEqual(["MCP echo_env"])
})

test("New Code Tool: a link to another project starts empty, and adds the tool there", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  const created = await apiRequest.post("/api/projects", {
    data: { name: `Orders Project ${randomUUID().slice(0, 8)}` },
  })
  const { id: ordersId } = (await created.json()) as { id: string }
  const trust = await apiRequest.post(
    `/api/projects/${ordersId}/add_code_trust`,
  )
  expect(trust.ok()).toBeTruthy()
  const stored = async () => {
    const names = async (id: string) =>
      (
        await projectApi(apiRequest, id).get<{ name: string }[]>("/code_tools")
      ).map((tool) => tool.name)
    return { refunds: await names(projectId), orders: await names(ordersId) }
  }
  const name = page.locator("#name")

  await page.goto(`/tools/${projectId}/add_tools/code_tool`)
  await expect(name).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  await name.fill("Refund Lookup")
  await page.locator("#tool_description").fill("Finds a refund.")
  await followLink(page, `/tools/${ordersId}/add_tools/code_tool`)
  await expect.soft(name).toHaveValue("")
  await expect.soft(page.locator("#tool_description")).toHaveValue("")

  await name.fill("Order Lookup")
  await page.locator("#tool_function_name").fill("order_lookup")
  await page.locator("#tool_description").fill("Finds an order.")
  await page.getByRole("button", { name: /^Continue/ }).click()
  const accept = await refuse(page, "POST", /\/api\/.*\/code_tools$/)
  const create = async () => {
    await button(page, "Create Code Tool").click()
    await button(page, "Save Anyway").click()
  }
  await create()
  await expect(failure(page)).toBeVisible()
  expect(await stored()).toEqual({ refunds: [], orders: [] })

  await accept()
  await create()
  await page.waitForURL(/\/code_tools\/\d+$/)
  expect(await stored()).toEqual({ refunds: [], orders: ["Order Lookup"] })
  await apiRequest.delete(`/api/delete_project/${ordersId}`)
})

test("New Code Tool: a link to another project asks before it drops the code, but not after saving it", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  const api = projectApi(apiRequest, projectId)
  const added = await apiRequest.post("/api/projects", {
    data: { name: `Orders Project ${randomUUID().slice(0, 8)}` },
  })
  const { id: ordersId } = (await added.json()) as { id: string }
  await api.post("/add_code_trust", {})
  const questions: string[] = []
  let leave = false
  page.removeAllListeners("dialog")
  page.on("dialog", (dialog) => {
    questions.push(dialog.message())
    return leave ? dialog.accept() : dialog.dismiss()
  })
  const editor = page.locator(".cm-content")
  const other = `/tools/${ordersId}/add_tools/code_tool`
  const here = `/tools/${projectId}/add_tools/code_tool`
  const writeCode = async () => {
    await page.locator("#name").fill("Refund Lookup")
    await page.locator("#tool_function_name").fill("refund_lookup")
    await page.locator("#tool_description").fill("Finds a refund.")
    await page.getByRole("button", { name: /^Continue/ }).click()
    await editor.click()
    await page.keyboard.press("ControlOrMeta+End")
    await page.keyboard.type("\n# my own code")
  }

  await page.goto(here)
  await expect(page.locator("#name")).toBeVisible({
    timeout: FIRST_LOAD_TIMEOUT,
  })
  await writeCode()
  // Stays: the code is still there.
  await followLink(page, other, here)
  await page.waitForTimeout(500)
  await expect(page).toHaveURL(here)
  await expect(editor).toContainText("# my own code")
  expect(questions).toEqual([expect.stringContaining("unsaved changes")])

  // Back and Forward between the two steps don't leave the page.
  await page.goBack()
  await expect(page.locator("#name")).toHaveValue("Refund Lookup")
  await page.goForward()
  await expect(editor).toContainText("# my own code")
  expect(questions).toHaveLength(1)

  // The save fails, so leaving still asks. This time the person leaves.
  await refuse(page, "POST", /\/api\/.*\/code_tools$/)
  await button(page, "Create Code Tool").click()
  await button(page, "Save Anyway").click()
  await expect(failure(page)).toBeVisible()
  leave = true
  await followLink(page, other)
  await expect(page.locator("#name")).toHaveValue("")
  expect(questions).toHaveLength(2)
  expect(await api.get<object[]>("/code_tools")).toEqual([])
  await page.unrouteAll()

  // After saving, nothing is unsaved.
  await followLink(page, here)
  await writeCode()
  await button(page, "Create Code Tool").click()
  await button(page, "Save Anyway").click()
  await page.waitForURL(/\/code_tools\/\d+$/)
  expect(questions).toHaveLength(2)
  const [tool] = await api.get<{ id: string }[]>("/code_tools")
  const { code } = await api.get<{ code: string }>(`/code_tools/${tool.id}`)
  expect(code).toContain("# my own code")
  await apiRequest.delete(`/api/delete_project/${ordersId}`)
})

const CODE_TOOLS = /\/api\/.*\/code_tools$/

/** Writes a code tool, and presses the button that creates it. */
async function submitCodeTool(page: Page) {
  await expect(page.locator("#name")).toHaveValue("", {
    timeout: FIRST_LOAD_TIMEOUT,
  })
  await page.locator("#name").fill("Refund Lookup")
  await page.locator("#tool_function_name").fill("refund_lookup")
  await page.locator("#tool_description").fill("Finds a refund.")
  await page.getByRole("button", { name: /^Continue/ }).click()
  await button(page, "Create Code Tool").click()
  await button(page, "Save Anyway").click()
}

/** The questions that the browser asked. */
function keepQuestions(page: Page) {
  const questions: string[] = []
  page.on("dialog", (dialog) => questions.push(dialog.message()))
  return questions
}

/** Answers as if the tool had been created, once `answer` is called. */
async function pretendToCreate(page: Page) {
  let created = 0
  let answer = () => {}
  const held = new Promise<void>((resolve) => (answer = resolve))
  await page.route(CODE_TOOLS, async (route) => {
    if (route.request().method() !== "POST") return await route.fallback()
    created++
    await held
    await route.fulfill({ json: { id: "123456789012", not_trusted: false } })
  })
  return { answer, created: () => created }
}

for (const slowly of [false, true]) {
  test(`New Code Tool can be left while it's created${slowly ? ", for a page that's slow to open" : ""}: that asks nothing, and doesn't pull anyone back`, async ({
    page,
    registeredUser,
    seededProjectWithTask: {
      project: { id: projectId },
    },
  }) => {
    void registeredUser
    const questions = keepQuestions(page)
    await page.goto(`/tools/${projectId}/add_tools/code_tool`)
    const { answer, created } = await pretendToCreate(page)
    await submitCodeTool(page)
    await expect.poll(created).toBe(1)
    if (slowly) {
      // The first step asks by itself, and has no dialog in front of the links.
      await page.goBack()
      await expect(page.locator("#name")).toBeVisible()
      const open = await openDatasetSlowly(page)
      answer()
      await page.waitForTimeout(500)
      await open()
    } else {
      await followLink(page, "/settings")
      answer()
    }
    await page.waitForTimeout(500)
    await expect(page).toHaveURL(slowly ? /\/dataset\/\d+\/\d+$/ : "/settings")
    expect(questions).toEqual([])
  })
}

test("New Code Tool says so when it can't be created after the person has left", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  const api = projectApi(apiRequest, projectId)
  const questions = keepQuestions(page)
  const address = `/tools/${projectId}/add_tools/code_tool`

  await page.goto(address)
  const refuseNow = await hold(page, "POST", CODE_TOOLS, { refused: true })
  await submitCodeTool(page)
  await followLink(page, "/settings")
  await refuseNow()
  await closeFailure(page, "Failed to Create Code Tool")
  await expect(page).toHaveURL("/settings")

  // Nobody trusts this project's code yet, and the page that asks is gone.
  await followLink(page, address)
  const answer = await hold(page, "POST", CODE_TOOLS)
  await submitCodeTool(page)
  await followLink(page, "/settings")
  await answer()
  await expect(page.locator("dialog[open]")).toContainText(
    "You haven't confirmed that you trust the code. Create the tool again to confirm it.",
  )
  expect(await api.get<object[]>("/code_tools")).toEqual([])
  expect(questions).toEqual([])
})

test("New Code Tool creates nothing, and shows no error, when the page is left while Kiln saves the trust", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  const api = projectApi(apiRequest, projectId)
  const open = page.locator("dialog[open]")
  const trust = open.getByRole("button", { name: "I Trust this Code" })
  const address = `/tools/${projectId}/add_tools/code_tool`

  await page.goto(address)
  await submitCodeTool(page)
  const answer = await hold(page, "POST", /\/add_code_trust$/)
  await trust.click()
  await followLink(page, "/settings")
  await answer()
  await page.waitForTimeout(500)
  await expect(open).toHaveCount(0)
  await expect(page).toHaveURL("/settings")
  expect(await api.get<object[]>("/code_tools")).toEqual([])

  // The trust itself was saved, so the next one needs no question.
  await followLink(page, address)
  await submitCodeTool(page)
  await page.waitForURL(/\/code_tools\/\d+$/)
  expect(await api.get<object[]>("/code_tools")).toHaveLength(1)
})

test("New Code Tool creates one tool, and can still be left, while the page after it opens", async ({
  page,
  registeredUser,
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  const questions = keepQuestions(page)
  await page.goto(`/tools/${projectId}/add_tools/code_tool`)
  const { answer, created } = await pretendToCreate(page)
  answer()
  const next = await holdPage(page, /\/code_tools\/[^/]+\/\+page\.svelte/)
  await submitCodeTool(page)
  await next.asked
  await page.waitForTimeout(300)
  await page.keyboard.press("Escape")
  await expect(page.locator("dialog[open]")).toHaveCount(0)
  await expect(button(page, "Create Code Tool")).toBeDisabled()
  expect(created()).toBe(1)

  await page.getByRole("link", { name: "Dataset", exact: true }).click()
  await page.waitForURL(/\/dataset\/\d+\/\d+$/)
  next.open()
  await page.waitForTimeout(500)
  await expect(page).toHaveURL(/\/dataset\/\d+\/\d+$/)
  expect(questions).toEqual([])
})
