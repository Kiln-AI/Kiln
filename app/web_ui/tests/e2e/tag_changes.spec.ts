import type { APIRequestContext, Page } from "@playwright/test"
import { expect, test } from "./fixtures"
import {
  FIRST_LOAD_TIMEOUT,
  followLink,
  hold,
  pick,
  refuse,
} from "./page_actions"
import { projectApi } from "./same_page_data"

const TAGS = ["faq", "policies"]
const DOCUMENT_PATH = /\/api\/projects\/\d+\/documents\/\d+$/

async function seedDocument(
  apiRequest: APIRequestContext,
  projectId: string,
  name: string,
) {
  const url = `/api/projects/${projectId}/documents`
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
  const id = created_documents[0].id
  const tagged = await apiRequest.patch(`${url}/${id}`, {
    data: { tags: TAGS },
  })
  expect(tagged.ok(), `PATCH tags: ${await tagged.text()}`).toBeTruthy()
  /** The tags the server has for this document. */
  const stored = async () => {
    const document = (await (await apiRequest.get(`${url}/${id}`)).json()) as {
      tags: string[]
    }
    return document.tags.sort()
  }
  return { id, stored }
}

const tag = (page: Page, name: string) =>
  page.locator(".badge").filter({ hasText: name })
const shown = (page: Page) =>
  page.locator(".badge span").filter({ hasText: /\S/ }).allTextContents()
const error = (page: Page) => page.getByText("Disk full")

async function openDocument(page: Page, projectId: string, id: string) {
  await page.goto(`/docs/library/${projectId}/${id}`)
  await expect(tag(page, "faq")).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
}

async function addTag(page: Page, name: string) {
  await page.getByRole("button", { name: "＋" }).click()
  await page.getByPlaceholder("Add a tag").fill(name)
  await page.keyboard.press("Enter")
}

const removeTag = (page: Page, name: string) =>
  tag(page, name).getByRole("button", { name: "✕" }).click()

test("Document: a tag that is added, and one that is removed, are still so after a reload", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask,
}) => {
  void registeredUser
  const { project } = seededProjectWithTask
  const { id, stored } = await seedDocument(apiRequest, project.id, "Refunds")
  await openDocument(page, project.id, id)

  await addTag(page, "reviewed")
  await expect(tag(page, "reviewed")).toBeVisible()
  await expect.poll(stored).toEqual(["faq", "policies", "reviewed"])
  await removeTag(page, "policies")
  await expect(tag(page, "policies")).toHaveCount(0)
  await expect.poll(stored).toEqual(["faq", "reviewed"])

  await page.reload()
  await expect(tag(page, "faq")).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  expect(await shown(page)).toEqual(["faq", "reviewed"])
})

test("Document: a tag that can't be removed or added isn't shown as if it was, and the page says why", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask,
}) => {
  void registeredUser
  const { project } = seededProjectWithTask
  const { id, stored } = await seedDocument(apiRequest, project.id, "Refunds")
  await openDocument(page, project.id, id)

  const accept = await refuse(page, "PATCH", DOCUMENT_PATH)
  await removeTag(page, "policies")
  await expect(error(page)).toBeVisible()
  await expect.poll(() => shown(page)).toEqual(TAGS)
  await addTag(page, "reviewed")
  await expect(error(page)).toBeVisible()
  await expect.poll(() => shown(page)).toEqual(TAGS)
  expect(await stored()).toEqual(TAGS)

  await accept()
  await removeTag(page, "policies")
  await expect(error(page)).toHaveCount(0)
  await expect.poll(() => shown(page)).toEqual(["faq"])
  await addTag(page, "reviewed")
  await expect.poll(() => shown(page)).toEqual(["faq", "reviewed"])
  await expect.poll(stored).toEqual(["faq", "reviewed"])
})

test("Document: a late answer about the tags of one document doesn't change the next one", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask,
}) => {
  void registeredUser
  const { project } = seededProjectWithTask
  const first = await seedDocument(apiRequest, project.id, "Refunds")
  const second = await seedDocument(apiRequest, project.id, "Shipping")
  await openDocument(page, project.id, second.id)
  await followLink(page, `/docs/library/${project.id}/${first.id}`)
  await expect(page.getByText("Refunds.txt").first()).toBeVisible()

  const answer = await hold(page, "PATCH", DOCUMENT_PATH)
  await removeTag(page, "policies")
  await expect.poll(first.stored).toEqual(["faq"])
  await followLink(page, `/docs/library/${project.id}/${second.id}`)
  await expect(page.getByText("Shipping.txt").first()).toBeVisible()
  await answer()

  await page.waitForTimeout(300)
  await expect(page.getByText("Shipping.txt").first()).toBeVisible()
  await expect(page.getByText("Refunds.txt")).toHaveCount(0)
  expect(await shown(page)).toEqual(TAGS)
  expect(await second.stored()).toEqual(TAGS)
})

