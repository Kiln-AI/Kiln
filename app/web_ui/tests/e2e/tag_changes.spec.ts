import type { APIRequestContext, Page } from "@playwright/test"
import { expect, test } from "./fixtures"
import {
  closeFailure,
  FIRST_LOAD_TIMEOUT,
  followLink,
  hold,
  openDatasetSlowly,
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

test("Dataset Run: a late answer about the rating of one conversation doesn't change the next one", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project },
}) => {
  void registeredUser
  const api = projectApi(apiRequest, project.id)
  const task = await api.post("/tasks", {
    name: "Chat",
    instruction: "Answer questions.",
    turn_mode: "multiturn",
  })
  const first = await seedRun(apiRequest, project.id, task.id, "Refunds")
  const second = await seedRun(apiRequest, project.id, task.id, "Orders")
  const opened = (href: string) =>
    page.getByText(href.split("/").at(-2)!, { exact: true })
  const star = (count: number) =>
    page.locator("input.mask-star-2").nth(count - 1)
  await page.goto(first.href)
  await expect(tag(page, "faq")).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  await expect(opened(first.href)).toBeVisible()

  const answer = await hold(page, "PATCH", RUN_PATH)
  await star(3).click()
  await followLink(page, second.href)
  await expect(opened(second.href)).toBeVisible()
  await answer()

  await page.waitForTimeout(300)
  await expect(opened(second.href)).toBeVisible()
  await expect(opened(first.href)).toHaveCount(0)
  await star(5).click()
  await expect.poll(second.rating).toBe(5)
  expect(await first.rating()).toBe(3)
})

const FEEDBACK = /\/api\/.*\/feedback$/

/** Two conversations without feedback, in a task of their own. */
async function seedConversations(
  apiRequest: APIRequestContext,
  projectId: string,
  page: Page,
) {
  const api = projectApi(apiRequest, projectId)
  const { id: taskId } = await api.post("/tasks", {
    name: "Chat",
    instruction: "Answer questions.",
    turn_mode: "multiturn",
  })
  type Conversation = { href: string }
  const idOf = ({ href }: Conversation) => href.split("/").at(-2)!
  const path = (run: Conversation) =>
    `/tasks/${taskId}/runs/${idOf(run)}/feedback`
  return {
    first: await seedRun(apiRequest, projectId, taskId, "Refunds"),
    second: await seedRun(apiRequest, projectId, taskId, "Orders"),
    /** The conversation's ID on the page, which doesn't show its input. */
    opened: (run: Conversation) => page.getByText(idOf(run), { exact: true }),
    post: (run: Conversation, feedback: string) =>
      api.post(path(run), { feedback, source: "run-page" }),
    stored: async (run: Conversation) =>
      (await api.get<{ feedback: string }[]>(path(run)))
        .map(({ feedback }) => feedback)
        .sort(),
  }
}

function feedbackDialog(page: Page) {
  const dialog = page.locator("dialog[open]")
  return {
    dialog,
    text: dialog.getByRole("textbox"),
    save: dialog.getByRole("button", { name: /^Save/ }),
    add: page.getByRole("button", { name: "Add Feedback" }),
  }
}

test("Dataset Run: feedback is saved on the run that it was written for, also after Back", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project },
}) => {
  void registeredUser
  const { first, second, opened, stored } = await seedConversations(
    apiRequest,
    project.id,
    page,
  )
  const { dialog, text, save, add } = feedbackDialog(page)

  await page.goto(first.href)
  await expect(opened(first)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  await followLink(page, second.href)
  await expect(opened(second)).toBeVisible()
  await add.click()
  await text.fill("About orders.")
  await page.goBack()
  await expect(opened(first)).toBeVisible()
  await expect(text).toHaveValue("About orders.")

  const accept = await refuse(page, "POST", FEEDBACK)
  await save.click()
  await expect(dialog.getByText("Disk full")).toBeVisible()
  await expect(text).toHaveValue("About orders.")
  expect([await stored(first), await stored(second)]).toEqual([[], []])

  await accept()
  await save.click()
  await expect(dialog).toHaveCount(0)
  expect([await stored(first), await stored(second)]).toEqual([
    [],
    ["About orders."],
  ])
  await page.waitForTimeout(300)
  await expect(page.getByText("About orders.")).toHaveCount(0)
  await page.goForward()
  await expect(opened(second)).toBeVisible()
  await expect(page.getByText("About orders.").first()).toBeVisible()

  // A late answer doesn't drop what's being written about the next one.
  await add.click()
  await text.fill("More about orders.")
  const answer = await hold(page, "POST", FEEDBACK)
  await save.click()
  await page.goBack()
  await expect(opened(first)).toBeVisible()
  await page.keyboard.press("Escape")
  await add.click()
  await text.fill("About refunds.")
  await answer()
  await page.waitForTimeout(300)
  await expect(text).toHaveValue("About refunds.")
  await save.click()
  await expect(dialog).toHaveCount(0)
  await expect(page.getByText("About refunds.").first()).toBeVisible()
  expect([await stored(first), await stored(second)]).toEqual([
    ["About refunds."],
    ["About orders.", "More about orders."],
  ])
})

