import type { APIRequestContext, Page } from "@playwright/test"
import { expect, test } from "./fixtures"
import { FIRST_LOAD_TIMEOUT, refuse } from "./page_actions"

/** From the oldest to the newest. Every second one has the tag `shown`. */
const ITEMS = [
  { name: "First", tags: ["shown"] },
  { name: "Second", tags: ["other"] },
  { name: "Third", tags: ["shown"] },
  { name: "Fourth", tags: ["other"] },
  { name: "Fifth", tags: ["shown"] },
]

const rows = (page: Page) => page.locator("tbody tr")
const row = (page: Page, name: string) => rows(page).filter({ hasText: name })
const selected = (page: Page, count: number) =>
  page.getByText(`${count} selected`, { exact: true })
const dialog = (page: Page) => page.locator("dialog[open]")

/** Selects from one row to another, as a person does it: click, then Shift-click. */
async function selectRange(page: Page, from: string, to: string) {
  await page.getByRole("button", { name: "Select", exact: true }).click()
  await row(page, from).click()
  await expect(selected(page, 1)).toBeVisible()
  await row(page, to).click({ modifiers: ["Shift"] })
}

async function openDelete(page: Page, title: string) {
  await page.getByRole("button", { name: "delete", exact: true }).click()
  await expect(dialog(page)).toContainText(title)
  return dialog(page).getByRole("button", { name: "Delete", exact: true })
}

async function seedRuns(
  apiRequest: APIRequestContext,
  projectId: string,
  taskId: string,
) {
  const url = `/api/projects/${projectId}/tasks/${taskId}`
  for (const { name, tags } of ITEMS) {
    const resp = await apiRequest.post(`${url}/runs`, {
      data: {
        input: `${name} question`,
        output: "A sample answer.",
        tags,
        model_name: "gpt_4o",
        model_provider: "openai",
        adapter_name: "manual",
      },
    })
    expect(resp.ok(), `POST /runs: ${await resp.text()}`).toBeTruthy()
  }
  /** The runs the server has, by the first word of their input. */
  return async () => {
    const resp = await apiRequest.get(`${url}/runs_summaries`)
    const runs = (await resp.json()) as { input_preview: string }[]
    return runs.map((run) => run.input_preview.split(" ")[0]).sort()
  }
}

type SeededDocument = { id: string; friendly_name: string }

async function seedDocuments(apiRequest: APIRequestContext, projectId: string) {
  const url = `/api/projects/${projectId}/documents`
  const ids: Record<string, string> = {}
  for (const { name, tags } of ITEMS) {
    const resp = await apiRequest.post(`${url}/bulk`, {
      multipart: {
        files: {
          name: `${name}.txt`,
          mimeType: "text/plain",
          buffer: Buffer.from(`${name} document`),
        },
        tags: tags[0],
      },
    })
    expect(resp.ok(), `POST /documents/bulk: ${await resp.text()}`).toBeTruthy()
    const { created_documents } = (await resp.json()) as {
      created_documents: SeededDocument[]
    }
    ids[name] = created_documents[0].id
  }
  /** The documents the server has, by name. */
  async function stored() {
    const documents = (await (
      await apiRequest.get(url)
    ).json()) as SeededDocument[]
    return Object.keys(ids)
      .filter((name) => documents.some(({ id }) => id === ids[name]))
      .sort()
  }
  return { ids, stored }
}

for (const [from, to] of [
  ["Fifth", "First"],
  ["First", "Fifth"],
]) {
  test(`Dataset: Shift-click from ${from} to ${to} selects and deletes only the runs that the filter shows`, async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask,
  }) => {
    void registeredUser
    const { project, task } = seededProjectWithTask
    const stored = await seedRuns(apiRequest, project.id, task.id)
    await page.goto(`/dataset/${project.id}/${task.id}?tags=shown`)
    await expect(rows(page)).toHaveCount(3, { timeout: FIRST_LOAD_TIMEOUT })

    await selectRange(page, from, to)
    await expect(selected(page, 3)).toBeVisible()
    await (await openDelete(page, "Delete 3 Runs")).click()
    await expect(dialog(page)).toHaveCount(0)
    await expect(page.getByText("Nothing matches this filter.")).toBeVisible()
    expect(await stored()).toEqual(["Fourth", "Second"])
  })
}

