import type { Page } from "@playwright/test"
import { expect, test } from "./fixtures"
import type { MockProviderClient } from "./mock_provider/client"
import {
  FIRST_LOAD_TIMEOUT,
  followLink,
  hold,
  pick,
  refuse,
} from "./page_actions"
import { ORDERS, projectApi, REFUNDS } from "./same_page_data"

// A link that leads to the same page with another ID: what the page loaded for the
// first ID must not be shown, or saved, for the second.

type Api = ReturnType<typeof projectApi>
type Tasks = { refunds: string; orders: string }

const failure = (page: Page) => page.getByText("Disk full")
const dialog = (page: Page) => page.locator("dialog[open]")
const button = (page: Page, name: string | RegExp) =>
  page.getByRole("button", { name, exact: true })

const GUIDE = /\/api\/projects\/\d+\/tasks\/\d+\/data_gen_guide$/

test.beforeEach(({ page }) => {
  // A changed form asks before it's left.
  page.on("dialog", (dialog) => dialog.accept())
})

async function seedTasks(api: Api): Promise<Tasks> {
  const refunds = await api.addTask("Refunds", REFUNDS)
  const orders = await api.addTask("Orders", ORDERS)
  return { refunds, orders }
}

/** The data guide of each task on the server. */
async function guides(api: Api, tasks: Tasks) {
  const read = async (id: string) =>
    (await api.get<{ guide: string } | null>(`/tasks/${id}/data_gen_guide`))
      ?.guide ?? null
  return {
    refunds: await read(tasks.refunds),
    orders: await read(tasks.orders),
  }
}

const guideAbout = (what: string) =>
  `# Reference Inputs\n\n## Example 1\n\`\`\`input\nAsk about ${what}.\n\`\`\``

async function seedGuides(api: Api, tasks: Tasks) {
  for (const [what, id] of Object.entries(tasks)) {
    await api.post(`/tasks/${id}/data_gen_guide`, { guide: guideAbout(what) })
  }
}

test("Data Guide: a link to another task shows its guide, and saves only that", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  const api = projectApi(apiRequest, projectId)
  const tasks = await seedTasks(api)
  await seedGuides(api, tasks)
  const before = await guides(api, tasks)
  const href = (id: string) => `/generate/${projectId}/${id}/data_guide`
  const text = page.locator("#edit_guide_text")

  await page.goto(href(tasks.refunds))
  await expect(page.getByText("Ask about refunds.").first()).toBeVisible({
    timeout: FIRST_LOAD_TIMEOUT,
  })
  await followLink(page, href(tasks.orders))
  await expect.soft(page.getByText("Ask about orders.").first()).toBeVisible()

  const accept = await refuse(page, "DELETE", GUIDE)
  await page.locator('button:has(img[src="/images/delete.svg"])').click()
  await dialog(page).getByRole("button", { name: "Delete" }).click()
  await expect(failure(page)).toBeVisible()
  expect(await guides(api, tasks)).toEqual(before)
  await dialog(page).getByRole("button", { name: "Close dialog" }).click()
  await accept()

  await button(page, "Edit").click()
  await page.getByText("Edit Manually", { exact: true }).click()
  await text.press("ControlOrMeta+End")
  await text.pressSequentially("\nBe brief.")
  await button(page, "Save Without Verifying").click()
  await expect(page.getByText("Be brief.").first()).toBeVisible()
  expect(await guides(api, tasks)).toEqual({
    refunds: before.refunds,
    orders: `${before.orders}\nBe brief.`,
  })
})

const example = (page: Page) => page.locator("#example_input")

/** Lets the mock provider's model answer with these inputs. */
async function chooseModel(
  page: Page,
  provider: MockProviderClient,
  input: string,
) {
  for (let i = 0; i < 5; i++) {
    const content = JSON.stringify({ generated_samples: [input] })
    await provider.queue({ content })
  }
  const model = dialog(page).getByRole("listbox", {
    name: "Model",
    exact: true,
  })
  await model.click()
  await dialog(page).getByRole("option", { name: "mock / mock-chat" }).click()
}

