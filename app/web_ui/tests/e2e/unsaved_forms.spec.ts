import { createServer } from "node:http"
import type { AddressInfo } from "node:net"
import type { APIRequestContext, Page } from "@playwright/test"
import { expect, test } from "./fixtures"
import {
  closeFailure,
  FIRST_LOAD_TIMEOUT,
  followLink,
  hold,
  holdPage,
  openDatasetSlowly,
  pick,
  refuse,
} from "./page_actions"
import { projectApi } from "./same_page_data"

// Create Run Config and the forms for MCP servers ask before what was typed or
// picked is lost, and only then.

const QUESTION = "You have unsaved changes which will be lost if you leave."
const ELSEWHERE = "/settings"

type Api = ReturnType<typeof projectApi>

/** A remote MCP server without tools: Kiln connects to one before it saves it. */
const mcpServer = createServer((request, response) => {
  let text = ""
  request.on("data", (chunk) => (text += chunk))
  request.on("end", () => {
    const { id, method, params } = JSON.parse(text || "{}")
    if (id === undefined) {
      response.statusCode = request.method === "POST" ? 202 : 405
      return response.end()
    }
    const result =
      method === "initialize"
        ? {
            protocolVersion: params.protocolVersion,
            capabilities: { tools: {} },
            serverInfo: { name: "test", version: "1" },
          }
        : { tools: [] }
    response.setHeader("Content-Type", "application/json")
    response.end(JSON.stringify({ jsonrpc: "2.0", id, result }))
  })
})
const mcpUrl = () =>
  `http://127.0.0.1:${(mcpServer.address() as AddressInfo).port}/mcp`

test.beforeAll(async () => {
  await new Promise<void>((resolve) =>
    mcpServer.listen(0, "127.0.0.1", resolve),
  )
})
test.afterAll(() => {
  mcpServer.closeAllConnections()
  mcpServer.close()
})

const localServer = (name: string) => ({
  name,
  description: "For a test.",
  command: "uv",
  args: ["run", "python", "-m", "kiln_ai.tools.mcp_echo_server_for_tests"],
  env_vars: { REGION: "eu" },
  is_archived: false,
})
const remoteServer = (name: string) => ({
  name,
  description: "For a test.",
  server_url: mcpUrl(),
  headers: { "X-Region": "eu" },
  is_archived: false,
})

type Ids = { projectId: string; taskId: string; model: string }

type Form = {
  title: string
  /** The form, and the same one with another ID. */
  addresses: (api: Api, ids: Ids) => Promise<[string, string]>
  /** Fills in what the form needs before it can be saved. */
  complete?: (page: Page) => Promise<void>
  field: (page: Page) => ReturnType<Page["locator"]>
  submit: (page: Page) => ReturnType<Page["locator"]>
  save: { method: string; path: RegExp }
  /** The message about a save that failed after the person had left. */
  failure: string
  /** Where a save leads, and the source of that page. */
  saved: RegExp
  savedPage: RegExp
}

const TOOL_SERVER = {
  failure: "Failed to Save Tool Server",
  saved: /\/tool_servers\/\d+$/,
  savedPage: /\/tool_servers\/[^/]+\/\+page\.svelte/,
}

const submitButton = (page: Page) =>
  page.locator("form button[type=submit].btn-primary:visible")