const RUN_PATH = /\/api\/projects\/\d+\/tasks\/\d+\/runs\/\d+$/

/** Adds a run with TAGS. */
async function seedRun(
  apiRequest: APIRequestContext,
  projectId: string,
  taskId: string,
  input: string,
) {
  const api = projectApi(apiRequest, projectId)
  const { id } = await api.post(`/tasks/${taskId}/runs`, {
    input,
    output: "A sample answer.",
    model_name: "gpt_4o",
    model_provider: "openai",
    adapter_name: "manual",
    tags: TAGS,
  })
  return {
    href: `/dataset/${projectId}/${taskId}/${id}/run`,
    stored: async () =>
      (
        await api.get<{ tags: string[] }>(`/tasks/${taskId}/runs/${id}`)
      ).tags.sort(),
    rating: async () =>
      (
        await api.get<{ output: { rating: { value: number } | null } }>(
          `/tasks/${taskId}/runs/${id}`,
        )
      ).output.rating?.value ?? null,
  }
}

/** Fails to change the tags, then changes them. */
async function changeTags(
  page: Page,
  before: string[],
  stored: () => Promise<string[]>,
) {
  const removed = before[0]
  const after = [...before.slice(1), "reviewed"].sort()
  await expect.poll(() => shown(page)).toEqual(before)

  const accept = await refuse(page, "PATCH", RUN_PATH)
  await removeTag(page, removed)
  await expect(error(page)).toBeVisible()
  await expect.poll(() => shown(page)).toEqual(before)
  await addTag(page, "reviewed")
  await expect(error(page)).toBeVisible()
  await expect.poll(() => shown(page)).toEqual(before)
  expect(await stored()).toEqual(before)

  await accept()
  await removeTag(page, removed)
  await expect(tag(page, removed)).toHaveCount(0)
  await expect(error(page)).toHaveCount(0)
  await addTag(page, "reviewed")
  await expect.poll(() => shown(page)).toEqual(after)
  await expect.poll(stored).toEqual(after)
}

test("Dataset Run: a tag that can't be removed or added isn't shown as if it was, and the page says why", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  const run = await seedRun(apiRequest, project.id, task.id, "Ask about faq.")
  await page.goto(run.href)
  await expect(tag(page, "faq")).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  await changeTags(page, TAGS, run.stored)

  await page.reload()
  await expect(tag(page, "reviewed")).toBeVisible({
    timeout: FIRST_LOAD_TIMEOUT,
  })
  expect(await shown(page)).toEqual(["policies", "reviewed"])
})

test("Run: a tag that can't be removed or added isn't shown as if it was, and the page says why", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project, task },
  connectedMockProvider: { modelId },
  mockInferenceProvider,
}) => {
  void registeredUser
  await mockInferenceProvider.queue({ content: "Within 30 days." })
  await page.goto("/run")
  const input = page.getByRole("textbox", { name: "Plaintext Input" })
  await expect(input).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  await input.fill("When can I return a book?")
  await pick(page, "Model", modelId)
  await page.getByRole("button", { name: /^Run/ }).click()
  await expect(page.getByText("Within 30 days.").first()).toBeVisible()

  const api = projectApi(apiRequest, project.id)
  const stored = async () => {
    const [run] = await api.get<{ tags: string[] }[]>(`/tasks/${task.id}/runs`)
    return run.tags.sort()
  }
  await changeTags(page, await stored(), stored)
})

test("Dataset Run: a late answer about the tags of one run doesn't change the next one", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  const seed = (input: string) =>
    seedRun(apiRequest, project.id, task.id, input)
  const first = await seed("Ask about refunds.")
  const second = await seed("Ask about orders.")
  const input = (text: string) => page.getByText(text).first()
  await page.goto(second.href)
  await expect(input("Ask about orders.")).toBeVisible({
    timeout: FIRST_LOAD_TIMEOUT,
  })
  await followLink(page, first.href)
  await expect(input("Ask about refunds.")).toBeVisible()

  const answer = await hold(page, "PATCH", RUN_PATH)
  await removeTag(page, "policies")
  await expect(tag(page, "policies")).toHaveCount(0)
  await expect.poll(first.stored).toEqual(["faq"])
  await followLink(page, second.href)
  await expect(input("Ask about orders.")).toBeVisible()
  await answer()

  await page.waitForTimeout(300)
  await expect(input("Ask about orders.")).toBeVisible()
  await expect(page.getByText("Ask about refunds.")).toHaveCount(0)
  expect(await shown(page)).toEqual(TAGS)
  expect(await second.stored()).toEqual(TAGS)
})
