import { randomUUID } from "node:crypto"
import { dirname } from "node:path"
import type { APIRequestContext, Page } from "@playwright/test"
import { expect, test } from "./fixtures"
import { FIRST_LOAD_TIMEOUT, followLink, pick, refuse } from "./page_actions"
import { ORDERS, projectApi, REFUNDS } from "./same_page_data"

// A link that leads to the same page with another ID: what the page loaded for the
// first ID must not be shown, or saved, for the second.

const failure = (page: Page) => page.getByText("Disk full")
const TASK_PATH = /\/api\/projects\/\d+\/tasks\/\d+$/

const instructionOf = (page: Page, id: string) => page.locator(`#${id}`)

test.beforeEach(({ page }) => {
  // A changed form asks before it's left.
  page.on("dialog", (dialog) => dialog.accept())
})

test("Edit Task Prompt: a link to another task shows its prompt, and saves only that", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  const api = projectApi(apiRequest, projectId)
  const refunds = await api.addTask("Refunds", REFUNDS)
  const orders = await api.addTask("Orders", ORDERS)
  const before = [await api.task(refunds), await api.task(orders)]
  const instruction = instructionOf(page, "task_instruction")
  const thinking = instructionOf(page, "thinking_instructions")

  await page.goto(`/prompts/${projectId}/${refunds}/edit_base_prompt`)
  await expect(instruction).toHaveValue(REFUNDS, {
    timeout: FIRST_LOAD_TIMEOUT,
  })
  await followLink(page, `/prompts/${projectId}/${orders}/edit_base_prompt`)
  await expect.soft(instruction).toHaveValue(ORDERS)
  await expect.soft(thinking).toHaveValue(`Think first. ${ORDERS}`)

  await instruction.fill("Be brief about orders.")
  const accept = await refuse(page, "PATCH", TASK_PATH)
  await page.getByRole("button", { name: /^Save/ }).click()
  await expect(failure(page)).toBeVisible()
  await expect(instruction).toHaveValue("Be brief about orders.")
  expect([await api.task(refunds), await api.task(orders)]).toEqual(before)

  await accept()
  await page.getByRole("button", { name: /^Save/ }).click()
  await page.waitForURL(`/prompts/${projectId}/${orders}`)
  expect([await api.task(refunds), await api.task(orders)]).toEqual([
    before[0],
    { ...before[1], instruction: "Be brief about orders." },
  ])
})

test("Edit Task: a link to another task shows it, and saves or deletes only that", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  const api = projectApi(apiRequest, projectId)
  const refunds = await api.addTask("Refunds", REFUNDS)
  const orders = await api.addTask("Orders", ORDERS)
  const before = [await api.task(refunds), await api.task(orders)]
  const name = instructionOf(page, "task_name")
  const instruction = instructionOf(page, "task_instructions")
  const save = page.getByRole("button", { name: "Save Task" })

  await page.goto(`/settings/edit_task/${projectId}/${refunds}`)
  await expect(name).toHaveValue("Refunds", { timeout: FIRST_LOAD_TIMEOUT })
  await followLink(page, `/settings/edit_task/${projectId}/${orders}`)
  await expect.soft(name).toHaveValue("Orders")

  await instruction.fill("Be brief about orders.")
  const accept = await refuse(page, "PATCH", TASK_PATH)
  await save.click()
  await expect(failure(page)).toBeVisible()
  await expect(instruction).toHaveValue("Be brief about orders.")
  expect([await api.task(refunds), await api.task(orders)]).toEqual(before)

  await accept()
  await save.click()
  await expect(failure(page)).toHaveCount(0)
  await expect
    .poll(async () => [await api.task(refunds), await api.task(orders)])
    .toEqual([
      before[0],
      { ...before[1], instruction: "Be brief about orders." },
    ])

  await page.locator('button:has(img[src="/images/delete.svg"])').click()
  await page
    .locator("dialog[open]")
    .getByRole("button", { name: "Delete", exact: true })
    .click()
  await page.waitForURL("/setup/select_task")
  const left = await api.get<{ id: string }[]>("/tasks")
  const ids = left.map((task) => task.id)
  expect([ids.includes(refunds), ids.includes(orders)]).toEqual([true, false])
})

