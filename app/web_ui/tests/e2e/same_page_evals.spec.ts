import type { Page } from "@playwright/test"
import { expect, test } from "./fixtures"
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

const failure = (page: Page) => page.getByText("Disk full")
const dialog = (page: Page) => page.locator("dialog[open]")

test.beforeEach(({ page }) => {
  // A changed form asks before it's left.
  page.on("dialog", (dialog) => dialog.accept())
})

async function seedTasks(api: Api) {
  const refunds = await api.addTask("Refunds", REFUNDS)
  const orders = await api.addTask("Orders", ORDERS)
  return { refunds, orders }
}

/** How many run configs each task has on the server. */
async function runConfigs(
  api: Api,
  tasks: { refunds: string; orders: string },
) {
  const count = async (id: string) =>
    (await api.get<object[]>(`/tasks/${id}/run_configs`)).length
  return {
    refunds: await count(tasks.refunds),
    orders: await count(tasks.orders),
  }
}

const RUN_CONFIGS = /\/api\/projects\/\d+\/tasks\/\d+\/run_configs$/

/** Adds an eval, and returns its address. */
async function addEval(
  api: Api,
  projectId: string,
  taskId: string,
  name: string,
  tags: string[],
) {
  const { id, eval_id } = await api.post<{ id: string; eval_id: string }>(
    `/tasks/${taskId}/specs`,
    {
      name,
      definition: `The agent gets ${name} right.`,
      properties: {
        spec_type: "desired_behaviour",
        desired_behaviour_description: `The agent gets ${name} right.`,
      },
      tags,
    },
  )
  return {
    href: `/specs/${projectId}/${taskId}/${id}`,
    evalHref: `/specs/${projectId}/${taskId}/${id}/${eval_id}`,
    tags: async () =>
      (await api.get<{ tags: string[] }>(`/tasks/${taskId}/specs/${id}`)).tags,
    judges: async () =>
      await api.get<{ properties: { prompt_template: string } }[]>(
        `/tasks/${taskId}/evals/${eval_id}/eval_configs`,
      ),
  }
}

test("Create Eval: a link to another task starts empty, and saves the eval there", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  const api = projectApi(apiRequest, projectId)
  const { refunds, orders } = await seedTasks(api)
  const href = (taskId: string) =>
    `/specs/${projectId}/${taskId}/spec_builder?judge=exact_match`
  const stored = async (taskId: string) =>
    (
      await api.get<{ evals: { name: string }[] }>(`/tasks/${taskId}/evals`)
    ).evals.map(({ name }) => name)
  const name = page.getByLabel("Eval Name")
  const value = page.locator("#exact_match_expected_value")
  const save = page.getByRole("button", { name: /^Save/ }).last()

  await page.goto(href(refunds))
  await expect(name).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  await name.fill("Refund answers")
  await value.fill("refunded")
  await followLink(page, href(orders))
  await expect.soft(name).toHaveValue("")
  await expect.soft(value).toHaveValue("")

  await name.fill("Order answers")
  await value.fill("shipped")
  const accept = await refuse(page, "POST", /\/api\/.*\/create_evaluator$/)
  await save.click()
  await expect(failure(page)).toBeVisible()
  expect([await stored(refunds), await stored(orders)]).toEqual([[], []])

  await accept()
  await save.click()
  await page.waitForURL(/\/legacy\/\d+$/)
  expect([await stored(refunds), await stored(orders)]).toEqual([
    [],
    ["Order answers"],
  ])
})

