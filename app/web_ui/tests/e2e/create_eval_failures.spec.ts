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
import { seedSubAgent } from "./sub_agent_data"

const NAME = "Careful Answers"
const JUDGELESS_EVAL = "An eval without a judge may be in your list."
const CREATE_EVAL = /\/api\/projects\/\d+\/tasks\/\d+\/create_evaluator$/
const CREATE_SPEC = /\/api\/projects\/\d+\/tasks\/\d+\/specs$/
const DELETE_EVAL = /\/api\/projects\/\d+\/tasks\/\d+\/evals\/\d+$/

const name = (page: Page) => page.getByLabel("Eval Name")
const save = (page: Page) => page.getByRole("button", { name: "Save Eval" })
const option = (page: Page, label: string) =>
  page.getByRole("radio", { name: label })

type Judge = {
  type: string
  fill: (page: Page) => Promise<void>
  /** Checks that the form still shows everything that `fill` typed. */
  expectFilled: (page: Page) => Promise<void>
  /** What the server has to store. */
  stored: Record<string, unknown>
}

const CODE = 'def score(output):\n    return {"careful_answers": True}'

const JUDGES: Judge[] = [
  {
    type: "exact_match",
    fill: async (page) => {
      await page.getByLabel("Expected Value").fill("approved")
      await page.getByLabel("Case Sensitive").uncheck()
      await pick(page, "Output to Check", "Custom (Jinja)")
      await page.getByLabel("Jinja Expression").fill("final_message | trim")
    },
    expectFilled: async (page) => {
      await expect(page.getByLabel("Expected Value")).toHaveValue("approved")
      await expect(page.getByLabel("Case Sensitive")).not.toBeChecked()
      await expect(page.getByLabel("Jinja Expression")).toHaveValue(
        "final_message | trim",
      )
    },
    stored: {
      expected_value: "approved",
      case_sensitive: false,
      value_expression: "final_message | trim",
    },
  },
  {
    type: "contains",
    fill: async (page) => {
      await page.getByLabel("Expected Substring").fill("sorry")
      await option(page, "Must not contain").check()
    },
    expectFilled: async (page) => {
      await expect(page.getByLabel("Expected Substring")).toHaveValue("sorry")
      await expect(option(page, "Must not contain")).toBeChecked()
    },
    stored: { substring: "sorry", mode: "must_not_contain" },
  },
  {
    type: "pattern_match",
    fill: async (page) => {
      await page.getByLabel("Expected Pattern (Regex)").fill("^no\\b")
      await option(page, "Must not match").check()
    },
    expectFilled: async (page) => {
      await expect(page.getByLabel("Expected Pattern (Regex)")).toHaveValue(
        "^no\\b",
      )
      await expect(option(page, "Must not match")).toBeChecked()
    },
    stored: { pattern: "^no\\b", mode: "must_not_match" },
  },
  {
    type: "set_check",
    fill: async (page) => {
      const values = page.getByPlaceholder("Type a value and press Enter")
      for (const value of ["red", "blue"]) {
        await values.fill(value)
        await values.press("Enter")
      }
      await option(page, "Subset").check()
    },
    expectFilled: async (page) => {
      await expect(page.getByLabel("Remove red")).toBeVisible()
      await expect(page.getByLabel("Remove blue")).toBeVisible()
      await expect(option(page, "Subset")).toBeChecked()
    },
    stored: { expected_set: ["red", "blue"], mode: "subset" },
  },
  {
    type: "tool_call_check",
    fill: async (page) => {
      await pick(page, "Tool", "refund_expert")
      // The checkbox that opens "Expected Arguments".
      await page.getByRole("checkbox").check()
      await page.getByRole("button", { name: "Add Expected Argument" }).click()
      await page.getByLabel("Arg Name").fill("order")
      await page.getByLabel("Expected Value (JSON)").fill('"A-17"')
      await option(page, "Ordered (in list order)").check()
      await option(page, "Fail").check()
    },
    expectFilled: async (page) => {
      await expect(
        page.getByRole("listbox", { name: "Tool", exact: true }),
      ).toContainText("refund_expert")
      await expect(page.getByLabel("Arg Name")).toHaveValue("order")
      await expect(page.getByLabel("Expected Value (JSON)")).toHaveValue(
        '"A-17"',
      )
      await expect(option(page, "Ordered (in list order)")).toBeChecked()
      await expect(option(page, "Fail")).toBeChecked()
    },
    stored: {
      expected_tools: [
        {
          tool_name: "refund_expert",
          expected_args: { order: { value: "A-17", match_mode: "exact" } },
        },
      ],
      match_mode: "ordered",
      on_unexpected_tools: "fail",
    },
  },
  {
    type: "step_count_check",
    fill: async (page) => {
      await option(page, "Conversation turns").check()
      await page.getByLabel("Minimum").fill("2")
      await page.getByLabel("Maximum").fill("5")
    },
    expectFilled: async (page) => {
      await expect(option(page, "Conversation turns")).toBeChecked()
      await expect(page.getByLabel("Minimum")).toHaveValue("2")
      await expect(page.getByLabel("Maximum")).toHaveValue("5")
    },
    stored: { count_type: "turns", min_count: 2, max_count: 5 },
  },
  {
    type: "code_eval",
    fill: async (page) => {
      const editor = page.locator(".cm-content")
      await editor.click()
      await page.keyboard.press("ControlOrMeta+A")
      await page.keyboard.press("Delete")
      await editor.fill(CODE)
      await page.getByLabel("Timeout (seconds)").fill("42")
    },
    expectFilled: async (page) => {
      await expect(page.locator(".cm-content")).toContainText(
        '{"careful_answers": True}',
      )
      await expect(page.getByLabel("Timeout (seconds)")).toHaveValue("42")
    },
    stored: { code: CODE, timeout_seconds: 42 },
  },
]

