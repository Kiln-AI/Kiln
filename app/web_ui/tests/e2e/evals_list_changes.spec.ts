import type { APIRequestContext, Page } from "@playwright/test"
import { expect, test } from "./fixtures"
import { closeFailure, FIRST_LOAD_TIMEOUT, refuse } from "./page_actions"
import { projectApi, REFUNDS } from "./same_page_data"

const REFUND = "Follows refund policy"
const TONE = "Keeps a friendly tone"
const COMPLETE = "Answers every question"

const EVAL = /\/api\/projects\/\d+\/tasks\/\d+\/evals\/\d+$/

// A field's menu opens below its row, so the last row needs room under it.
test.use({ viewport: { width: 1280, height: 900 } })

const rows = (page: Page) => page.locator("tbody tr")
const row = (page: Page, name: string) => rows(page).filter({ hasText: name })
const priority = (page: Page, name: string) =>
  row(page, name).getByRole("button", { name: "Priority" })
const status = (page: Page, name: string) =>
  row(page, name).getByRole("button", { name: "Status" })
const dialog = (page: Page) => page.locator("dialog[open]")

const ALERTS = {
  priority: "Failed to Change Priority",
  status: "Failed to Change Status",
}

type StoredEval = { name: string; priority: number; status: string }

/** The priority or the status of each eval, as the server has them. */
async function stored(
  apiRequest: APIRequestContext,
  projectId: string,
  taskId: string,
  field: "priority" | "status",
) {
  const resp = await apiRequest.get(
    `/api/projects/${projectId}/tasks/${taskId}/evals`,
  )
  const { evals } = (await resp.json()) as { evals: StoredEval[] }
  return Object.fromEntries(evals.map((e) => [e.name, e[field]]))
}

async function choose(
  page: Page,
  field: ReturnType<typeof priority>,
  option: string,
) {
  await field.click()
  await page.getByRole("button", { name: option, exact: true }).click()
}

async function openList(page: Page, projectId: string, taskId: string) {
  await page.goto(`/specs/${projectId}/${taskId}`)
  await expect(rows(page)).toHaveCount(3, { timeout: FIRST_LOAD_TIMEOUT })
}

/** Selects these evals, and opens the dialog that archives them. */
async function openArchive(page: Page, names: string[]) {
  const select = page.getByRole("button", { name: "Select", exact: true })
  if (await select.isVisible()) await select.click()
  for (const name of names) await row(page, name).getByRole("checkbox").click()
  await expect(page.getByText(`${names.length} selected`)).toBeVisible()
  await openArchiveDialog(page)
}

async function openArchiveDialog(page: Page) {
  await page.getByRole("button", { name: "archive", exact: true }).click()
  await expect(dialog(page)).toBeVisible()
}

const confirm = (page: Page, name: "Archive" | "Unarchive") =>
  dialog(page).getByRole("button", { name, exact: true })

test("Evals changes the priority and the status of one eval, and leaves the others", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask,
  seededEvalResults,
}) => {
  void registeredUser
  void seededEvalResults
  const { project, task } = seededProjectWithTask
  await openList(page, project.id, task.id)

  await choose(page, priority(page, TONE), "P3")
  await expect(priority(page, TONE)).toHaveText(/P3/)
  await expect(priority(page, REFUND)).toHaveText(/P1/)
  await expect(priority(page, COMPLETE)).toHaveText(/P1/)
  await expect
    .poll(() => stored(apiRequest, project.id, task.id, "priority"))
    .toEqual({ [REFUND]: 1, [TONE]: 3, [COMPLETE]: 1 })

  await choose(page, status(page, REFUND), "Deprecated")
  await expect(status(page, REFUND)).toHaveText(/Deprecated/)
  await expect(status(page, TONE)).toHaveText(/Active/)
  await expect(status(page, COMPLETE)).toHaveText(/Active/)
  await expect
    .poll(() => stored(apiRequest, project.id, task.id, "status"))
    .toEqual({
      [REFUND]: "deprecated",
      [TONE]: "active",
      [COMPLETE]: "active",
    })
})

