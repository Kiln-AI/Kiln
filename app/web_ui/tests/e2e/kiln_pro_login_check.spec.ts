import type { APIRequestContext, Page } from "@playwright/test"
import { expect, test } from "./fixtures"
import type { MockKilnQueuedResponse } from "./mock_kiln_server/client"
import {
  FIRST_LOAD_TIMEOUT,
  followLink,
  hold,
  openDatasetSlowly,
} from "./page_actions"

// Kiln Pro's pages check the login first. A check that fails says nothing about it,
// so they show why and offer Retry. Only a clear no leads to "Connect Kiln Pro".

const CHECK = /\/api\/provider\/verify_kiln_copilot_api_key$/
const KILN_SERVER_CHECK = "/v1/verify_api_key"
const UNREACHABLE =
  "Couldn't reach the Kiln server. Check your connection and try again."

type Ids = { project: string; task: string }

const retry = (page: Page) =>
  page.getByRole("button", { name: "Retry", exact: true })
const connect = (page: Page) =>
  page.getByRole("heading", { name: "Connect Kiln Pro" })
/** What the Assistant panel beside the page shows, and what Kiln remembers of it. */
const chat = (page: Page) => page.getByRole("textbox", { name: "Chat message" })
const logIn = (page: Page) => page.getByRole("link", { name: "Log In to Kiln" })
const remembered = (page: Page) =>
  page.evaluate(() => localStorage.getItem("kiln_copilot_connected"))
const synth = ({ project, task }: Ids) => `/generate/${project}/${task}/synth`

const PLACES = [
  {
    name: "Set Up Data Guide",
    path: ({ project, task }: Ids) =>
      `/generate/${project}/${task}/data_guide_setup_copilot`,
    auth: "/generate/data_guide_pro_auth",
    ready: (page: Page) => page.getByRole("button", { name: "Add Inputs" }),
  },
  {
    name: "Generate Synthetic Data Batch",
    path: (ids: Ids) =>
      `${synth(ids)}?reason=fine_tune&splits=fine_tune_data%3A1&guide=skip&batch=pro`,
    auth: "/generate/synth_data_pro_auth",
    ready: (page: Page) =>
      page.getByRole("heading", { name: "Generate Synthetic Data Batch" }),
  },
  {
    name: "Create Eval",
    path: ({ project, task }: Ids) =>
      `/specs/${project}/${task}/select_template`,
    auth: "/specs/pro_auth",
    ready: (page: Page) => page.locator("#eval_description"),
  },
  {
    name: "Assistant",
    path: () => "/assistant",
    auth: "/assistant/pro_auth",
    ready: (page: Page) => page.getByRole("textbox", { name: "Chat message" }),
  },
]

async function hasStoredKey(apiRequest: APIRequestContext) {
  const settings = await (await apiRequest.get("/api/settings")).json()
  return Boolean(settings["kiln_copilot_api_key"])
}

const failures: {
  problem: string
  answer: Omit<MockKilnQueuedResponse, "path">
  message: string
}[] = [
  { problem: "can't be reached", answer: { drop: true }, message: UNREACHABLE },
  {
    problem: "answers with an error",
    answer: { status: 500 },
    message:
      "The Kiln server couldn't check your login (HTTP 500). Try again later.",
  },
  {
    problem: "takes too long",
    answer: { delayMs: 12_000 },
    message: UNREACHABLE,
  },
]

// The first two check the login themselves, before they show anything.
for (const { name, path, auth, ready } of PLACES.slice(0, 2)) {
  for (const { problem, answer, message } of failures) {
    test(`${name} says why, and opens with Retry, when Kiln's server ${problem}`, async ({
      page,
      apiRequest,
      registeredUser,
      seededProjectWithTask: { project, task },
      seededCopilotKey,
      mockKilnServer,
    }) => {
      test.slow()
      void registeredUser
      void seededCopilotKey
      const href = path({ project: project.id, task: task.id })
      await mockKilnServer.queue({
        path: KILN_SERVER_CHECK,
        repeat: true,
        ...answer,
      })
      const error = page.getByText(message, { exact: true })

      await page.goto(href)
      await expect(error).toBeVisible({ timeout: 2 * FIRST_LOAD_TIMEOUT })
      await expect(page).toHaveURL(href)
      await expect(connect(page)).toHaveCount(0)
      if (!answer.delayMs) {
        await retry(page).click()
        await expect(error).toBeVisible()
        await expect(page).toHaveURL(href)
      }
      expect(await hasStoredKey(apiRequest)).toBe(true)
      expect(await remembered(page)).toBeNull()

      await mockKilnServer.reset()
      await retry(page).click()
      await expect(ready(page)).toBeVisible()
      await expect(error).toHaveCount(0)
      await expect(page).toHaveURL(href)
      await expect(chat(page)).toBeVisible()
      await expect(logIn(page)).toHaveCount(0)
      expect(await remembered(page)).toBe("true")
    })
  }

  test(`${name} leads to the login when Kiln's server rejects the key`, async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask: { project, task },
    seededCopilotKey,
    mockKilnServer,
  }) => {
    void registeredUser
    void seededCopilotKey
    await mockKilnServer.queue({
      path: KILN_SERVER_CHECK,
      repeat: true,
      status: 401,
    })
    await page.goto(path({ project: project.id, task: task.id }))
    await expect(connect(page)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
    await expect(page).toHaveURL(auth)
    expect(await hasStoredKey(apiRequest)).toBe(false)
  })
}