test("Dataset: without a filter, Shift-click selects and deletes every run in between", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask,
}) => {
  void registeredUser
  const { project, task } = seededProjectWithTask
  const stored = await seedRuns(apiRequest, project.id, task.id)
  await page.goto(`/dataset/${project.id}/${task.id}`)
  await expect(rows(page)).toHaveCount(5, { timeout: FIRST_LOAD_TIMEOUT })

  await selectRange(page, "Fourth", "Second")
  await expect(selected(page, 3)).toBeVisible()
  await (await openDelete(page, "Delete 3 Runs")).click()
  await expect(rows(page)).toHaveCount(2)
  expect(await stored()).toEqual(["Fifth", "First"])
})

test("Dataset: runs that can't be deleted stay, and the page says why", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask,
}) => {
  void registeredUser
  const { project, task } = seededProjectWithTask
  const stored = await seedRuns(apiRequest, project.id, task.id)
  await page.goto(`/dataset/${project.id}/${task.id}?tags=shown`)
  await expect(rows(page)).toHaveCount(3, { timeout: FIRST_LOAD_TIMEOUT })

  const accept = await refuse(
    page,
    "POST",
    /\/api\/projects\/\d+\/tasks\/\d+\/runs\/delete$/,
  )
  await selectRange(page, "Fifth", "First")
  await (await openDelete(page, "Delete 3 Runs")).click()
  await expect(dialog(page)).toContainText("Disk full")
  await dialog(page).getByRole("button", { name: "Close", exact: true }).click()
  await expect(rows(page)).toHaveCount(3)
  expect(await stored()).toHaveLength(5)

  await accept()
  await selectRange(page, "Fifth", "First")
  await (await openDelete(page, "Delete 3 Runs")).click()
  await expect(page.getByText("Nothing matches this filter.")).toBeVisible()
  expect(await stored()).toEqual(["Fourth", "Second"])
})

test("Document Library: Shift-click selects and deletes only the documents that the filter shows", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask,
}) => {
  void registeredUser
  const { project } = seededProjectWithTask
  const { stored } = await seedDocuments(apiRequest, project.id)
  await page.goto(`/docs/library/${project.id}?tags=shown`)
  await expect(rows(page)).toHaveCount(3, { timeout: FIRST_LOAD_TIMEOUT })

  await selectRange(page, "Fifth", "First")
  await expect(selected(page, 3)).toBeVisible()
  await (await openDelete(page, "Delete 3 Documents")).click()
  await expect(dialog(page)).toHaveCount(0)
  await expect(rows(page)).toHaveCount(0)
  expect(await stored()).toEqual(["Fourth", "Second"])
})

test("Document Library: without a filter, Shift-click selects and deletes every document in between", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask,
}) => {
  void registeredUser
  const { project } = seededProjectWithTask
  const { stored } = await seedDocuments(apiRequest, project.id)
  await page.goto(`/docs/library/${project.id}`)
  await expect(rows(page)).toHaveCount(5, { timeout: FIRST_LOAD_TIMEOUT })

  await selectRange(page, "Second", "Fourth")
  await expect(selected(page, 3)).toBeVisible()
  await (await openDelete(page, "Delete 3 Documents")).click()
  await expect(rows(page)).toHaveCount(2)
  expect(await stored()).toEqual(["Fifth", "First"])
})

test("Document Library: documents that can't be deleted stay, and the page says why", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask,
}) => {
  void registeredUser
  const { project } = seededProjectWithTask
  const { ids, stored } = await seedDocuments(apiRequest, project.id)
  await page.goto(`/docs/library/${project.id}?tags=shown`)
  await expect(rows(page)).toHaveCount(3, { timeout: FIRST_LOAD_TIMEOUT })
  await selectRange(page, "Fifth", "First")

  // Someone else deletes the first one of the selection, so the server refuses
  // the whole list.
  const resp = await apiRequest.delete(
    `/api/projects/${project.id}/documents/${ids["Fifth"]}`,
  )
  expect(resp.ok()).toBeTruthy()
  await (await openDelete(page, "Delete 3 Documents")).click()
  await expect(dialog(page)).toContainText("Document not found")
  await dialog(page).getByRole("button", { name: "Close", exact: true }).click()
  await expect(rows(page)).toHaveCount(2)
  expect(await stored()).toEqual(["First", "Fourth", "Second", "Third"])
})