type StoredEval = { id: string; name: string; current_config_id: string }

/** What the server has stored for a task: its evals, and an eval's judges. */
function serverState(
  apiRequest: APIRequestContext,
  projectId: string,
  taskId: string,
) {
  const url = `/api/projects/${projectId}/tasks/${taskId}`
  const get = async (path: string) => (await apiRequest.get(url + path)).json()
  return {
    evals: async () => (await get("/evals")).evals as StoredEval[],
    judges: async (evalId: string) =>
      (await get(`/evals/${evalId}/eval_configs`)) as {
        id: string
        properties: object
      }[],
  }
}

type Setup = {
  page: Page
  apiRequest: APIRequestContext
  projectId: string
  taskId: string
}

/** Opens the form for one judge type, with everything the type needs in place. */
async function openForm(
  { page, apiRequest, projectId, taskId }: Setup,
  type: string,
  { trusted = true } = {},
) {
  if (type === "tool_call_check") {
    await seedSubAgent(apiRequest, projectId, taskId)
  }
  if (type === "code_eval" && trusted) {
    const resp = await apiRequest.post(
      `/api/projects/${projectId}/add_code_trust`,
    )
    expect(resp.ok(), `POST /add_code_trust: ${await resp.text()}`).toBeTruthy()
  }
  await page.goto(`/specs/${projectId}/${taskId}/spec_builder?judge=${type}`)
  await expect(name(page)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  await name(page).fill(NAME)
  await pick_priority(page, "P0 - Critical")
}

async function pick_priority(page: Page, label: string) {
  await page.getByLabel("Priority").selectOption({ label })
}

/** Checks that the eval and its judge were saved with what was typed. */
async function expectSaved(
  { page, apiRequest, projectId, taskId }: Setup,
  stored: Record<string, unknown>,
  evalName = NAME,
) {
  await expect(page).toHaveURL(
    new RegExp(`/specs/${projectId}/${taskId}/legacy/\\d+$`),
    { timeout: FIRST_LOAD_TIMEOUT },
  )
  const server = serverState(apiRequest, projectId, taskId)
  const saved = (await server.evals()).filter((e) => e.name === evalName)
  expect(saved).toHaveLength(1)
  expect(saved[0]).toMatchObject({ priority: 0, status: "active" })
  const judges = await server.judges(saved[0].id)
  expect(judges).toHaveLength(1)
  expect(judges[0].properties).toMatchObject(stored)
  expect(saved[0].current_config_id).toBe(judges[0].id)
}

/** Tries to leave with the breadcrumb, and stays when the app asks. */
async function expectWarnsBeforeLeaving(page: Page) {
  const url = page.url()
  const question = page.waitForEvent("dialog")
  const leave = page.getByRole("link", { name: "Eval Types" }).click()
  const dialog = await question
  expect(dialog.message()).toContain("You have unsaved changes")
  await dialog.dismiss()
  await leave
  expect(page.url()).toBe(url)
}

for (const judge of JUDGES) {
  test(`Create Eval saves an eval with a ${judge.type} judge as it was typed`, async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask,
  }) => {
    void registeredUser
    const { project, task } = seededProjectWithTask
    const setup = { page, apiRequest, projectId: project.id, taskId: task.id }
    await openForm(setup, judge.type)
    await judge.fill(page)
    await judge.expectFilled(page)
    await save(page).click()
    await expectSaved(setup, judge.stored)
  })

  test(`Create Eval keeps the settings of a ${judge.type} judge when the eval is refused`, async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask,
  }) => {
    void registeredUser
    const { project, task } = seededProjectWithTask
    const setup = { page, apiRequest, projectId: project.id, taskId: task.id }
    await openForm(setup, judge.type)
    await judge.fill(page)

    const accept = await refuse(page, "POST", CREATE_EVAL)
    await save(page).click()
    await expect(page.getByText("Disk full")).toBeVisible()
    await expect(name(page)).toHaveValue(NAME)
    await expect(page.getByLabel("Priority")).toHaveValue("0")
    await judge.expectFilled(page)
    await expectWarnsBeforeLeaving(page)
    await judge.expectFilled(page)
    const server = serverState(apiRequest, project.id, task.id)
    expect(await server.evals()).toEqual([])

    await accept()
    await save(page).click()
    await expectSaved(setup, judge.stored)
  })
}