test("Dataset Run: feedback that's closed while it saves isn't lost, whatever the answer is", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project },
}) => {
  void registeredUser
  const { first, second, opened, stored } = await seedConversations(
    apiRequest,
    project.id,
    page,
  )
  const { dialog, text, save, add } = feedbackDialog(page)

  await page.goto(first.href)
  await expect(opened(first)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  await followLink(page, second.href)
  await expect(opened(second)).toBeVisible()

  // Refused: the dialog comes back with the text.
  await add.click()
  await text.fill("About orders.")
  let answer = await hold(page, "POST", FEEDBACK, { refused: true })
  await save.click()
  await page.keyboard.press("Escape")
  await expect(dialog).toHaveCount(0)
  await answer()
  await expect(dialog.getByText("Disk full")).toBeVisible()
  await expect(text).toHaveValue("About orders.")

  // Saved: what's being written by then stays.
  answer = await hold(page, "POST", FEEDBACK)
  await save.click()
  await page.keyboard.press("Escape")
  await add.click()
  await text.fill("More about orders.")
  await answer()
  await page.waitForTimeout(300)
  await expect(text).toHaveValue("More about orders.")
  expect(await stored(second)).toEqual(["About orders."])

  // Refused after the dialog was opened for another run: that one has no error.
  answer = await hold(page, "POST", FEEDBACK, { refused: true })
  await save.click()
  await page.goBack()
  await expect(opened(first)).toBeVisible()
  await page.keyboard.press("Escape")
  await add.click()
  await text.fill("About refunds.")
  await answer()
  const failure = dialog.filter({ hasText: "Failed to Save Feedback" })
  await failure.getByRole("button", { name: "OK" }).click()
  await expect(dialog).toHaveCount(1)
  await expect(dialog.getByText("Disk full")).toHaveCount(0)
  await expect(text).toHaveValue("About refunds.")

  // Refused after the page was left.
  answer = await hold(page, "POST", FEEDBACK, { refused: true })
  await save.click()
  await page.keyboard.press("Escape")
  await followLink(page, "/settings")
  await answer()
  await closeFailure(page, "Failed to Save Feedback")
  expect([await stored(first), await stored(second)]).toEqual([
    [],
    ["About orders."],
  ])
})

test("Dataset Run: going to another run and back before its feedback has loaded shows the first run's", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project },
}) => {
  void registeredUser
  const { first, second, opened, post } = await seedConversations(
    apiRequest,
    project.id,
    page,
  )
  for (const [run, feedback] of [
    [first, "Note on refunds."],
    [second, "Note on orders."],
  ] as const)
    await post(run, feedback)
  const note = (text: string) => page.getByText(text).first()

  await page.goto(first.href)
  await expect(note("Note on refunds.")).toBeVisible({
    timeout: FIRST_LOAD_TIMEOUT,
  })
  const path = new RegExp(`/runs/${second.href.split("/").at(-2)}/feedback$`)
  const answer = await hold(page, "GET", path)
  await followLink(page, second.href)
  await expect(opened(second)).toBeVisible()
  await page.goBack()
  await expect(opened(first)).toBeVisible()
  await answer()
  await page.waitForTimeout(300)
  await expect(note("Note on refunds.")).toBeVisible()
  await expect(page.getByText("Note on orders.")).toHaveCount(0)
})

test("Dataset Run: feedback that can't be saved says so alone while a slow page opens", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project },
}) => {
  void registeredUser
  const { first, opened, stored } = await seedConversations(
    apiRequest,
    project.id,
    page,
  )
  const { dialog, text, save, add } = feedbackDialog(page)
  await page.goto(first.href)
  await expect(opened(first)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  await add.click()
  await text.fill("About refunds.")
  const answer = await hold(page, "POST", FEEDBACK, { refused: true })
  await save.click()
  await page.keyboard.press("Escape")
  const arrive = await openDatasetSlowly(page)
  await answer()
  await closeFailure(page, "Failed to Save Feedback")
  await arrive()
  await expect(dialog).toHaveCount(0)
  expect(await stored(first)).toEqual([])
})

test("Dataset Run: Ctrl+Enter in Add Feedback doesn't send the message behind it", async ({
  page,
  apiRequest,
  registeredUser,
  connectedMockProvider: { modelId },
  seededProjectWithTask: { project },
}) => {
  void registeredUser
  const { first, opened, stored } = await seedConversations(
    apiRequest,
    project.id,
    page,
  )
  const { dialog, text, add } = feedbackDialog(page)
  const sent: unknown[] = []
  await page.route(/\/api\/.*\/tasks\/\d+\/run$/, (route) => {
    sent.push(route.request().postDataJSON())
    return route.abort()
  })
  const message = page.getByPlaceholder("Write a message…")
  const submit = () => page.keyboard.press("ControlOrMeta+Enter")

  await page.goto(first.href)
  await expect(opened(first)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  await pick(page, "Model", modelId)
  await message.fill("And what about")
  await add.click()
  await text.fill("About refunds.")
  await submit()
  await expect(dialog).toHaveCount(0)
  expect(await stored(first)).toEqual(["About refunds."])
  await page.waitForTimeout(500)
  expect(sent).toEqual([])
  await expect(message).toHaveValue("And what about")

  // Without the dialog, the same keys send it.
  await message.press("ControlOrMeta+Enter")
  await expect.poll(() => sent.length).toBe(1)
})