test("Clone Task: a link to another task copies that one", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  const api = projectApi(apiRequest, projectId)
  const refunds = await api.addTask("Refunds", REFUNDS)
  const orders = await api.addTask("Orders", ORDERS)
  const stored = async () =>
    (await api.get<{ name: string; instruction: string }[]>("/tasks"))
      .map((task) => `${task.name}: ${task.instruction}`)
      .sort()
  const before = await stored()
  const name = instructionOf(page, "task_name")
  const create = page.getByRole("button", { name: "Create Task" })

  await page.goto(`/settings/clone_task/${projectId}/${refunds}`)
  await expect(name).toHaveValue("Copy of Refunds", {
    timeout: FIRST_LOAD_TIMEOUT,
  })
  await followLink(page, `/settings/clone_task/${projectId}/${orders}`)
  await expect.soft(name).toHaveValue("Copy of Orders")

  const accept = await refuse(page, "POST", /\/api\/projects\/\d+\/tasks$/)
  await create.click()
  await expect(failure(page)).toBeVisible()
  expect(await stored()).toEqual(before)

  await accept()
  await create.click()
  await page.waitForURL("/run")
  expect(await stored()).toEqual(
    [`Copy of Orders: ${ORDERS}`, ...before].sort(),
  )
})

test("Clone Skill: a link to another skill copies that one", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  const api = projectApi(apiRequest, projectId)
  const addSkill = async (name: string, body: string) =>
    (await api.post("/skills", { name, description: `For ${name}.`, body })).id
  const refunds = await addSkill("refunds", REFUNDS)
  const orders = await addSkill("orders", ORDERS)
  const stored = async () => {
    const skills = await api.get<{ id: string; name: string }[]>("/skills")
    return await Promise.all(
      skills.map(async ({ id, name }) => {
        const path = `/skills/${id}/content`
        return `${name}: ${(await api.get<{ body: string }>(path)).body}`
      }),
    ).then((lines) => lines.sort())
  }
  const before = await stored()
  const name = instructionOf(page, "skill_name")
  const clone = page.getByRole("button", { name: /^Clone/ })

  await page.goto(`/skills/${projectId}/clone/${refunds}`)
  await expect(name).toHaveValue("copy-of-refunds", {
    timeout: FIRST_LOAD_TIMEOUT,
  })
  await followLink(page, `/skills/${projectId}/clone/${orders}`)
  await expect.soft(name).toHaveValue("copy-of-orders")

  const accept = await refuse(page, "POST", /\/api\/projects\/\d+\/skills$/)
  await clone.click()
  await expect(failure(page)).toBeVisible()
  expect(await stored()).toEqual(before)

  await accept()
  await clone.click()
  await page.waitForURL(/\/skills\/\d+\/\d+$/)
  expect(await stored()).toEqual([`copy-of-orders: ${ORDERS}`, ...before])
})