for (const { name, path, auth, ready } of PLACES) {
  test(`The login page of ${name} says why its check failed, and Retry leads on to a page that's open`, async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask: { project, task },
    seededCopilotKey,
    mockKilnServer,
  }) => {
    void registeredUser
    void seededCopilotKey
    const href = path({ project: project.id, task: task.id })
    if (name === "Generate Synthetic Data Batch") {
      // The login page leads back to the session that was started here, and to
      // the question about a Data Guide first if the task has none.
      const guide = await apiRequest.post(
        `/api/projects/${project.id}/tasks/${task.id}/data_gen_guide`,
        { data: { guide: "Short questions.", source: "manual" } },
      )
      expect(guide.ok()).toBeTruthy()
      await page.goto(href)
      await expect(ready(page)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
    }
    await mockKilnServer.queue({
      path: KILN_SERVER_CHECK,
      repeat: true,
      drop: true,
    })
    const error = page.getByText(UNREACHABLE, { exact: true })
    await page.goto(auth)
    await expect(error).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
    await expect(
      page.getByRole("heading", { name: "Couldn't Check Your Login" }),
    ).toBeVisible()
    await expect(connect(page)).toHaveCount(0)
    await retry(page).click()
    await expect(error).toBeVisible()
    expect(await hasStoredKey(apiRequest)).toBe(true)

    await mockKilnServer.reset()
    await retry(page).click()
    const { pathname } = new URL(href, page.url())
    await page.waitForURL((url) => url.pathname === pathname)
    await expect(ready(page)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  })

  test(`The login page of ${name} asks a person who isn't logged in to connect, also after a failed check`, async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask,
    seededCopilotKey,
    mockKilnServer,
  }) => {
    void registeredUser
    void seededProjectWithTask
    void seededCopilotKey
    // Kiln still has a key, but it no longer works.
    await mockKilnServer.queue({
      path: KILN_SERVER_CHECK,
      repeat: true,
      drop: true,
    })
    await page.goto(auth)
    await expect(page.getByText(UNREACHABLE)).toBeVisible({
      timeout: FIRST_LOAD_TIMEOUT,
    })
    await mockKilnServer.reset()
    await mockKilnServer.queue({
      path: KILN_SERVER_CHECK,
      repeat: true,
      status: 401,
    })
    await retry(page).click()
    await expect(connect(page)).toBeVisible()
    await expect(
      page.getByRole("button", { name: "Connect", exact: true }),
    ).toBeEnabled()
    expect(await hasStoredKey(apiRequest)).toBe(false)

    // Without a key, there's nothing to check, so being offline doesn't matter.
    await mockKilnServer.reset()
    await mockKilnServer.queue({
      path: KILN_SERVER_CHECK,
      repeat: true,
      drop: true,
    })
    await page.reload()
    await expect(connect(page)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
    await expect(retry(page)).toHaveCount(0)
  })
}

for (const { name, path, accepted } of [
  ...PLACES.slice(0, 2).map(({ name, path }) => ({
    name,
    path,
    // A page leads to the login, and the login page to what's behind it.
    accepted: false,
  })),
  {
    name: "The login page",
    path: () => "/generate/data_guide_pro_auth",
    accepted: true,
  },
]) {
  for (const slowly of [false, true]) {
    test(`${name} doesn't pull anyone back who left it ${slowly ? "for a page that's slow to open" : "while it checked the login"}`, async ({
      page,
      registeredUser,
      seededProjectWithTask: { project, task },
      seededCopilotKey,
      mockKilnServer,
    }) => {
      void registeredUser
      void seededCopilotKey
      if (!accepted) {
        await mockKilnServer.queue({
          path: KILN_SERVER_CHECK,
          repeat: true,
          status: 401,
        })
      }
      let checks = 0
      page.on("request", (request) => {
        if (CHECK.test(request.url())) checks++
      })
      const answer = await hold(page, "GET", CHECK)
      await page.goto(path({ project: project.id, task: task.id }))
      // The Assistant panel asks too.
      await expect
        .poll(() => checks, { timeout: FIRST_LOAD_TIMEOUT })
        .toBeGreaterThan(1)
      if (slowly) {
        const open = await openDatasetSlowly(page)
        await answer()
        await page.waitForTimeout(1000)
        await open()
        await page.waitForTimeout(500)
        await expect(page).toHaveURL(/\/dataset\/\d+\/\d+$/)
      } else {
        await followLink(page, "/settings")
        await answer()
        await page.waitForTimeout(1000)
        await expect(page).toHaveURL("/settings")
      }
    })
  }
}