const FORMS: Form[] = [
  {
    title: "Create Run Config",
    addresses: async (api, { projectId, taskId, model }) => {
      const other = await api.addTask("Orders", "Answer questions.")
      const address = (id: string) =>
        `/run_configs/${projectId}/${id}/create?model=${encodeURIComponent(model)}`
      return [address(taskId), address(other)]
    },
    field: (page) => page.locator("#run_config_name"),
    submit: submitButton,
    save: { method: "POST", path: /\/api\/.*\/run_configs$/ },
    failure: "Failed to Create Run Config",
    saved: /\/run_configs\/\d+\/\d+$/,
    savedPage: /\/run_configs\/[^/]+\/[^/]+\/\+page\.svelte/,
  },
  {
    title: "Connect Local MCP Server",
    addresses: async (_, { projectId }) => [
      `/tools/${projectId}/add_tools/local_mcp`,
      `/tools/1/add_tools/local_mcp`,
    ],
    complete: async (page) => {
      const { command, args } = localServer("")
      await page.locator("#command").fill(command)
      await page.locator("#args").fill(args.join(" "))
    },
    field: (page) => page.locator("#name"),
    submit: submitButton,
    save: { method: "POST", path: /\/api\/.*\/connect_local_mcp$/ },
    ...TOOL_SERVER,
  },
  {
    title: "Connect Remote MCP Server",
    addresses: async (_, { projectId }) => [
      `/tools/${projectId}/add_tools/remote_mcp`,
      `/tools/1/add_tools/remote_mcp`,
    ],
    complete: (page) => page.locator("#mcp_server_url").fill(mcpUrl()),
    field: (page) => page.locator("#name"),
    submit: submitButton,
    save: { method: "POST", path: /\/api\/.*\/connect_remote_mcp$/ },
    ...TOOL_SERVER,
  },
  {
    title: "Edit a local MCP server",
    addresses: async (api, { projectId }) => {
      const add = async (name: string) => {
        const { id } = await api.post("/connect_local_mcp", localServer(name))
        return `/tools/${projectId}/edit_tool_server/${id}`
      }
      return [await add("Refund Tools"), await add("Order Tools")]
    },
    field: (page) => page.locator("#name"),
    submit: submitButton,
    save: { method: "PATCH", path: /\/api\/.*\/edit_local_mcp\/\d+$/ },
    ...TOOL_SERVER,
  },
  {
    title: "Edit a remote MCP server",
    addresses: async (api, { projectId }) => {
      const add = async (name: string) => {
        const { id } = await api.post("/connect_remote_mcp", remoteServer(name))
        return `/tools/${projectId}/edit_tool_server/${id}`
      }
      return [await add("Refund Tools"), await add("Order Tools")]
    },
    field: (page) => page.locator("#name"),
    submit: submitButton,
    save: { method: "PATCH", path: /\/api\/.*\/edit_remote_mcp\/\d+$/ },
    ...TOOL_SERVER,
  },
]

/** Answers the browser's questions, and keeps them. */
function answerQuestions(page: Page) {
  const asked: string[] = []
  const answers = { asked, leave: false }
  page.on("dialog", (dialog) => {
    asked.push(
      dialog.type() === "beforeunload"
        ? "reload"
        : dialog.message().split("\n")[0],
    )
    return answers.leave ? dialog.accept() : dialog.dismiss()
  })
  return answers
}