test("Refine Data Guide: a link to another task doesn't keep the first one's guide", async ({
  page,
  apiRequest,
  registeredUser,
  connectedMockProvider,
  mockInferenceProvider,
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  void connectedMockProvider
  const api = projectApi(apiRequest, projectId)
  const tasks = await seedTasks(api)
  await seedGuides(api, tasks)
  const before = await guides(api, tasks)
  const href = (id: string) => `/generate/${projectId}/${id}/data_guide`
  const review = async (input: string) => {
    await button(page, "Edit").click()
    await page.getByText("Review & Refine", { exact: true }).click()
    await chooseModel(page, mockInferenceProvider, input)
    await button(page, "Continue").click()
    await expect(page.getByText(input).first()).toBeVisible()
  }

  await page.goto(href(tasks.refunds))
  await expect(button(page, "Edit")).toBeVisible({
    timeout: FIRST_LOAD_TIMEOUT,
  })
  await review("A refund that came late.")
  // Nothing was sent to review for the second task, so its guide opens.
  await followLink(page, `${href(tasks.orders)}/refine`, href(tasks.orders))
  await expect(page.getByText("Ask about orders.").first()).toBeVisible()
  await expect(page.getByText("A refund that came late.")).toHaveCount(0)

  await review("An order that came late.")
  // Its whole title is covered by the checkbox that opens it.
  await page.getByText("Preview Data Guide").click({ force: true })
  await button(page, "Edit").click()
  await page.locator("#edit_guide_text").fill(`${before.orders}\nBe brief.`)
  await dialog(page).getByRole("button", { name: "Save", exact: true }).click()
  const accept = await refuse(page, "POST", GUIDE)
  await button(page, "Save Without Refining Further").click()
  await expect(failure(page)).toBeVisible()
  expect(await guides(api, tasks)).toEqual(before)

  await accept()
  await button(page, "Save Without Refining Further").click()
  await page.waitForURL((url) => url.pathname === href(tasks.orders))
  expect(await guides(api, tasks)).toEqual({
    refunds: before.refunds,
    orders: `${before.orders}\nBe brief.`,
  })
})

test("Set Up Data Guide: a link to another task doesn't keep the first one's examples", async ({
  page,
  apiRequest,
  registeredUser,
  connectedMockProvider,
  mockInferenceProvider,
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  void connectedMockProvider
  const api = projectApi(apiRequest, projectId)
  const tasks = await seedTasks(api)
  const href = (id: string) => `/generate/${projectId}/${id}/data_guide_setup`
  const add = async (input: string) => {
    await button(page, "+ Add Example").click()
    await example(page).fill(input)
    await button(page, "Add").click()
    await expect(page.getByText(input).first()).toBeVisible()
  }

  await page.goto(href(tasks.refunds))
  await expect(button(page, "+ Add Example")).toBeVisible({
    timeout: FIRST_LOAD_TIMEOUT,
  })
  await add("Ask about refunds.")
  await followLink(page, href(tasks.orders))
  await expect.soft(page.getByText("No example inputs")).toBeVisible()

  await add("Ask about orders.")
  await button(page, /Missing model selection|mock-chat/).click()
  await chooseModel(page, mockInferenceProvider, "An order that came late.")
  await button(page, "Done").click()
  await button(page, /^Continue/).click()
  await expect(page.getByText("An order that came late.")).toBeVisible()

  const accept = await refuse(page, "POST", GUIDE)
  await button(page, "Save Without Refining Further").click()
  await expect(failure(page)).toBeVisible()
  expect(await guides(api, tasks)).toEqual({ refunds: null, orders: null })

  await accept()
  await button(page, "Save Without Refining Further").click()
  await expect(page.getByText("Data Guide Saved")).toBeVisible()
  expect(await guides(api, tasks)).toEqual({
    refunds: null,
    orders: guideAbout("orders"),
  })
})

test("Set Up Data Guide with Kiln Pro: a link to another task doesn't keep the first one's examples", async ({
  page,
  apiRequest,
  registeredUser,
  seededCopilotKey,
  mockKilnServer,
  connectedMockProvider,
  mockInferenceProvider,
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  void seededCopilotKey
  void connectedMockProvider
  const api = projectApi(apiRequest, projectId)
  const tasks = await seedTasks(api)
  const href = (id: string) =>
    `/generate/${projectId}/${id}/data_guide_setup_copilot`
  const START = "/v1/jobs/data_guide_job/start"
  const sent = async () =>
    (await mockKilnServer.state()).requests
      .filter((request) => request.path === START)
      .map((request) => request.body as { input_examples: string[] })
      .map((body) => body.input_examples)
  const add = async (input: string) => {
    await button(page, /^Add (Inputs|Examples)$/).click()
    await page.getByText("CSV Import", { exact: true }).click()
    await dialog(page)
      .locator('input[type="file"]')
      .setInputFiles({
        name: "inputs.csv",
        mimeType: "text/csv",
        buffer: Buffer.from(input),
      })
    await button(page, "Import").click()
  }

  await page.goto(href(tasks.refunds))
  await expect(button(page, "Add Inputs")).toBeVisible({
    timeout: FIRST_LOAD_TIMEOUT,
  })
  await add("Ask about refunds.")
  await expect(page.getByText("1 example", { exact: true })).toBeVisible()
  await followLink(page, href(tasks.orders))
  await expect.soft(page.getByText("1 example", { exact: true })).toHaveCount(0)

  await add("Ask about orders.")
  await button(page, /Missing model selection|mock-chat/).click()
  await chooseModel(page, mockInferenceProvider, "An order that came late.")
  await button(page, "Done").click()
  await mockKilnServer.queue({
    path: START,
    status: 500,
    body: { message: "Disk full" },
  })
  await button(page, /^Continue/).click()
  await expect(failure(page)).toBeVisible()

  await button(page, /^Continue/).click()
  await page.waitForURL("**/data_guide_setup_copilot/mock-job*")
  expect(await sent()).toEqual([["Ask about orders."], ["Ask about orders."]])
})

test("Data Guide draft from Kiln Pro: a link to another task's draft reviews and saves that one", async ({
  page,
  apiRequest,
  registeredUser,
  seededCopilotKey,
  mockKilnServer,
  connectedMockProvider: { modelName, modelProviderName },
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  void seededCopilotKey
  const api = projectApi(apiRequest, projectId)
  const tasks = await seedTasks(api)
  const jobs = Object.entries(tasks).map(([what, task_id]) => ({
    job_id: `${what}-job`,
    project_id: projectId,
    task_id,
    status: "succeeded",
    input_examples: [`Ask about ${what}.`],
    run_config_properties: {
      type: "kiln_agent",
      model_name: modelName,
      model_provider_name: modelProviderName,
      prompt_id: "simple_prompt_builder",
      structured_output_mode: "default",
    },
    created_at: new Date().toISOString(),
  }))
  for (const what of Object.keys(tasks)) {
    await mockKilnServer.queue({
      path: `/v1/jobs/data_guide_job/${what}-job/result`,
      body: { status: "succeeded", output: { draft_guide: guideAbout(what) } },
      repeat: true,
    })
  }
  const setup = (id: string) =>
    `/generate/${projectId}/${id}/data_guide_setup_copilot`
  const result = (what: string) =>
    new RegExp(`/api/.*/data_guide_job/${what}-job/result$`)

  await page.goto(`/dataset/${projectId}/${tasks.refunds}`)
  await page.evaluate((jobs) => {
    for (const job of jobs) {
      const key = `data_guide_job_v1_${job.project_id}_${job.task_id}`
      localStorage.setItem(key, JSON.stringify(job))
    }
  }, jobs)

  const answer = await hold(page, "GET", result("refunds"))
  const asked = page.waitForRequest(result("refunds"))
  await page.goto(`${setup(tasks.refunds)}/refunds-job`)
  await asked
  const acceptResult = await refuse(page, "GET", result("orders"))
  await followLink(page, `${setup(tasks.orders)}/orders-job`)
  await expect.soft(failure(page)).toBeVisible()

  // The first task's draft arrives late, and doesn't lead back to its review.
  await answer()
  await page.waitForTimeout(1000)
  await expect.soft(failure(page)).toBeVisible()
  await expect(page.getByText("Ask about refunds.")).toHaveCount(0)

  await acceptResult()
  await button(page, "Retry").click()
  await expect(page.getByText("Ask about orders.").first()).toBeVisible()
  // The mock provider's model gave no inputs, so there's nothing to rate.
  const save = button(page, "Save Without Verifying")
  const accept = await refuse(page, "POST", GUIDE)
  await save.click()
  await expect(failure(page)).toBeVisible()
  expect(await guides(api, tasks)).toEqual({ refunds: null, orders: null })

  await accept()
  await save.click()
  await expect(page.getByText("Data Guide Saved")).toBeVisible()
  expect(await guides(api, tasks)).toEqual({
    refunds: null,
    orders: guideAbout("orders"),
  })
})

const DB = { name: "kiln_stores", store: "key_value_store" }

/** Leaves a session of synthetic data in the browser, one case ready to save. */
async function seedSession(page: Page, key: string, input: string) {
  const sample = {
    input,
    output: {
      input,
      input_source: {
        type: "synthetic",
        properties: {
          model_name: "gpt_4o",
          model_provider: "openai",
          adapter_name: "kiln_data_gen",
        },
      },
      output: {
        output: "A sample answer.",
        source: {
          type: "synthetic",
          properties: {
            model_name: "gpt_4o",
            model_provider: "openai",
            adapter_name: "kiln_langchain_adapter",
          },
        },
      },
    },
    saved_id: null,
    model_name: "gpt_4o",
    model_provider: "openai",
  }
  const value = {
    gen_type: "training",
    template_id: "fine_tuning",
    eval_id: null,
    tool_id: null,
    splits: {},
    eval_input_splits: [],
    root_node: { topic: "", samples: [sample], sub_topics: [] },
    session_id: "1",
    fine_tuning_tools: null,
  }
  await page.evaluate(
    ({ DB, key, value }) =>
      new Promise<void>((resolve, reject) => {
        const open = indexedDB.open(DB.name, 1)
        open.onerror = () => reject(open.error)
        open.onupgradeneeded = () =>
          open.result.createObjectStore(DB.store, { keyPath: "key" })
        open.onsuccess = () => {
          const write = open.result.transaction(DB.store, "readwrite")
          write.objectStore(DB.store).put({ key, value })
          write.oncomplete = () => {
            open.result.close()
            resolve()
          }
        }
      }),
    { DB, key, value },
  )
}

test("Synthetic Data: a link to another task shows its session, and saves only that", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  const api = projectApi(apiRequest, projectId)
  const tasks = await seedTasks(api)
  const href = (id: string) =>
    `/generate/${projectId}/${id}/synth?session_continued=true`
  const stored = async () => {
    const read = async (id: string) => {
      const path = `/tasks/${id}/runs_summaries`
      const runs = await api.get<{ input_preview: string }[]>(path)
      return runs.map((run) => run.input_preview)
    }
    return {
      refunds: await read(tasks.refunds),
      orders: await read(tasks.orders),
    }
  }
  await page.goto(`/dataset/${projectId}/${tasks.refunds}`)
  for (const [what, id] of Object.entries(tasks)) {
    const key = `synth_data_${projectId}_${id}_v2`
    await seedSession(page, key, `Ask about ${what}.`)
  }

  await page.goto(href(tasks.refunds))
  await expect(page.getByText("Ask about refunds.").first()).toBeVisible({
    timeout: FIRST_LOAD_TIMEOUT,
  })
  await followLink(page, href(tasks.orders))
  await expect.soft(page.getByText("Ask about orders.").first()).toBeVisible()

  await button(page, "Go to step 4 - Save Data").click()
  const saveAll = async () => {
    await button(page, "Save All (1)").click()
    await dialog(page)
      .getByRole("button", { name: /^Save All/ })
      .click()
  }
  const accept = await refuse(page, "POST", /\/api\/.*\/save_sample$/)
  await saveAll()
  await expect(dialog(page)).toContainText("1 samples failed to save.")
  expect(await stored()).toEqual({ refunds: [], orders: [] })
  await dialog(page).locator("form button").first().click()

  await accept()
  await saveAll()
  await expect(dialog(page)).toContainText("Saved 1 new items.")
  expect(await stored()).toEqual({ refunds: [], orders: ["Ask about orders."] })
})

test("Create Fine-Tune: a link to another task offers its data, and makes the dataset there", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  const api = projectApi(apiRequest, projectId)
  const tasks = await seedTasks(api)
  for (const [what, id] of Object.entries(tasks)) {
    await api.post(`/tasks/${id}/runs`, {
      input: `Ask about ${what}.`,
      output: "A sample answer.",
      tags: [`fine_tune_${what}`],
      model_name: "gpt_4o",
      model_provider: "openai",
      adapter_name: "manual",
    })
  }
  const href = (id: string) => `/fine_tune/${projectId}/${id}/create_finetune`
  const stored = async () => {
    const count = async (id: string) =>
      (await api.get<object[]>(`/tasks/${id}/dataset_splits`)).length
    return {
      refunds: await count(tasks.refunds),
      orders: await count(tasks.orders),
    }
  }
  const model = page.getByRole("listbox", { name: "Model & Provider" })

  await page.goto(href(tasks.refunds))
  await expect(model).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  await pick(page, "Model & Provider", "OpenAI chat format (JSONL)")
  await expect(
    page.getByText("Create a New Fine-Tuning Dataset", { exact: true }),
  ).toBeVisible()
  await followLink(page, href(tasks.orders))
  await expect
    .soft(page.getByText("Create a New Fine-Tuning Dataset", { exact: true }))
    .toHaveCount(0)

  await pick(page, "Model & Provider", "OpenAI chat format (JSONL)")
  await page
    .getByText("Create a New Fine-Tuning Dataset", { exact: true })
    .click()
  await pick(page, "Dataset Filter Tag (Required)", "fine_tune_orders")
  const accept = await refuse(page, "POST", /\/api\/.*\/dataset_splits$/)
  const create = dialog(page).getByRole("button", { name: /^Create Dataset/ })
  await create.click()
  await expect(failure(page)).toBeVisible()
  expect(await stored()).toEqual({ refunds: 0, orders: 0 })

  await accept()
  await create.click()
  await expect(dialog(page)).toHaveCount(0)
  expect(await stored()).toEqual({ refunds: 0, orders: 1 })
})