test("Evals archives one eval with its status, and the rows that stay keep theirs", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask,
  seededEvalResults,
}) => {
  void registeredUser
  void seededEvalResults
  const { project, task } = seededProjectWithTask
  await openList(page, project.id, task.id)

  // The first row, so that the others move up into its place.
  const first = (
    await rows(page).first().locator("td").first().innerText()
  ).trim()
  const others = [REFUND, TONE, COMPLETE].filter((name) => name !== first)
  await choose(page, status(page, first), "Archived")
  await expect(rows(page)).toHaveCount(2)
  for (const name of others) {
    await expect(status(page, name)).toHaveText(/Active/)
  }
  expect(await stored(apiRequest, project.id, task.id, "status")).toEqual({
    [first]: "archived",
    [others[0]]: "active",
    [others[1]]: "active",
  })
})

for (const { field, option, before, after } of [
  { field: "priority", option: "P3", before: 1, after: 3 },
  { field: "status", option: "Future", before: "active", after: "future" },
  { field: "status", option: "Archived", before: "active", after: "archived" },
] as const) {
  test(`Evals keeps the list, and says why, when the ${field} can't change to ${option}`, async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask,
    seededEvalResults,
  }) => {
    void registeredUser
    void seededEvalResults
    const { project, task } = seededProjectWithTask
    await openList(page, project.id, task.id)
    const changed = field === "priority" ? priority : status
    const shown = await changed(page, TONE).innerText()

    const accept = await refuse(page, "PATCH", EVAL)
    await choose(page, changed(page, TONE), option)
    await closeFailure(page, ALERTS[field])
    await expect(rows(page)).toHaveCount(3)
    await expect(changed(page, TONE)).toHaveText(shown)
    const others = { [REFUND]: before, [COMPLETE]: before }
    expect(await stored(apiRequest, project.id, task.id, field)).toEqual({
      ...others,
      [TONE]: before,
    })

    await accept()
    // The field closes its menu, and takes the next choice, after a moment.
    await page.waitForTimeout(400)
    await choose(page, changed(page, TONE), option)
    await expect
      .poll(() => stored(apiRequest, project.id, task.id, field))
      .toEqual({ ...others, [TONE]: after })
    if (option === "Archived") {
      await expect(row(page, TONE)).toHaveCount(0)
    } else {
      await expect(changed(page, TONE)).toHaveText(option)
    }
    await expect(dialog(page)).toHaveCount(0)
  })
}

test("Evals says why a change failed where it's seen, also far down a long list", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  const count = 30
  for (let i = 1; i <= count; i++) {
    const resp = await apiRequest.post(
      `/api/projects/${project.id}/tasks/${task.id}/create_evaluator`,
      { data: { name: `Eval ${i}`, evaluation_data_type: "final_answer" } },
    )
    expect(resp.ok()).toBeTruthy()
  }
  await page.goto(`/specs/${project.id}/${task.id}`)
  await expect(rows(page)).toHaveCount(count, { timeout: FIRST_LOAD_TIMEOUT })

  const last = rows(page).last()
  const name = (await last.locator("td").first().innerText()).trim()
  const field = last.getByRole("button", { name: "Priority" })
  await last.scrollIntoViewIfNeeded()
  await expect(rows(page).first()).not.toBeInViewport()

  const accept = await refuse(page, "PATCH", EVAL)
  await choose(page, field, "P3")
  await closeFailure(page, ALERTS.priority)
  await expect(field).toHaveText(/P1/)

  await accept()
  await page.waitForTimeout(400)
  await choose(page, field, "P3")
  await expect(field).toHaveText(/P3/)
  await expect(dialog(page)).toHaveCount(0)
  const priorities = await stored(apiRequest, project.id, task.id, "priority")
  expect(priorities[name]).toBe(3)
  expect(Object.values(priorities).filter((value) => value === 3)).toEqual([3])
})