test("Create Run Config: a link to another task creates it for that task", async ({
  page,
  apiRequest,
  registeredUser,
  connectedMockProvider: { modelProviderName, modelName },
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  const api = projectApi(apiRequest, projectId)
  const refunds = await api.addTask("Refunds", REFUNDS)
  const orders = await api.addTask("Orders", ORDERS)
  const stored = async () => {
    const count = async (id: string) =>
      (await api.get<object[]>(`/tasks/${id}/run_configs`)).length
    return { refunds: await count(refunds), orders: await count(orders) }
  }
  const create = page.getByRole("button", { name: /^Create/ })
  const query = `?model=${encodeURIComponent(`${modelProviderName}/${modelName}`)}`

  await page.goto(`/run_configs/${projectId}/${refunds}/create${query}`)
  await expect(create).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  await followLink(page, `/run_configs/${projectId}/${orders}/create${query}`)
  await expect(create).toBeVisible()

  const accept = await refuse(page, "POST", /\/api\/.*\/run_configs$/)
  await create.click()
  await expect(failure(page)).toBeVisible()
  expect(await stored()).toEqual({ refunds: 0, orders: 0 })

  await accept()
  await create.click()
  await page.waitForURL(`/run_configs/${projectId}/${orders}`)
  expect(await stored()).toEqual({ refunds: 0, orders: 1 })
})

test("Run Configs: a link to another task doesn't keep the run config that was being cloned", async ({
  page,
  apiRequest,
  registeredUser,
  connectedMockProvider: { modelId, modelName, modelProviderName },
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  const api = projectApi(apiRequest, projectId)
  const refunds = await api.addTask("Refunds", REFUNDS)
  const orders = await api.addTask("Orders", ORDERS)
  const prompt = { name: "Refunds prompt", prompt: "Only refunds." }
  const { id } = await api.post(`/tasks/${refunds}/prompts`, prompt)
  const promptId = id.startsWith("id::") ? id : `id::${id}`
  await api.post(`/tasks/${refunds}/run_configs`, {
    name: "Refunds config",
    run_config_properties: {
      type: "kiln_agent",
      model_name: modelName,
      model_provider_name: modelProviderName,
      prompt_id: promptId,
      structured_output_mode: "default",
    },
  })
  /** Each run config's own copy of the task's prompt, or the ID of a saved one. */
  const stored = async (taskId: string) => {
    type Stored = {
      prompt: { prompt: string } | null
      run_config_properties: { prompt_id: string }
    }
    const configs = await api.get<Stored[]>(`/tasks/${taskId}/run_configs`)
    return configs.map(
      ({ prompt, run_config_properties }) =>
        prompt?.prompt ?? run_config_properties.prompt_id,
    )
  }
  const dialog = page.locator("dialog[open]")

  await page.goto(`/run_configs/${projectId}/${refunds}`)
  const row = page.locator("tbody tr", { hasText: "Refunds config" })
  await expect(row).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  await row.getByRole("button", { name: "More options" }).hover()
  await page.getByText("Clone", { exact: true }).click()
  await expect(dialog).toContainText("Clone Run Config")
  await expect(dialog).toContainText("Refunds prompt")
  await page.keyboard.press("Escape")

  await followLink(page, `/run_configs/${projectId}/${orders}`)
  await page.getByRole("button", { name: "Create Run Config" }).click()
  await expect(dialog).toContainText("Create Run Config")
  await expect.soft(dialog).not.toContainText("Refunds prompt")
  if ((await dialog.innerText()).includes("Select a model")) {
    await pick(page, "Model", modelId)
  }
  const create = dialog.getByRole("button", { name: /^Create/ })
  const accept = await refuse(page, "POST", /\/api\/.*\/run_configs$/)
  await create.click()
  await expect(failure(page)).toBeVisible()
  expect(await stored(orders)).toEqual([])

  await accept()
  await create.click()
  await expect(dialog).toHaveCount(0)
  expect(await stored(orders)).toEqual([expect.stringContaining(ORDERS)])
  expect(await stored(refunds)).toEqual([promptId])
})

/** Connects a project to a git branch, without any syncing. */
async function connectToGit(
  apiRequest: APIRequestContext,
  { id, path }: { id: string; path?: string },
  branch: string,
) {
  const resp = await apiRequest.post("/api/git_sync/save_config", {
    data: {
      project_id: id,
      project_path: "project.kiln",
      clone_path: dirname(path!),
      git_url: `https://git.example.com/${branch}.git`,
      branch,
      sync_mode: "manual",
      trusted: true,
      // The project is already in Kiln.
      remove_conflicting_id: true,
    },
  })
  expect(resp.ok(), `save_config: ${await resp.text()}`).toBeTruthy()
}

test("Edit Project: a link to another project shows its git sync, and disables only that", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project: refunds },
}) => {
  void registeredUser
  const added = await apiRequest.post("/api/projects", {
    data: { name: `Orders Project ${randomUUID().slice(0, 8)}` },
  })
  const orders = (await added.json()) as { id: string; path: string }
  await connectToGit(apiRequest, refunds, "refunds-branch")
  await connectToGit(apiRequest, orders, "orders-branch")
  const connected = async () => {
    const isConnected = async (id: string) =>
      (await apiRequest.get(`/api/git_sync/config/${id}`)).ok()
    return {
      refunds: await isConnected(refunds.id),
      orders: await isConnected(orders.id),
    }
  }
  const branch = (name: string) => page.getByText(name, { exact: true })
  const dialog = page.locator("dialog[open]")
  const disable = async () => {
    await page.getByRole("button", { name: "Disable" }).click()
    await dialog.getByRole("button", { name: "Delete" }).click()
  }

  await page.goto(`/settings/edit_project/${refunds.id}`)
  await expect(branch("refunds-branch")).toBeVisible({
    timeout: FIRST_LOAD_TIMEOUT,
  })
  await followLink(page, `/settings/edit_project/${orders.id}`)
  await expect.soft(branch("orders-branch")).toBeVisible()
  await expect.soft(branch("refunds-branch")).toHaveCount(0)

  const accept = await refuse(page, "DELETE", /\/api\/git_sync\/config\/\d+$/)
  await disable()
  await expect(dialog.getByText("Disk full")).toBeInViewport()
  expect(await connected()).toEqual({ refunds: true, orders: true })
  await dialog.getByRole("button", { name: "Close", exact: true }).click()
  await expect(dialog).toHaveCount(0)
  await expect(branch("orders-branch")).toBeVisible()

  await accept()
  await disable()
  await expect(branch("orders-branch")).toHaveCount(0)
  expect(await connected()).toEqual({ refunds: true, orders: false })
  await apiRequest.delete(`/api/delete_project/${orders.id}`)
})
