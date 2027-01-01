import type { Page } from "@playwright/test"
import { expect, test } from "./fixtures"
import { FIRST_LOAD_TIMEOUT, followLink, hold, refuse } from "./page_actions"
import { projectApi } from "./same_page_data"

// Kiln Pro's draft of a Data Guide is paid work. It's only deleted after a question
// that says what's lost with it.

const DRAFT = "Customers ask short questions."
const EXAMPLES = ["Where is my order?", "Can I return a gift?"]
const SOURCES = ["document", "csv"]
const RESULT = /\/api\/.*\/data_guide_job\/draft-job\/result$/
const PREVIEW = /\/api\/.*\/data_gen_guide_preview$/

const button = (page: Page, name: string | RegExp) =>
  page.getByRole("button", { name, exact: true })
const dialog = (page: Page) => page.locator("dialog[open]")
const failure = (page: Page) => page.getByText("Disk full")
const review = (page: Page) => button(page, "Save Without Verifying")
const examples = (page: Page) =>
  page.getByText(`${EXAMPLES.length} examples`, { exact: true })
/** What the setup says about where the examples came from. */
const tiles = async (page: Page) =>
  (await page.locator("button.stat-tile").allInnerTexts()).map((text) =>
    text.trim().replace(/\s+/g, " "),
  )

type Kiln = {
  page: Page
  mockKilnServer: import("./mock_kiln_server/client").MockKilnServerClient
  connectedMockProvider: { modelName: string; modelProviderName: string }
  project: { id: string }
  task: { id: string }
}

/** Leaves a finished draft in the browser, as if the person had come back later. */
async function seedDraft(
  { page, mockKilnServer, connectedMockProvider, project, task }: Kiln,
  examples = EXAMPLES,
  sources: string[] | undefined = SOURCES,
  status = "succeeded",
) {
  await mockKilnServer.queue({
    path: "/v1/jobs/data_guide_job/draft-job/result",
    body: { status: "succeeded", output: { draft_guide: DRAFT } },
    repeat: true,
  })
  const key = `data_guide_job_v1_${project.id}_${task.id}`
  const record = {
    job_id: "draft-job",
    project_id: project.id,
    task_id: task.id,
    status,
    input_examples: examples,
    input_sources: sources,
    run_config_properties: {
      type: "kiln_agent",
      model_name: connectedMockProvider.modelName,
      model_provider_name: connectedMockProvider.modelProviderName,
      prompt_id: "simple_prompt_builder",
      structured_output_mode: "default",
    },
    created_at: new Date().toISOString(),
  }
  await page.goto("/settings")
  await page.evaluate(
    ([key, value]) => localStorage.setItem(key, value),
    [key, JSON.stringify(record)],
  )
  const setup = `/generate/${project.id}/${task.id}/data_guide_setup_copilot`
  return {
    setup,
    /** The draft that the browser keeps. */
    kept: () =>
      page.evaluate((key) => {
        const record = localStorage.getItem(key)
        return record && (JSON.parse(record) as { job_id: string }).job_id
      }, key),
    keptSources: () =>
      page.evaluate((key) => {
        const record = localStorage.getItem(key)
        return (JSON.parse(record!) as { input_sources: string[] })
          .input_sources
      }, key),
  }
}

test("a Data Guide draft that can't be fetched is kept, and Retry opens it", async ({
  page,
  registeredUser,
  seededCopilotKey,
  mockKilnServer,
  connectedMockProvider,
  seededProjectWithTask,
}) => {
  void registeredUser
  void seededCopilotKey
  const { setup, kept } = await seedDraft({
    page,
    mockKilnServer,
    connectedMockProvider,
    ...seededProjectWithTask,
  })
  const accept = await refuse(page, "GET", RESULT)
  await page.goto(`${setup}/draft-job`)
  await expect(failure(page)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })

  // The question says what's lost, and Cancel loses nothing.
  await button(page, "Back to Setup").click()
  await expect(dialog(page)).toContainText("Discard Draft?")
  await expect(dialog(page)).toContainText(
    "Your finished draft will be deleted. Your examples are kept.",
  )
  expect(await kept()).toBe("draft-job")
  await dialog(page).getByRole("button", { name: "Cancel" }).click()
  await expect(failure(page)).toBeVisible()
  expect(await kept()).toBe("draft-job")

  await button(page, "Retry").click()
  await expect(failure(page)).toBeVisible()
  await accept()
  await button(page, "Retry").click()
  await expect(review(page)).toBeVisible()
  await expect(page.getByText(DRAFT).first()).toBeVisible()
  await expect(page).toHaveURL(setup)
})