for (const { change, before, after, alert } of [
  { change: "priority", before: "P1", after: "P3", alert: ALERTS.priority },
  { change: "status", before: "Active", after: "Future", alert: ALERTS.status },
  {
    change: "Archive button",
    before: "Active",
    after: "Archived",
    alert: "Failed to Archive Eval",
  },
  {
    change: "Unarchive button",
    before: "Archived",
    after: "Active",
    alert: "Failed to Unarchive Eval",
  },
] as const) {
  test(`Eval keeps the page, and says why, when the ${change} can't change it`, async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask: { project, task },
    seededEvalResults,
  }) => {
    void registeredUser
    const field = change === "priority" ? "priority" : "status"
    const value = page.getByRole("button", {
      name: field === "priority" ? "Priority" : "Status",
    })
    const archive = page.getByRole("button", {
      name: before === "Archived" ? "Unarchive" : "Archive",
      exact: true,
    })
    const act = () =>
      change.endsWith("button") ? archive.click() : choose(page, value, after)
    const storedValue = async () =>
      (await stored(apiRequest, project.id, task.id, field))[TONE]
    if (before === "Archived") {
      const { id } = seededEvalResults.evals.tone
      const resp = await apiRequest.patch(
        `/api/projects/${project.id}/tasks/${task.id}/evals/${id}`,
        { data: { status: "archived" } },
      )
      expect(resp.ok()).toBeTruthy()
    }
    const initial = await storedValue()

    await page.goto(
      `/specs/${project.id}/${task.id}/${seededEvalResults.evals.tone.specId}`,
    )
    await expect(value).toHaveText(before, { timeout: FIRST_LOAD_TIMEOUT })

    const accept = await refuse(page, "PATCH", EVAL)
    await act()
    await closeFailure(page, alert)
    await expect(value).toHaveText(before)
    await expect(archive).toBeEnabled()
    expect(await storedValue()).toBe(initial)

    await accept()
    await page.waitForTimeout(400)
    await act()
    await expect(value).toHaveText(after)
    await expect(dialog(page)).toHaveCount(0)
    expect(await storedValue()).toBe(after === "P3" ? 3 : after.toLowerCase())
  })
}

test("Evals archives several evals, and brings them back", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask,
  seededEvalResults,
}) => {
  void registeredUser
  void seededEvalResults
  const { project, task } = seededProjectWithTask
  await openList(page, project.id, task.id)

  await openArchive(page, [REFUND, TONE])
  await confirm(page, "Archive").click()
  await expect(dialog(page)).toHaveCount(0)
  await expect(rows(page)).toHaveCount(1)
  expect(await stored(apiRequest, project.id, task.id, "status")).toEqual({
    [REFUND]: "archived",
    [TONE]: "archived",
    [COMPLETE]: "active",
  })

  await page.getByRole("button", { name: "filter", exact: true }).click()
  await page.getByRole("button", { name: "Show Archived" }).click()
  await expect(rows(page)).toHaveCount(3)
  await openArchive(page, [REFUND, TONE])
  await confirm(page, "Unarchive").click()
  await expect(dialog(page)).toHaveCount(0)
  await expect(status(page, REFUND)).toHaveText(/Active/)
  await expect(status(page, TONE)).toHaveText(/Active/)
  expect(await stored(apiRequest, project.id, task.id, "status")).toEqual({
    [REFUND]: "active",
    [TONE]: "active",
    [COMPLETE]: "active",
  })
})