// A pattern that the form accepts, because browsers can read it, and the server
// refuses, because Python can't.
const REFUSED_PATTERN = "(?<order>[0-9]+)"

test("Create Eval keeps the judge's settings when the server refuses the judge, and leaves no eval behind", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask,
}) => {
  void registeredUser
  const { project, task } = seededProjectWithTask
  const setup = { page, apiRequest, projectId: project.id, taskId: task.id }
  await openForm(setup, "pattern_match")
  const pattern = page.getByLabel("Expected Pattern (Regex)")
  await pattern.fill(REFUSED_PATTERN)
  await option(page, "Must not match").check()

  await save(page).click()
  await expect(page.locator("form .text-error").first()).toBeVisible()
  await expect(page.getByText(JUDGELESS_EVAL)).toHaveCount(0)
  await expect(name(page)).toHaveValue(NAME)
  await expect(pattern).toHaveValue(REFUSED_PATTERN)
  await expect(option(page, "Must not match")).toBeChecked()
  await expectWarnsBeforeLeaving(page)
  const server = serverState(apiRequest, project.id, task.id)
  expect(await server.evals()).toEqual([])

  await pattern.fill("[0-9]+")
  await save(page).click()
  await expectSaved(setup, { pattern: "[0-9]+", mode: "must_not_match" })
})