test("a Data Guide draft that is discarded leaves its examples in the setup, and a new draft can be made", async ({
  page,
  registeredUser,
  seededCopilotKey,
  mockKilnServer,
  connectedMockProvider,
  seededProjectWithTask,
}) => {
  void registeredUser
  void seededCopilotKey
  const { setup, kept, keptSources } = await seedDraft({
    page,
    mockKilnServer,
    connectedMockProvider,
    ...seededProjectWithTask,
  })
  const accept = await refuse(page, "GET", RESULT)
  await page.goto(`${setup}/draft-job`)
  await expect(failure(page)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })

  // The setup can't open either: nothing is lost yet.
  await mockKilnServer.queue({
    path: "/v1/verify_api_key",
    status: 500,
    repeat: true,
  })
  await button(page, "Back to Setup").click()
  await dialog(page).getByRole("button", { name: "Discard Draft" }).click()
  const checkFailed = page.getByText(/couldn't check your login \(HTTP 500\)/)
  await expect(checkFailed).toBeVisible()
  expect(await kept()).toBe("draft-job")

  await mockKilnServer.reset()
  await button(page, "Retry").click()
  await expect(examples(page)).toBeVisible()
  expect(await tiles(page)).toEqual([
    "1 Document",
    "0 From Dataset",
    "CSV 1 CSV Imports",
  ])
  expect(await kept()).toBeNull()
  await accept()

  await button(page, /^Continue/).click()
  await page.waitForURL(`**${setup}/mock-job`)
  const { requests } = await mockKilnServer.state()
  const start = requests.filter(({ path }) => path.endsWith("/start"))
  expect(start.map(({ body }) => body)).toEqual([
    expect.objectContaining({ input_examples: EXAMPLES }),
  ])
  expect(await kept()).toBe("mock-job")
  expect(await keptSources()).toEqual(SOURCES)
})

