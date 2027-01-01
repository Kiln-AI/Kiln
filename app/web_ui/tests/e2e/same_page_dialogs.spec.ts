import type { APIRequestContext, Page } from "@playwright/test"
import { expect, test } from "./fixtures"
import { FIRST_LOAD_TIMEOUT, followLink, refuse } from "./page_actions"
import { ORDERS, projectApi, REFUNDS } from "./same_page_data"

// A dialog that asks about deleting one thing must not stay open when the page
// moves on to another one: the answer would delete that. One that's closed must
// not take what's typed on the page.

type Things = {
  /** What the page shows for each of the two. */
  names: [string, string]
  hrefs: [string, string]
  path: (index: number) => RegExp
  /** The names of the ones the server has. */
  stored: () => Promise<string[]>
  openDialog: (page: Page) => Promise<void>
  /** Where the page goes after deleting. */
  after: RegExp
}

const deleteButton = (page: Page) =>
  page.locator('button:has(img[src="/images/delete.svg"]):visible')
const dialog = (page: Page) => page.locator("dialog[open]")

async function openThroughEdit(page: Page) {
  await page.getByRole("button", { name: "Edit", exact: true }).click()
  await dialog(page).getByRole("button", { name: "Delete" }).click()
}

async function documents(
  apiRequest: APIRequestContext,
  projectId: string,
): Promise<Things> {
  const url = `/api/projects/${projectId}/documents`
  const add = async (name: string) => {
    const resp = await apiRequest.post(`${url}/bulk`, {
      multipart: {
        files: {
          name: `${name}.txt`,
          mimeType: "text/plain",
          buffer: Buffer.from(`${name} document`),
        },
      },
    })
    expect(resp.ok(), `POST /documents/bulk: ${await resp.text()}`).toBeTruthy()
    const { created_documents } = (await resp.json()) as {
      created_documents: { id: string }[]
    }
    return created_documents[0].id
  }
  const ids = [await add("Refunds"), await add("Orders")]
  const api = projectApi(apiRequest, projectId)
  return {
    names: ["Refunds.txt", "Orders.txt"],
    hrefs: [
      `/docs/library/${projectId}/${ids[0]}`,
      `/docs/library/${projectId}/${ids[1]}`,
    ],
    path: (index) => new RegExp(`/api/.*/documents/${ids[index]}$`),
    stored: async () =>
      (await api.get<{ friendly_name: string }[]>("/documents"))
        .map((document) => document.friendly_name)
        .sort(),
    openDialog: (page) => deleteButton(page).click(),
    after: /\/docs\/library\/\d+$/,
  }
}

async function prompts(
  apiRequest: APIRequestContext,
  projectId: string,
  taskId: string,
): Promise<Things> {
  const api = projectApi(apiRequest, projectId)
  const add = async (name: string) =>
    (await api.post(`/tasks/${taskId}/prompts`, { name, prompt: name })).id
  const ids = [await add("Refunds prompt"), await add("Orders prompt")].map(
    (id) => (id.startsWith("id::") ? id : `id::${id}`),
  )
  const href = (id: string) =>
    `/prompts/${projectId}/${taskId}/saved/${encodeURIComponent(id)}`
  return {
    names: ["Refunds prompt", "Orders prompt"],
    hrefs: [href(ids[0]), href(ids[1])],
    path: (index) =>
      new RegExp(`/api/.*/prompts/${ids[index].replace("::", "(::|%3A%3A)")}$`),
    stored: async () =>
      (
        await api.get<{ prompts: { id: string; name: string }[] }>(
          `/tasks/${taskId}/prompts`,
        )
      ).prompts
        .filter((prompt) => ids.includes(prompt.id))
        .map((prompt) => prompt.name)
        .sort(),
    openDialog: openThroughEdit,
    after: /\/prompts\//,
  }
}

async function evals(
  apiRequest: APIRequestContext,
  projectId: string,
  taskId: string,
): Promise<Things> {
  const api = projectApi(apiRequest, projectId)
  const add = async (name: string) =>
    (
      await api.post(`/tasks/${taskId}/create_evaluator`, {
        name,
        evaluation_data_type: "final_answer",
      })
    ).id
  const ids = [await add("Refunds eval"), await add("Orders eval")]
  const href = (id: string) => `/specs/${projectId}/${taskId}/legacy/${id}`
  return {
    names: ["Refunds eval", "Orders eval"],
    hrefs: [href(ids[0]), href(ids[1])],
    path: (index) => new RegExp(`/api/.*/evals/${ids[index]}$`),
    stored: async () =>
      (
        await api.get<{ evals: { name: string }[] }>(`/tasks/${taskId}/evals`)
      ).evals
        .map((evaluator) => evaluator.name)
        .sort(),
    openDialog: openThroughEdit,
    after: /\/specs\/\d+\/\d+$/,
  }
}