test("Create Eval keeps the judge's settings when the clean-up fails too", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask,
}) => {
  void registeredUser
  const { project, task } = seededProjectWithTask
  const setup = { page, apiRequest, projectId: project.id, taskId: task.id }
  await openForm(setup, "pattern_match")
  const pattern = page.getByLabel("Expected Pattern (Regex)")
  await pattern.fill(REFUSED_PATTERN)
  await option(page, "Must not match").check()

  const accept = await refuse(page, "DELETE", DELETE_EVAL)
  await save(page).click()
  await expect(page.getByText(JUDGELESS_EVAL)).toBeVisible()
  await expect(name(page)).toHaveValue(NAME)
  await expect(pattern).toHaveValue(REFUSED_PATTERN)
  await expect(option(page, "Must not match")).toBeChecked()
  await expectWarnsBeforeLeaving(page)
  const server = serverState(apiRequest, project.id, task.id)
  expect((await server.evals()).map((e) => e.name)).toEqual([NAME])

  await accept()
  await name(page).fill("Careful Answers 2")
  await pattern.fill("[0-9]+")
  await save(page).click()
  await expectSaved(
    setup,
    { pattern: "[0-9]+", mode: "must_not_match" },
    "Careful Answers 2",
  )
})

test("Create Eval keeps the code when saving fails after the trust question", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask,
}) => {
  void registeredUser
  const { project, task } = seededProjectWithTask
  const setup = { page, apiRequest, projectId: project.id, taskId: task.id }
  await openForm(setup, "code_eval", { trusted: false })
  const { fill, expectFilled, stored } = JUDGES.find(
    ({ type }) => type === "code_eval",
  )!
  await fill(page)

  const accept = await refuse(page, "POST", CREATE_EVAL)
  await save(page).click()
  await page
    .locator("dialog[open]")
    .getByRole("button", { name: "I Trust this Code" })
    .click()
  await expect(page.getByText("Disk full")).toBeVisible()
  await expect(page.locator("dialog[open]")).toHaveCount(0)
  await expectFilled(page)
  await expectWarnsBeforeLeaving(page)

  await accept()
  await save(page).click()
  await expectSaved(setup, stored)
})

test("Create Eval keeps a template's texts when the eval is refused, and saves them", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask,
}) => {
  void registeredUser
  const { project, task } = seededProjectWithTask
  const definition = "The agent asks for the order number first."
  await page.goto(
    `/specs/${project.id}/${task.id}/spec_builder?type=desired_behaviour`,
  )
  await expect(name(page)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  await name(page).fill(NAME)
  const description = page.locator("#desired_behaviour_description")
  await description.fill(definition)

  const create = page.getByRole("button", { name: "Create Eval" })
  const accept = await refuse(page, "POST", CREATE_SPEC)
  await create.click()
  await expect(page.getByText("Disk full")).toBeVisible()
  await expect(name(page)).toHaveValue(NAME)
  await expect(description).toHaveValue(definition)
  await expectWarnsBeforeLeaving(page)

  await accept()
  await create.click()
  await expect(page).toHaveURL(
    new RegExp(`/specs/${project.id}/${task.id}/\\d+$`),
    { timeout: FIRST_LOAD_TIMEOUT },
  )
  const specs = await (
    await apiRequest.get(`/api/projects/${project.id}/tasks/${task.id}/specs`)
  ).json()
  expect(specs).toHaveLength(1)
  expect(specs[0]).toMatchObject({
    name: NAME,
    properties: { desired_behaviour_description: definition },
  })
})

for (const { type, trusted } of [
  { type: "contains", trusted: true },
  { type: "code_eval", trusted: false },
]) {
  test(`Create Eval saves one eval when the shortcut is used again while it saves a ${type} judge`, async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask,
  }) => {
    void registeredUser
    const { project, task } = seededProjectWithTask
    const setup = { page, apiRequest, projectId: project.id, taskId: task.id }
    await openForm(setup, type, { trusted })
    const { fill, stored } = JUDGES.find((judge) => judge.type === type)!
    await fill(page)

    const answer = await hold(page, "POST", CREATE_EVAL)
    await save(page).click()
    if (!trusted) {
      await page
        .locator("dialog[open]")
        .getByRole("button", { name: "I Trust this Code" })
        .click()
    }
    await expect(
      page.locator("form button[type=submit].btn-primary"),
    ).toBeDisabled()
    await page.keyboard.press("ControlOrMeta+Enter")
    await answer()
    await expectSaved(setup, stored)
  })
}