test("a Data Guide draft from before Kiln kept the examples' sources doesn't count them as none", async ({
  page,
  registeredUser,
  seededCopilotKey,
  mockKilnServer,
  connectedMockProvider,
  seededProjectWithTask,
}) => {
  void registeredUser
  void seededCopilotKey
  const { setup } = await seedDraft(
    { page, mockKilnServer, connectedMockProvider, ...seededProjectWithTask },
    EXAMPLES,
    [],
  )
  await page.goto(`${setup}?discard_draft=draft-job`)
  await expect(examples(page)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  expect(await tiles(page)).toContain("2 Manual Entries")
})

test("Set Up Data Guide can be left while it starts a draft, and doesn't pull anyone back", async ({
  page,
  registeredUser,
  seededCopilotKey,
  mockKilnServer,
  connectedMockProvider,
  seededProjectWithTask,
}) => {
  void registeredUser
  void seededCopilotKey
  const { setup, kept } = await seedDraft({
    page,
    mockKilnServer,
    connectedMockProvider,
    ...seededProjectWithTask,
  })
  await page.goto(`${setup}?discard_draft=draft-job`)
  await expect(examples(page)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  const answer = await hold(page, "POST", /\/data_guide_job\/start$/)
  await button(page, /^Continue/).click()
  await followLink(page, "/settings")
  await answer()
  await page.waitForTimeout(1000)
  await expect(page).toHaveURL("/settings")
  expect(await kept()).toBe("mock-job")
})

test("Restart Data Guide Setup asks before it deletes a draft whose examples failed, and keeps the person's examples", async ({
  page,
  registeredUser,
  seededCopilotKey,
  mockKilnServer,
  connectedMockProvider,
  seededProjectWithTask,
}) => {
  void registeredUser
  void seededCopilotKey
  const { setup, kept } = await seedDraft({
    page,
    mockKilnServer,
    connectedMockProvider,
    ...seededProjectWithTask,
  })
  await refuse(page, "POST", PREVIEW)
  await page.goto(setup)
  await expect(failure(page)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })

  const restart = button(page, "Restart Data Guide Setup")
  await restart.click()
  await expect(dialog(page)).toContainText("Discard Draft?")
  await expect(dialog(page)).toContainText(
    "Your finished draft will be deleted. Your examples are kept.",
  )
  await dialog(page).getByRole("button", { name: "Cancel" }).click()
  await expect(dialog(page)).toHaveCount(0)
  await expect(page.getByText(DRAFT).first()).toBeVisible()
  expect(await kept()).toBe("draft-job")

  await restart.click()
  await dialog(page).getByRole("button", { name: "Discard Draft" }).click()
  await expect(examples(page)).toBeVisible()
  expect(await tiles(page)).toEqual([
    "1 Document",
    "0 From Dataset",
    "CSV 1 CSV Imports",
  ])
  expect(await kept()).toBeNull()
})

test("Restart Data Guide Setup names all that a review loses, and Cancel keeps it", async ({
  page,
  registeredUser,
  seededCopilotKey,
  mockKilnServer,
  connectedMockProvider,
  seededProjectWithTask,
}) => {
  void registeredUser
  void seededCopilotKey
  const { setup, kept } = await seedDraft({
    page,
    mockKilnServer,
    connectedMockProvider,
    ...seededProjectWithTask,
  })
  await page.route(PREVIEW, (route) =>
    route.fulfill({
      json: [{ input: "When do you open?" }, { input: "Do you ship abroad?" }],
    }),
  )
  await page.goto(setup)
  const realistic = button(page, "Realistic")
  await expect(realistic).toHaveCount(2, { timeout: FIRST_LOAD_TIMEOUT })
  const restart = button(page, "Restart Data Guide Setup")
  const asks = async (text: string) => {
    await restart.click()
    await expect(dialog(page).locator("p")).toHaveText(text)
  }
  const cancel = () =>
    dialog(page).getByRole("button", { name: "Cancel" }).click()

  await asks("Your finished draft and your examples will be deleted.")
  await cancel()
  await realistic.first().click()
  await asks(
    "Your finished draft, your examples, and your ratings will be deleted.",
  )
  await cancel()
  await expect(dialog(page)).toHaveCount(0)
  await expect(realistic.first()).toHaveClass(/btn-secondary/)
  expect(await kept()).toBe("draft-job")

  await restart.click()
  await dialog(page).getByRole("button", { name: "Discard Draft" }).click()
  await expect(button(page, "Add Inputs")).toBeVisible()
  await expect(examples(page)).toHaveCount(0)
  expect(await kept()).toBeNull()
})

test("Restart Data Guide Setup doesn't name examples that were too large to keep", async ({
  page,
  registeredUser,
  seededCopilotKey,
  mockKilnServer,
  connectedMockProvider,
  seededProjectWithTask,
}) => {
  void registeredUser
  void seededCopilotKey
  const { setup } = await seedDraft(
    { page, mockKilnServer, connectedMockProvider, ...seededProjectWithTask },
    [],
  )
  const accept = await refuse(page, "POST", PREVIEW)
  await page.goto(setup)
  await expect(failure(page)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  const restart = button(page, "Restart Data Guide Setup")
  await restart.click()
  await expect(dialog(page).locator("p")).toHaveText(
    "Your finished draft will be deleted. Your examples aren't kept.",
  )
  await dialog(page).getByRole("button", { name: "Cancel" }).click()

  await accept()
  await page.route(PREVIEW, (route) =>
    route.fulfill({ json: [{ input: "When do you open?" }] }),
  )
  await page.getByRole("button", { name: /^Regenerate Examples/ }).click()
  await expect(button(page, "Realistic")).toBeVisible()
  await restart.click()
  await expect(dialog(page).locator("p")).toHaveText(
    "Your finished draft will be deleted.",
  )
})

test("a Data Guide draft whose examples were too large to keep says that they're lost", async ({
  page,
  registeredUser,
  seededCopilotKey,
  mockKilnServer,
  connectedMockProvider,
  seededProjectWithTask,
}) => {
  void registeredUser
  void seededCopilotKey
  const { setup } = await seedDraft(
    { page, mockKilnServer, connectedMockProvider, ...seededProjectWithTask },
    [],
  )
  await refuse(page, "GET", RESULT)
  await page.goto(`${setup}/draft-job`)
  await expect(failure(page)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  await button(page, "Back to Setup").click()
  await expect(dialog(page)).toContainText(
    "Your finished draft will be deleted. Your examples aren't kept.",
  )
})

test("Set Up Data Guide doesn't pull anyone back who left while it fetched the draft", async ({
  page,
  registeredUser,
  seededCopilotKey,
  mockKilnServer,
  connectedMockProvider,
  seededProjectWithTask,
}) => {
  void registeredUser
  void seededCopilotKey
  const { setup, kept } = await seedDraft({
    page,
    mockKilnServer,
    connectedMockProvider,
    ...seededProjectWithTask,
  })
  let fail = () => {}
  const held = new Promise<void>((resolve) => (fail = resolve))
  await page.route(RESULT, async (route) => {
    await held
    await route.fulfill({ status: 500, json: { message: "Disk full" } })
  })
  const asked = page.waitForRequest(RESULT)
  await page.goto(setup)
  await asked
  await followLink(page, "/settings")
  fail()
  await page.waitForTimeout(1000)
  await expect(page).toHaveURL("/settings")
  expect(await kept()).toBe("draft-job")
})

test("Set Up Data Guide of another task doesn't pull anyone back who left while it loaded the task", async ({
  page,
  apiRequest,
  registeredUser,
  seededCopilotKey,
  mockKilnServer,
  connectedMockProvider,
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  void seededCopilotKey
  const other = await projectApi(apiRequest, project.id).addTask(
    "Orders",
    "Answer.",
  )
  const { setup } = await seedDraft(
    {
      page,
      mockKilnServer,
      connectedMockProvider,
      project,
      task: { ...task, id: other },
    },
    EXAMPLES,
    SOURCES,
    "running",
  )
  await page.goto(`/dataset/${project.id}/${task.id}`)
  await expect(
    page.getByRole("link", { name: "Dataset", exact: true }),
  ).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  await page.waitForLoadState("networkidle")
  const path = new RegExp(`/api/projects/${project.id}/tasks/${other}$`)
  const answer = await hold(page, "GET", path)
  const asked = page.waitForRequest(path)
  await followLink(page, setup)
  await asked
  await followLink(page, "/settings")
  await answer()
  await page.waitForTimeout(1000)
  await expect(page).toHaveURL("/settings")
})

// The second address stays behind in the history when an earlier draft had failed.
for (const search of ["", "?draft_failed=1"]) {
  test(`Set Up Data Guide${search} keeps a finished draft that can't be fetched, and Retry opens it`, async ({
    page,
    registeredUser,
    seededCopilotKey,
    mockKilnServer,
    connectedMockProvider,
    seededProjectWithTask,
  }) => {
    void registeredUser
    void seededCopilotKey
    const { setup, kept } = await seedDraft({
      page,
      mockKilnServer,
      connectedMockProvider,
      ...seededProjectWithTask,
    })
    const accept = await refuse(page, "GET", RESULT)
    await page.goto(`${setup}${search}`)
    await expect(button(page, "Back to Setup")).toBeVisible({
      timeout: FIRST_LOAD_TIMEOUT,
    })
    await expect(failure(page)).toBeVisible()
    expect(await kept()).toBe("draft-job")

    await accept()
    await button(page, "Retry").click()
    await expect(review(page)).toBeVisible()
    await expect(page.getByText(DRAFT).first()).toBeVisible()
  })

  test(`Set Up Data Guide${search} opens a finished draft`, async ({
    page,
    registeredUser,
    seededCopilotKey,
    mockKilnServer,
    connectedMockProvider,
    seededProjectWithTask,
  }) => {
    void registeredUser
    void seededCopilotKey
    const { setup } = await seedDraft({
      page,
      mockKilnServer,
      connectedMockProvider,
      ...seededProjectWithTask,
    })
    await page.goto(`${setup}${search}`)
    await expect(review(page)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
    await expect(page.getByText(DRAFT).first()).toBeVisible()
  })
}