for (const { page_name, seed } of [
  { page_name: "Document", seed: documents },
  { page_name: "Saved Prompt", seed: prompts },
  { page_name: "Eval", seed: evals },
]) {
  test(`${page_name}: Back closes the Delete dialog, and doesn't delete the one before`, async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask: { project, task },
  }) => {
    void registeredUser
    const things = await seed(apiRequest, project.id, task.id)
    const both = [...things.names].sort()
    const shown = (index: number) => page.getByText(things.names[index]).first()
    const confirm = dialog(page).getByRole("button", {
      name: "Delete",
      exact: true,
    })

    await page.goto(things.hrefs[0])
    await expect(shown(0)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
    await followLink(page, things.hrefs[1])
    await expect(shown(1)).toBeVisible()
    await things.openDialog(page)
    await expect(confirm).toBeVisible()
    await page.goBack()
    await expect(shown(0)).toBeVisible()
    await expect.soft(dialog(page)).toHaveCount(0)
    if (await confirm.isVisible()) await confirm.click()
    await page.waitForTimeout(500)
    expect(await things.stored()).toEqual(both)

    await things.openDialog(page)
    const accept = await refuse(page, "DELETE", things.path(0))
    await confirm.click()
    await expect(page.getByText("Disk full")).toBeVisible()
    expect(await things.stored()).toEqual(both)
    await dialog(page).getByRole("button", { name: "Close dialog" }).click()

    await accept()
    await things.openDialog(page)
    await confirm.click()
    await expect.poll(things.stored).toEqual([things.names[1]])
    await page.waitForURL(things.after)
  })
}

test("Eval: the closed Edit dialog doesn't take what's typed, and the open one does", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  const api = projectApi(apiRequest, project.id)
  const add = async (name: string) =>
    (
      await api.post(`/tasks/${task.id}/specs`, {
        name,
        definition: REFUNDS,
        properties: {
          spec_type: "desired_behaviour",
          desired_behaviour_description: REFUNDS,
        },
        tags: [],
      })
    ).id
  const ids = [await add("Refunds eval"), await add("Orders eval")]
  const href = (index: number) =>
    `/specs/${project.id}/${task.id}/${ids[index]}`
  const stored = async () =>
    (await api.get<{ name: string }[]>(`/tasks/${task.id}/specs`))
      .map(({ name }) => name)
      .sort()
  const name = page.locator("#name")
  const failure = dialog(page).getByText("Disk full")

  await page.goto(href(0))
  await expect(page.getByText("Refunds eval").first()).toBeVisible({
    timeout: FIRST_LOAD_TIMEOUT,
  })
  await followLink(page, href(1))
  await expect(page.getByText("Orders eval").first()).toBeVisible()
  await page.keyboard.type("Typed")
  await page.keyboard.press("ControlOrMeta+Enter")
  await page.waitForTimeout(1000)
  await expect.soft(name).toHaveValue("Orders eval")
  expect(await stored()).toEqual(["Orders eval", "Refunds eval"])

  await page.getByRole("button", { name: "Edit", exact: true }).click()
  await expect(name).toBeFocused()
  await page.keyboard.press("End")
  await page.keyboard.type(" 2")
  const accept = await refuse(page, "PATCH", /\/api\/.*\/specs\/\d+$/)
  await page.keyboard.press("ControlOrMeta+Enter")
  await expect(failure).toBeVisible()
  await expect(name).toHaveValue("Orders eval 2")
  expect(await stored()).toEqual(["Orders eval", "Refunds eval"])

  await accept()
  await page.keyboard.press("ControlOrMeta+Enter")
  await expect.poll(stored).toEqual(["Orders eval 2", "Refunds eval"])
  await expect(page.getByText("Orders eval 2").first()).toBeVisible()
})

test("a form on the page still takes the focus, and saves with Ctrl+Enter", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project },
}) => {
  void registeredUser
  const api = projectApi(apiRequest, project.id)
  const id = await api.addTask("Orders", ORDERS)
  const name = page.locator("#task_name")

  await page.goto(`/settings/edit_task/${project.id}/${id}`)
  await expect(name).toBeFocused({ timeout: FIRST_LOAD_TIMEOUT })
  await page.keyboard.press("End")
  await page.keyboard.type(" 2")
  const accept = await refuse(page, "PATCH", /\/api\/.*\/tasks?\/\d+$/)
  await page.keyboard.press("ControlOrMeta+Enter")
  await expect(page.getByText("Disk full")).toBeVisible()
  expect((await api.task(id)).name).toBe("Orders")

  await accept()
  await page.keyboard.press("ControlOrMeta+Enter")
  await expect.poll(async () => (await api.task(id)).name).toBe("Orders 2")
})

test("Set Up Data Guide: the closed Generation Settings dialog in its form doesn't take the focus", async ({
  page,
  registeredUser,
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  await page.goto(`/generate/${project.id}/${task.id}/data_guide_setup`)
  await expect(page.getByRole("button", { name: "+ Add Example" })).toBeVisible(
    { timeout: FIRST_LOAD_TIMEOUT },
  )
  await page.waitForLoadState("networkidle")
  await expect(page.locator("dialog:not([open]) :focus")).toHaveCount(0)
})