/** Opens the form from another page, so that Back leaves it. */
async function open(page: Page, form: Form, address: string) {
  await page.goto(ELSEWHERE)
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible({
    timeout: FIRST_LOAD_TIMEOUT,
  })
  await followLink(page, address)
  await expect(form.field(page)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  await expect(form.submit(page)).toBeEnabled()
  // What the form fills in by itself, such as the model's defaults.
  await page.waitForLoadState("networkidle")
}

async function setUp(
  page: Page,
  apiRequest: APIRequestContext,
  form: Form,
  ids: Ids,
) {
  const api = projectApi(apiRequest, ids.projectId)
  const [address, other] = await form.addresses(api, ids)
  await open(page, form, address)
  return { address, other, answers: answerQuestions(page) }
}

for (const form of FORMS) {
  test(`${form.title} doesn't ask when nothing was changed, or was changed back`, async ({
    page,
    apiRequest,
    registeredUser,
    connectedMockProvider: { modelName, modelProviderName },
    seededProjectWithTask: { project, task },
  }) => {
    void registeredUser
    const { address, answers } = await setUp(page, apiRequest, form, {
      projectId: project.id,
      taskId: task.id,
      model: `${modelProviderName}/${modelName}`,
    })
    const field = form.field(page)
    await field.click()
    await page.keyboard.press("End")
    await followLink(page, ELSEWHERE)

    await followLink(page, address)
    await expect(field).toBeVisible()
    await page.waitForLoadState("networkidle")
    await field.click()
    await page.keyboard.press("End")
    await page.keyboard.type("x")
    await page.keyboard.press("Backspace")
    await page.goBack()
    await page.waitForURL(ELSEWHERE)
    expect(answers.asked).toEqual([])
  })

  test(`${form.title} asks before a change is lost, whichever way the person leaves`, async ({
    page,
    apiRequest,
    registeredUser,
    connectedMockProvider: { modelName, modelProviderName },
    seededProjectWithTask: { project, task },
  }) => {
    void registeredUser
    const { address, other, answers } = await setUp(page, apiRequest, form, {
      projectId: project.id,
      taskId: task.id,
      model: `${modelProviderName}/${modelName}`,
    })
    await form.field(page).fill("My own name")
    const staysAfter = async (leave: () => Promise<unknown>, asks: string) => {
      const count = answers.asked.length
      await leave()
      await expect.poll(() => answers.asked.slice(count)).toEqual([asks])
      await page.waitForTimeout(300)
      await expect(page).toHaveURL(address)
      await expect(form.field(page)).toHaveValue("My own name")
    }
    const stays = address.split("?")[0]
    await staysAfter(() => followLink(page, ELSEWHERE, stays), QUESTION)
    await staysAfter(() => followLink(page, other, stays), QUESTION)
    await staysAfter(
      () => page.getByRole("link", { name: "Dataset", exact: true }).click(),
      QUESTION,
    )
    await staysAfter(() => page.evaluate(() => history.back()), QUESTION)
    await staysAfter(() => page.evaluate(() => location.reload()), "reload")

    answers.leave = true
    await followLink(page, ELSEWHERE)
    expect(answers.asked).toHaveLength(6)
  })

  test(`${form.title} asks again after a save that failed, and not after one that worked`, async ({
    page,
    apiRequest,
    registeredUser,
    connectedMockProvider: { modelName, modelProviderName },
    seededProjectWithTask: { project, task },
  }) => {
    void registeredUser
    const { address, answers } = await setUp(page, apiRequest, form, {
      projectId: project.id,
      taskId: task.id,
      model: `${modelProviderName}/${modelName}`,
    })
    await form.field(page).fill("My own name")
    await form.complete?.(page)
    const accept = await refuse(page, form.save.method, form.save.path)
    await form.submit(page).click()
    await expect(page.getByText("Disk full")).toBeVisible()
    await followLink(page, ELSEWHERE, address.split("?")[0])
    await expect.poll(() => answers.asked).toEqual([QUESTION])
    await expect(form.field(page)).toHaveValue("My own name")

    await accept()
    await form.submit(page).click()
    await page.waitForURL(form.saved)
    await expect(page.getByText("My own name").first()).toBeVisible()
    expect(answers.asked).toEqual([QUESTION])
  })

  test(`${form.title} can be left while it saves, and doesn't pull anyone back`, async ({
    page,
    apiRequest,
    registeredUser,
    connectedMockProvider: { modelName, modelProviderName },
    seededProjectWithTask: { project, task },
  }) => {
    void registeredUser
    const { answers } = await setUp(page, apiRequest, form, {
      projectId: project.id,
      taskId: task.id,
      model: `${modelProviderName}/${modelName}`,
    })
    await form.field(page).fill("My own name")
    await form.complete?.(page)
    const answer = await hold(page, form.save.method, form.save.path)
    await form.submit(page).click()
    await expect(form.submit(page)).toBeDisabled()
    await followLink(page, ELSEWHERE)
    await answer()
    await page.waitForTimeout(1000)
    await expect(page).toHaveURL(ELSEWHERE)
    expect(answers.asked).toEqual([])
  })

  test(`${form.title} doesn't pull anyone back who left it for a page that's slow to open`, async ({
    page,
    apiRequest,
    registeredUser,
    connectedMockProvider: { modelName, modelProviderName },
    seededProjectWithTask: { project, task },
  }) => {
    void registeredUser
    const { answers } = await setUp(page, apiRequest, form, {
      projectId: project.id,
      taskId: task.id,
      model: `${modelProviderName}/${modelName}`,
    })
    await form.field(page).fill("My own name")
    await form.complete?.(page)
    const answer = await hold(page, form.save.method, form.save.path)
    await form.submit(page).click()
    await expect(form.submit(page)).toBeDisabled()
    const open = await openDatasetSlowly(page)
    await answer()
    await page.waitForTimeout(1000)
    await open()
    await page.waitForTimeout(500)
    await expect(page).toHaveURL(/\/dataset\/\d+\/\d+$/)
    expect(answers.asked).toEqual([])
  })

  test(`${form.title} says so when the save fails after the person has left`, async ({
    page,
    apiRequest,
    registeredUser,
    connectedMockProvider: { modelName, modelProviderName },
    seededProjectWithTask: { project, task },
  }) => {
    void registeredUser
    const { address, answers } = await setUp(page, apiRequest, form, {
      projectId: project.id,
      taskId: task.id,
      model: `${modelProviderName}/${modelName}`,
    })
    const { method, path } = form.save
    const submit = async () => {
      await form.field(page).fill("My own name")
      await form.complete?.(page)
      const refuseNow = await hold(page, method, path, { refused: true })
      await form.submit(page).click()
      await expect(form.submit(page)).toBeDisabled()
      return refuseNow
    }
    let refuseNow = await submit()
    await followLink(page, ELSEWHERE)
    await refuseNow()
    await closeFailure(page, form.failure)
    await expect(page).toHaveURL(ELSEWHERE)

    // The form is still there while the next page loads, but the person has left.
    await followLink(page, address)
    await page.waitForLoadState("networkidle")
    refuseNow = await submit()
    const open = await openDatasetSlowly(page)
    await refuseNow()
    await expect(page.locator("dialog[open]")).toContainText(form.failure)
    await open()
    await closeFailure(page, form.failure)
    await expect(page).toHaveURL(/\/dataset\/\d+\/\d+$/)
    expect(answers.asked).toEqual([])
  })

  test(`${form.title} saves once, and can still be left, while the page after it opens`, async ({
    page,
    apiRequest,
    registeredUser,
    connectedMockProvider: { modelName, modelProviderName },
    seededProjectWithTask: { project, task },
  }) => {
    void registeredUser
    const { answers } = await setUp(page, apiRequest, form, {
      projectId: project.id,
      taskId: task.id,
      model: `${modelProviderName}/${modelName}`,
    })
    await form.field(page).fill("My own name")
    await form.complete?.(page)
    let saves = 0
    page.on("request", (request) => {
      if (request.method() !== form.save.method) return
      if (form.save.path.test(request.url())) saves++
    })
    const next = await holdPage(page, form.savedPage)
    await form.submit(page).click()
    await next.asked
    await page.waitForTimeout(300)
    await expect.soft(form.submit(page)).toBeDisabled()
    await page.keyboard.press("ControlOrMeta+Enter")
    await page.waitForTimeout(300)
    expect(saves).toBe(1)

    await page.getByRole("link", { name: "Dataset", exact: true }).click()
    await page.waitForURL(/\/dataset\/\d+\/\d+$/)
    next.open()
    await page.waitForTimeout(500)
    await expect(page).toHaveURL(/\/dataset\/\d+\/\d+$/)
    expect(answers.asked).toEqual([])
  })
}

test("Create Run Config doesn't say that it failed when only reading the prompts again did", async ({
  page,
  apiRequest,
  registeredUser,
  connectedMockProvider: { modelName, modelProviderName },
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  const form = FORMS[0]
  await setUp(page, apiRequest, form, {
    projectId: project.id,
    taskId: task.id,
    model: `${modelProviderName}/${modelName}`,
  })
  await form.field(page).fill("My own name")
  await refuse(page, "GET", /\/api\/.*\/prompts$/)
  const answer = await hold(page, form.save.method, form.save.path)
  await form.submit(page).click()
  await followLink(page, ELSEWHERE)
  const read = page.waitForResponse(/\/api\/.*\/prompts$/)
  await answer()
  await read
  await page.waitForTimeout(300)
  await expect(page.locator("dialog[open]")).toHaveCount(0)
})

test("Create Run Config asks about a choice, and not about what the address or the last visit chose", async ({
  page,
  apiRequest,
  registeredUser,
  connectedMockProvider: { modelName, modelProviderName },
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  const api = projectApi(apiRequest, project.id)
  const { id: skillId } = await api.post("/skills", {
    name: "refund-rules",
    description: "For refunds.",
    body: "Only within 30 days.",
  })
  const model = `${modelProviderName}/${modelName}`
  await api.post(`/tasks/${task.id}/prompts`, {
    name: "Refund prompt",
    prompt: "Only within 30 days.",
  })
  const query = new URLSearchParams({
    model,
    skill_id: `kiln_tool::skill::${skillId}`,
  })
  const address = `/run_configs/${project.id}/${task.id}/create?${query}`
  const form = FORMS[0]
  await open(page, form, address)
  await expect(page.getByText("refund-rules").first()).toBeVisible()
  const answers = answerQuestions(page)
  await followLink(page, ELSEWHERE)
  await followLink(page, address)
  await expect(page.getByText("refund-rules").first()).toBeVisible()
  await page.waitForLoadState("networkidle")

  await pick(page, "Prompt Method", "Refund prompt")
  await followLink(page, ELSEWHERE, address.split("?")[0])
  await expect.poll(() => answers.asked).toEqual([QUESTION])
  await pick(page, "Prompt Method", "Basic (Zero Shot)")
  await followLink(page, ELSEWHERE)
  expect(answers.asked).toHaveLength(1)
})

test("Connect Local MCP Server asks about an environment variable, and not about an empty row", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project },
}) => {
  void registeredUser
  const form = FORMS[1]
  const { answers, address } = await setUp(page, apiRequest, form, {
    projectId: project.id,
    taskId: "",
    model: "",
  })
  await page.getByRole("button", { name: "Add Environment Variable" }).click()
  await expect(page.locator("#env_var_name_0")).toBeVisible()
  await followLink(page, ELSEWHERE)
  expect(answers.asked).toEqual([])

  await followLink(page, address)
  await page.getByRole("button", { name: "Add Environment Variable" }).click()
  await page.locator("#env_var_name_0").fill("REGION")
  await followLink(page, ELSEWHERE, address)
  await expect.poll(() => answers.asked).toEqual([QUESTION])
})

