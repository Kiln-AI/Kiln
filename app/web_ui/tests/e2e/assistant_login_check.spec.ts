import type { APIRequestContext, Page } from "@playwright/test"
import { expect, test } from "./fixtures"
import type { MockKilnQueuedResponse } from "./mock_kiln_server/client"
import { FIRST_LOAD_TIMEOUT } from "./page_actions"

const CHECK = "/api/provider/verify_kiln_copilot_api_key"
const KILN_SERVER_CHECK = "/v1/verify_api_key"

const chat = (page: Page) => page.getByRole("textbox", { name: "Chat message" })
const logIn = (page: Page) => page.getByRole("link", { name: "Log In to Kiln" })
const remembered = (page: Page) =>
  page.evaluate(() => localStorage.getItem("kiln_copilot_connected"))

/** Loads a page, and waits until its login check has ended. */
async function load(page: Page, path: string) {
  const check_ended = Promise.race([
    page.waitForEvent("requestfinished", {
      predicate: (request) => request.url().includes(CHECK),
      timeout: FIRST_LOAD_TIMEOUT,
    }),
    page.waitForEvent("requestfailed", {
      predicate: (request) => request.url().includes(CHECK),
      timeout: FIRST_LOAD_TIMEOUT,
    }),
  ])
  await page.goto(path)
  await check_ended
}

/** The Assistant's own page, and a page that has it in the side panel. */
function places(project: { id: string }, task: { id: string }) {
  return ["/assistant", `/run_configs/${project.id}/${task.id}`]
}

async function hasStoredKey(apiRequest: APIRequestContext) {
  const settings = await (await apiRequest.get("/api/settings")).json()
  return Boolean(settings["kiln_copilot_api_key"])
}

test("the Assistant shows its chat to a person who is logged in", async ({
  page,
  registeredUser,
  seededProjectWithTask,
  seededCopilotKey,
  mockKilnServer,
}) => {
  void registeredUser
  void seededCopilotKey
  void mockKilnServer
  const { project, task } = seededProjectWithTask
  for (const place of places(project, task)) {
    await load(page, place)
    await expect(chat(page)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
    await expect(logIn(page)).toHaveCount(0)
  }
  expect(await remembered(page)).toBe("true")
})

for (const status of [401, 403]) {
  test(`the Assistant asks for the login when Kiln's server rejects the key with ${status}, and remembers it`, async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask,
    seededCopilotKey,
    mockKilnServer,
  }) => {
    void registeredUser
    void seededCopilotKey
    const { project, task } = seededProjectWithTask
    await load(page, "/assistant")
    await expect(chat(page)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })

    await mockKilnServer.queue({ path: KILN_SERVER_CHECK, status })
    await load(page, "/assistant")
    await expect(logIn(page)).toBeVisible()
    await expect(chat(page)).toHaveCount(0)
    expect(await remembered(page)).toBe("false")
    expect(await hasStoredKey(apiRequest)).toBe(false)

    // The mock accepts every key again, but there's none left to send.
    for (const place of places(project, task)) {
      await load(page, place)
      await expect(logIn(page)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
      await expect(chat(page)).toHaveCount(0)
    }
  })
}

const failures: {
  name: string
  answer: Omit<MockKilnQueuedResponse, "path">
  message: string
}[] = [
  {
    name: "answers with an error",
    answer: { status: 500 },
    message:
      "The Kiln server couldn't check your login (HTTP 500). Try again later.",
  },
  {
    name: "can't be reached",
    answer: { drop: true },
    message:
      "Couldn't reach the Kiln server. Check your connection and try again.",
  },
  {
    name: "takes too long",
    answer: { delayMs: 12_000 },
    message:
      "Couldn't reach the Kiln server. Check your connection and try again.",
  },
]

for (const { name, answer, message } of failures) {
  test(`the Assistant keeps its chat when Kiln's server ${name}, and recovers`, async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask,
    seededCopilotKey,
    mockKilnServer,
  }) => {
    test.slow()
    void registeredUser
    void seededCopilotKey
    const { project, task } = seededProjectWithTask
    await load(page, "/assistant")
    await expect(chat(page)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })

    await mockKilnServer.queue({
      path: KILN_SERVER_CHECK,
      repeat: true,
      ...answer,
    })
    // Twice, because a wrong answer from the first check shows at once on the
    // second load.
    for (const place of [...places(project, task), "/assistant"]) {
      await load(page, place)
      await expect(chat(page)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
      await expect(logIn(page)).toHaveCount(0)
      expect(await remembered(page)).toBe("true")
    }

    const response = await apiRequest.get(CHECK)
    expect(response.status()).toBe(502)
    expect(await response.json()).toEqual({ message })
    expect(await hasStoredKey(apiRequest)).toBe(true)

    await mockKilnServer.reset()
    await load(page, "/assistant")
    await expect(chat(page)).toBeVisible()

    await mockKilnServer.queue({ path: KILN_SERVER_CHECK, status: 401 })
    await load(page, "/assistant")
    await expect(logIn(page)).toBeVisible()
  })
}