for (const { form, query, path } of [
  { form: "judge", query: "judge=exact_match", path: CREATE_EVAL },
  { form: "template", query: "type=desired_behaviour", path: CREATE_SPEC },
]) {
  test(`Create Eval can be left while a ${form} form saves, and doesn't pull anyone back`, async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask: { project, task },
  }) => {
    void registeredUser
    const questions: string[] = []
    page.on("dialog", (dialog) => {
      questions.push(dialog.message())
      return dialog.accept()
    })
    const url = `/api/projects/${project.id}/tasks`
    const added = await apiRequest.post(url, {
      data: { name: "Orders", instruction: "Answer questions about orders." },
    })
    const { id: ordersId } = (await added.json()) as { id: string }
    const href = (taskId: string) =>
      `/specs/${project.id}/${taskId}/spec_builder?${query}`
    const fill = async (evalName: string) => {
      await expect(name(page)).toHaveValue("")
      await name(page).fill(evalName)
      await page
        .locator("#exact_match_expected_value, #desired_behaviour_description")
        .fill("shipped")
    }
    const submit = page.locator("form button[type=submit].btn-primary")
    const names = async (taskId: string) =>
      (await serverState(apiRequest, project.id, taskId).evals()).map(
        (e) => e.name,
      )

    await page.goto(href(task.id))
    await expect(name(page)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
    await fill(NAME)
    const answer = await hold(page, "POST", path)
    await submit.click()
    await expect(submit).toBeDisabled()
    await followLink(page, href(ordersId))
    await fill("Order Answers")
    expect.soft(questions).toEqual([])

    // The save ends, and this form stays as it is.
    await answer()
    await expect.poll(() => names(task.id)).toEqual([NAME])
    await page.waitForTimeout(1000)
    await expect(page).toHaveURL(href(ordersId))
    await expect(name(page)).toHaveValue("Order Answers")
    expect(await names(ordersId)).toEqual([])

    // A save that fails: the form asks before it's left.
    const accept = await refuse(page, "POST", path)
    await submit.click()
    await expect(page.getByText("Disk full")).toBeVisible()
    await followLink(page, href(task.id))
    expect(questions.map((text) => text.split(" which")[0])).toEqual([
      "You have unsaved changes",
    ])
    await accept()
    expect(await names(ordersId)).toEqual([])
  })

  test(`Create Eval doesn't pull anyone back who left the ${form} form for a page that's slow to open`, async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask: { project, task },
  }) => {
    void registeredUser
    await page.goto(`/specs/${project.id}/${task.id}/spec_builder?${query}`)
    await expect(name(page)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
    await name(page).fill(NAME)
    await page
      .locator("#exact_match_expected_value, #desired_behaviour_description")
      .fill("shipped")
    const answer = await hold(page, "POST", path)
    await page.locator("form button[type=submit].btn-primary").click()
    const open = await openDatasetSlowly(page)
    await answer()
    await page.waitForTimeout(1000)
    await open()
    await page.waitForTimeout(500)
    await expect(page).toHaveURL(/\/dataset\/\d+\/\d+$/)
    const { evals } = serverState(apiRequest, project.id, task.id)
    expect((await evals()).map((e) => e.name)).toEqual([NAME])
  })

  test(`Create Eval says so when a ${form} form's save fails after the person has left`, async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask: { project, task },
  }) => {
    void registeredUser
    const href = `/specs/${project.id}/${task.id}/spec_builder?${query}`
    const submit = async () => {
      await expect(name(page)).toHaveValue("")
      await name(page).fill(NAME)
      await page
        .locator("#exact_match_expected_value, #desired_behaviour_description")
        .fill("shipped")
      const refuseNow = await hold(page, "POST", path, { refused: true })
      const button = page.locator("form button[type=submit].btn-primary")
      await button.click()
      await expect(button).toBeDisabled()
      return refuseNow
    }
    await page.goto(href)
    await expect(name(page)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
    let refuseNow = await submit()
    await followLink(page, "/settings")
    await refuseNow()
    await closeFailure(page, "Failed to Create Eval")
    await expect(page).toHaveURL("/settings")

    // The form is still there while the next page loads, but the person has left.
    await followLink(page, href)
    refuseNow = await submit()
    const open = await openDatasetSlowly(page)
    await refuseNow()
    await expect(page.locator("dialog[open]")).toContainText(
      "Failed to Create Eval",
    )
    await open()
    await closeFailure(page, "Failed to Create Eval")
    const { evals } = serverState(apiRequest, project.id, task.id)
    expect(await evals()).toEqual([])
  })
}