for (const { kind, server, name, value } of [
  {
    kind: "local",
    server: () => localServer("Refund Tools"),
    name: "#env_var_name_",
    value: "#env_var_value_",
  },
  {
    kind: "remote",
    server: () => remoteServer("Refund Tools"),
    name: "#header_name_",
    value: "#header_value_",
  },
]) {
  test(`Edit a ${kind} MCP server asks about a row that was removed, and not about one that was added and removed`, async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask: { project },
  }) => {
    void registeredUser
    const api = projectApi(apiRequest, project.id)
    const { id } = await api.post(`/connect_${kind}_mcp`, server())
    const address = `/tools/${project.id}/edit_tool_server/${id}`
    const questions: string[] = []
    page.on("dialog", (dialog) => {
      const text = dialog.message().split("\n")[0]
      if (text.startsWith("Are you sure you want to remove")) {
        return dialog.accept()
      }
      questions.push(text)
      return dialog.dismiss()
    })
    const remove = page.getByRole("button", { name: "remove", exact: true })

    await page.goto(address)
    await expect(page.locator(`${name}0`)).toBeVisible({
      timeout: FIRST_LOAD_TIMEOUT,
    })
    await page.getByRole("button", { name: /^Add / }).click()
    await page.locator(`${name}1`).fill("X-Team")
    await page.locator(`${value}1`).fill("refunds")
    await remove.last().click()
    await expect(page.locator(`${name}1`)).toHaveCount(0)
    await followLink(page, ELSEWHERE)
    expect(questions).toEqual([])

    await followLink(page, address)
    await remove.click()
    await expect(page.locator(`${name}0`)).toHaveCount(0)
    await followLink(page, ELSEWHERE, address)
    await expect.poll(() => questions).toEqual([QUESTION])
  })
}