test("Eval builder: a link to another task has its own draft", async ({
  page,
  apiRequest,
  registeredUser,
  mockKilnServer,
  seededCopilotKey,
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  void mockKilnServer
  void seededCopilotKey
  const { refunds, orders } = await seedTasks(projectApi(apiRequest, projectId))
  const href = (taskId: string) => `/specs/${projectId}/${taskId}/builder`
  const description = page.locator("#description")

  await page.goto(href(refunds))
  await expect(description).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  await description.fill("Refunds follow the policy.")
  await followLink(page, href(orders))
  await expect.soft(description).toHaveValue("")

  await description.fill("Orders have a number.")
  await refuse(page, "POST", /\/api\/copilot\/question_spec$/)
  await page.getByRole("button", { name: /^Continue/ }).click()
  await expect(failure(page)).toBeVisible()

  await followLink(page, href(refunds))
  await expect(description).toHaveValue("Refunds follow the policy.")
  await followLink(page, href(orders))
  await expect(description).toHaveValue("Orders have a number.")
})

test("Eval builder: one that was left doesn't move the next one to another step", async ({
  page,
  apiRequest,
  registeredUser,
  mockKilnServer,
  seededCopilotKey,
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  void mockKilnServer
  void seededCopilotKey
  const { refunds, orders } = await seedTasks(projectApi(apiRequest, projectId))
  const href = (taskId: string) => `/specs/${projectId}/${taskId}/builder`
  const description = page.locator("#description")
  const evalName = page.getByRole("textbox", { name: "Eval Name" })

  // A draft that opens on step 3.
  await page.goto(href(refunds))
  await expect(description).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  await page.goto("/settings")
  await page.evaluate(
    ([key, text]) =>
      new Promise<void>((resolve, reject) => {
        const open = indexedDB.open("kiln_stores", 1)
        open.onupgradeneeded = () =>
          open.result.createObjectStore("key_value_store", { keyPath: "key" })
        open.onerror = () => reject(open.error)
        open.onsuccess = () => {
          const change = open.result.transaction("key_value_store", "readwrite")
          change.objectStore("key_value_store").put({
            key,
            value: {
              description: text,
              continued_description: text,
              name: "Refunds eval",
              prefilled_name: null,
              property_values: { issue_description: text },
              refined_property_values: { issue_description: text },
              suggested_edits: {},
              batch_size: null,
              batch_plan: null,
              batch_plan_edited: false,
              undeleted_batch_tags: [],
            },
          })
          change.oncomplete = () => {
            open.result.close()
            resolve()
          }
        }
      }),
    [`eval_builder_draft_${projectId}_${refunds}_v1`, "Refunds."],
  )
  await page.goto(href(refunds))
  await expect(page.getByText("Step 3 of 5")).toBeVisible({
    timeout: FIRST_LOAD_TIMEOUT,
  })
  await expect(evalName).toHaveValue("Refunds eval")

  // Left before its task has loaded, it finishes loading after the link.
  await page.goto("/settings")
  const answer = await hold(
    page,
    "GET",
    new RegExp(`/api/projects/\\d+/tasks/${refunds}$`),
  )
  const asked = page.waitForRequest(new RegExp(`/api/.*/tasks/${refunds}$`))
  await followLink(page, href(refunds))
  await asked
  await followLink(page, href(orders))
  await expect(description).toBeVisible()
  await description.fill("Orders have a number.")
  await answer()
  await page.waitForTimeout(1000)
  await expect(page.getByText("Step 1 of 5")).toBeVisible()
  await expect(description).toHaveValue("Orders have a number.")

  // The first one still opens where it was.
  await followLink(page, href(refunds))
  await expect(page.getByText("Step 3 of 5")).toBeVisible()
  await expect(evalName).toHaveValue("Refunds eval")
})

test("Create Eval: a link to another task saves the new run config there", async ({
  page,
  apiRequest,
  registeredUser,
  mockKilnServer,
  seededCopilotKey,
  connectedMockProvider: { modelId },
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  void mockKilnServer
  void seededCopilotKey
  const api = projectApi(apiRequest, projectId)
  const tasks = await seedTasks(api)
  const href = (taskId: string) =>
    `/specs/${projectId}/${taskId}/select_template`
  const description = page.locator("#eval_description")

  await page.goto(href(tasks.refunds))
  await expect(description).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  await description.fill("Refunds follow the policy.")
  await followLink(page, href(tasks.orders))
  await expect.soft(description).toHaveValue("")

  await description.fill("Orders have a number.")
  await page.getByRole("button", { name: "Write My Eval" }).click()
  await pick(page, "Model", modelId)
  const accept = await refuse(page, "POST", RUN_CONFIGS)
  const next = dialog(page).getByRole("button", { name: /^Continue/ })
  await next.click()
  await expect(failure(page)).toBeVisible()
  expect(await runConfigs(api, tasks)).toEqual({ refunds: 0, orders: 0 })

  await accept()
  await next.click()
  await page.waitForURL(/\/builder\?/)
  expect(await runConfigs(api, tasks)).toEqual({ refunds: 0, orders: 1 })
})

test("Compare: a link to another task saves the new run config there", async ({
  page,
  apiRequest,
  registeredUser,
  connectedMockProvider: { modelId },
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  const api = projectApi(apiRequest, projectId)
  const tasks = await seedTasks(api)
  const href = (taskId: string) => `/specs/${projectId}/${taskId}/compare`
  const baseline = page.getByRole("listbox", { name: "Baseline" })

  await page.goto(href(tasks.refunds))
  await expect(baseline).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  await followLink(page, href(tasks.orders))
  await expect(baseline).toBeVisible()

  await pick(page, "Baseline", "New Run Config")
  await pick(page, "Model", modelId)
  const accept = await refuse(page, "POST", RUN_CONFIGS)
  const create = dialog(page).getByRole("button", { name: /^Create/ })
  await create.click()
  await expect(failure(page)).toBeVisible()
  expect(await runConfigs(api, tasks)).toEqual({ refunds: 0, orders: 0 })

  await accept()
  await create.click()
  await expect(dialog(page)).toHaveCount(0)
  expect(await runConfigs(api, tasks)).toEqual({ refunds: 0, orders: 1 })
})

test("Compare Run Configs: a link to another task's eval shows it, and saves the new run config there", async ({
  page,
  apiRequest,
  registeredUser,
  connectedMockProvider: { modelId },
  seededProjectWithTask: {
    project: { id: projectId },
  },
}) => {
  void registeredUser
  const api = projectApi(apiRequest, projectId)
  const tasks = await seedTasks(api)
  const first = await addEval(api, projectId, tasks.refunds, "Refunds", [])
  const second = await addEval(api, projectId, tasks.orders, "Orders", [])
  const add = page.getByRole("button", { name: "Add Run Config" })

  await page.goto(`${first.evalHref}/compare_run_configs`)
  await expect(add).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  await followLink(page, `${second.evalHref}/compare_run_configs`)
  await expect(add).toBeVisible()

  await add.click()
  await pick(page, "Model", modelId)
  const accept = await refuse(page, "POST", RUN_CONFIGS)
  const create = dialog(page).getByRole("button", { name: /^Create/ })
  await create.click()
  await expect(failure(page)).toBeVisible()
  expect(await runConfigs(api, tasks)).toEqual({ refunds: 0, orders: 0 })

  await accept()
  await create.click()
  await expect(dialog(page)).toHaveCount(0)
  expect(await runConfigs(api, tasks)).toEqual({ refunds: 0, orders: 1 })
})

for (const step of ["the type list", "the form"]) {
  test(`Add Judge: a link to another eval makes the judge for that one, from ${step}`, async ({
    page,
    apiRequest,
    registeredUser,
    connectedMockProvider: { modelId },
    seededProjectWithTask: {
      project: { id: projectId },
      task: { id: taskId },
    },
  }) => {
    void registeredUser
    const api = projectApi(apiRequest, projectId)
    const first = await addEval(api, projectId, taskId, "Refunds", [])
    const second = await addEval(api, projectId, taskId, "Orders", [])
    const save = async () => {
      await page.locator("form").getByRole("button", { name: /^Save/ }).click()
      await page.getByRole("button", { name: "Save Anyway" }).click()
    }

    const type = step === "the form" ? "/llm_judge" : ""

    await page.goto(`${first.evalHref}/create_eval_config${type}`)
    const evalLink = (name: string) => page.getByRole("link", { name })
    await expect(evalLink("Refunds")).toBeVisible({
      timeout: FIRST_LOAD_TIMEOUT,
    })
    await followLink(page, `${second.evalHref}/create_eval_config${type}`)
    await expect.soft(evalLink("Orders")).toBeVisible()

    if (!type) await page.getByText("LLM as Judge").click()
    await pick(page, "Model", modelId)
    const accept = await refuse(
      page,
      "POST",
      /\/api\/.*\/create_llm_judge_config$/,
    )
    await save()
    await expect(failure(page)).toBeVisible()
    expect([await first.judges(), await second.judges()]).toEqual([[], []])

    await accept()
    await save()
    await page.waitForURL((url) => url.pathname === second.evalHref)
    expect(await first.judges()).toEqual([])
    const [judge] = await second.judges()
    expect(judge.properties.prompt_template).toContain("Orders")
    expect(judge.properties.prompt_template).not.toContain("Refunds")
  })
}

test("Eval: a late answer about the tags of one eval doesn't change the next one", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: {
    project: { id: projectId },
    task: { id: taskId },
  },
}) => {
  void registeredUser
  const api = projectApi(apiRequest, projectId)
  const first = await addEval(api, projectId, taskId, "Refunds", ["a", "b"])
  const second = await addEval(api, projectId, taskId, "Orders", ["c", "d"])
  const tag = (name: string) =>
    page.locator(".badge").filter({ hasText: new RegExp(`^\\s*${name}\\s*✕`) })
  const remove = (name: string) =>
    tag(name).getByRole("button", { name: "✕" }).click()

  await page.goto(first.href)
  await expect(tag("a")).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  const answer = await hold(page, "PATCH", /\/api\/.*\/specs\/\d+$/)
  await remove("a")
  await expect.poll(first.tags).toEqual(["b"])
  await followLink(page, second.href)
  await expect(tag("c")).toBeVisible()
  await answer()
  await page.waitForTimeout(300)
  await expect.soft(tag("b")).toHaveCount(0)

  await page.goBack()
  await expect(tag("b")).toBeVisible()
  await page.goForward()
  const accept = await refuse(page, "PATCH", /\/api\/.*\/specs\/\d+$/)
  await remove("c")
  await expect(failure(page)).toBeVisible()
  await expect(tag("c")).toBeVisible()
  await accept()
  await remove("c")
  await expect(tag("c")).toHaveCount(0)
  expect([await first.tags(), await second.tags()]).toEqual([["b"], ["d"]])
})