test("Evals keeps the list and the selection when several evals can't be archived or brought back, and says why", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project, task },
  seededEvalResults,
}) => {
  void registeredUser
  await openList(page, project.id, task.id)
  const statuses = () => stored(apiRequest, project.id, task.id, "status")
  const close = () =>
    dialog(page).getByRole("button", { name: "Close", exact: true }).click()

  // Only one of the two fails.
  let accept = await refuse(
    page,
    "PATCH",
    new RegExp(`/api/.*/evals/${seededEvalResults.evals.tone.id}$`),
  )
  await openArchive(page, [REFUND, TONE])
  await confirm(page, "Archive").click()
  await expect(
    dialog(page).getByText(`Couldn't archive "${TONE}": Disk full.`, {
      exact: true,
    }),
  ).toBeVisible()
  await close()
  await expect(rows(page)).toHaveCount(2)
  await expect(status(page, TONE)).toHaveText(/Active/)
  await expect(status(page, COMPLETE)).toHaveText(/Active/)
  await expect(page.getByText("1 selected")).toBeVisible()
  expect(await statuses()).toEqual({
    [REFUND]: "archived",
    [TONE]: "active",
    [COMPLETE]: "active",
  })

  await accept()
  await openArchiveDialog(page)
  await confirm(page, "Archive").click()
  await expect(dialog(page)).toHaveCount(0)
  await expect(rows(page)).toHaveCount(1)
  const archived = {
    [REFUND]: "archived",
    [TONE]: "archived",
    [COMPLETE]: "active",
  }
  expect(await statuses()).toEqual(archived)

  // Both fail, for the same reason.
  await page.getByRole("button", { name: "filter", exact: true }).click()
  await page.getByRole("button", { name: "Show Archived" }).click()
  await expect(rows(page)).toHaveCount(3)
  accept = await refuse(page, "PATCH", EVAL)
  await openArchive(page, [REFUND, TONE])
  await confirm(page, "Unarchive").click()
  await expect(
    dialog(page).getByText(
      /^\s*Couldn't unarchive "(.+)" and "(.+)": Disk full\.\s*$/,
    ),
  ).toBeVisible()
  await expect(dialog(page)).toContainText(REFUND)
  await expect(dialog(page)).toContainText(TONE)
  await close()
  await expect(page.getByText("2 selected")).toBeVisible()
  expect(await statuses()).toEqual(archived)

  await accept()
  await openArchiveDialog(page)
  await confirm(page, "Unarchive").click()
  await expect(dialog(page)).toHaveCount(0)
  await expect(status(page, TONE)).toHaveText(/Active/)
  expect(await statuses()).toEqual({
    [REFUND]: "active",
    [TONE]: "active",
    [COMPLETE]: "active",
  })
})

test("Evals says how many evals couldn't be archived when there are too many to name, and keeps them selected", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  const names = ["Eval 1", "Eval 2", "Eval 3", "Eval 4"]
  const api = projectApi(apiRequest, project.id)
  for (const name of names) {
    await api.post(`/tasks/${task.id}/specs`, {
      name,
      definition: REFUNDS,
      properties: {
        spec_type: "desired_behaviour",
        desired_behaviour_description: REFUNDS,
      },
      tags: [],
    })
  }
  await page.goto(`/specs/${project.id}/${task.id}`)
  await expect(rows(page)).toHaveCount(4, { timeout: FIRST_LOAD_TIMEOUT })
  const accept = await refuse(page, "PATCH", EVAL)
  await openArchive(page, names)
  await confirm(page, "Archive").click()
  await expect(
    dialog(page).getByText("Couldn't archive 4 evals: Disk full.", {
      exact: true,
    }),
  ).toBeVisible()
  await dialog(page).getByRole("button", { name: "Close", exact: true }).click()
  await expect(page.getByText("4 selected")).toBeVisible()

  await accept()
  await openArchiveDialog(page)
  await confirm(page, "Archive").click()
  await expect(dialog(page)).toHaveCount(0)
  const statuses = await stored(apiRequest, project.id, task.id, "status")
  expect(Object.values(statuses)).toEqual(names.map(() => "archived"))
})