test("Create Eval saves a code judge, also when the page is left before Kiln has checked the trust", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  const setup = { page, apiRequest, projectId: project.id, taskId: task.id }
  await openForm(setup, "code_eval")
  await JUDGES.find(({ type }) => type === "code_eval")!.fill(page)
  const answer = await hold(page, "GET", /\/add_code_trust$/)
  await save(page).click()
  await expect(
    page.locator("form button[type=submit].btn-primary"),
  ).toBeDisabled()
  await followLink(page, "/settings")
  await answer()
  const { evals, judges } = serverState(apiRequest, project.id, task.id)
  await expect
    .poll(async () => (await evals()).map((e) => e.name))
    .toEqual([NAME])
  const [{ id }] = await evals()
  await expect
    .poll(async () => (await judges(id)).length, {
      timeout: FIRST_LOAD_TIMEOUT,
    })
    .toBe(1)
  await expect(page).toHaveURL("/settings")
})

test("Create Eval says that the code still has to be trusted when the page was left before Kiln checked that", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  const setup = { page, apiRequest, projectId: project.id, taskId: task.id }
  await openForm(setup, "code_eval", { trusted: false })
  await JUDGES.find(({ type }) => type === "code_eval")!.fill(page)
  const answer = await hold(page, "GET", /\/add_code_trust$/)
  await save(page).click()
  await followLink(page, "/settings")
  await answer()
  const alert = page.locator("dialog[open]")
  await expect(alert.getByRole("heading")).toHaveText("Failed to Create Eval")
  await expect(alert).toContainText(
    "You haven't confirmed that you trust the eval code. Create the eval again to confirm it.",
  )
  const { evals } = serverState(apiRequest, project.id, task.id)
  expect(await evals()).toEqual([])
})

test("Create Eval creates nothing, and shows no error, when the page is left while Kiln saves the trust", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  const setup = { page, apiRequest, projectId: project.id, taskId: task.id }
  await openForm(setup, "code_eval", { trusted: false })
  await JUDGES.find(({ type }) => type === "code_eval")!.fill(page)
  await save(page).click()
  const answer = await hold(page, "POST", /\/add_code_trust$/)
  await page
    .locator("dialog[open]")
    .getByRole("button", { name: "I Trust this Code" })
    .click()
  page.on("dialog", (dialog) => dialog.accept())
  await followLink(page, "/settings")
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible()
  await answer()
  await page.waitForTimeout(500)
  await expect(page.locator("dialog[open]")).toHaveCount(0)
  const { evals } = serverState(apiRequest, project.id, task.id)
  expect(await evals()).toEqual([])
})

test("Create Eval says that an eval without a judge stayed when that fails after the person has left", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  const setup = { page, apiRequest, projectId: project.id, taskId: task.id }
  await openForm(setup, "pattern_match")
  await page.getByLabel("Expected Pattern (Regex)").fill(REFUSED_PATTERN)
  await refuse(page, "DELETE", DELETE_EVAL)
  const answer = await hold(page, "POST", CREATE_EVAL)
  await save(page).click()
  await followLink(page, "/settings")
  await answer()
  const alert = page.locator("dialog[open]")
  await expect(alert.getByRole("heading")).toHaveText("Failed to Create Eval")
  await expect(alert).toContainText(JUDGELESS_EVAL)
  const { evals } = serverState(apiRequest, project.id, task.id)
  expect((await evals()).map((e) => e.name)).toEqual([NAME])
})
