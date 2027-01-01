import type { APIRequestContext, Page } from "@playwright/test"
import { expect, test } from "./fixtures"
import {
  closeFailure,
  FIRST_LOAD_TIMEOUT,
  followLink,
  hold,
  refuse,
} from "./page_actions"
import { projectApi } from "./same_page_data"

// A link from one run to another keeps the first one on the page until the second
// has loaded. Delete goes to the run in the address, so it has to wait for that, and
// a question about the first run can't stay open.

const dialog = (page: Page) => page.locator("dialog[open]")
const deleteButton = (page: Page) =>
  page.locator('button:has(img[src="/images/delete.svg"])')
const failure = (page: Page) => page.getByText("Disk full")

async function seedRuns(
  apiRequest: APIRequestContext,
  project: string,
  task: string,
) {
  const api = projectApi(apiRequest, project)
  const add = async (input: string) => {
    const run = await api.post(`/tasks/${task}/runs`, {
      input,
      output: `Answer: ${input}`,
      model_name: "gpt_4o",
      model_provider: "openai",
      adapter_name: "manual",
    })
    return run.id
  }
  const refund = await add("Ask about refunds.")
  const order = await add("Ask about orders.")
  return {
    refund,
    order,
    href: (id: string) => `/dataset/${project}/${task}/${id}/run`,
    path: (id: string) => new RegExp(`/api/.*/runs/${id}$`),
    rating: async (id: string) =>
      (
        await api.get<{ output: { rating: { value: number } | null } }>(
          `/tasks/${task}/runs/${id}`,
        )
      ).output.rating?.value ?? null,
    /** The runs the server has. */
    stored: async () =>
      (await api.get<{ id: string }[]>(`/tasks/${task}/runs`))
        .map((run) => run.id)
        .sort(),
  }
}

test("Dataset Run: Delete waits for the run that a link opens, and deletes that one", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  const runs = await seedRuns(apiRequest, project.id, task.id)
  const both = [runs.refund, runs.order].sort()

  await page.goto(runs.href(runs.refund))
  await expect(page.getByText("Ask about refunds.").first()).toBeVisible({
    timeout: FIRST_LOAD_TIMEOUT,
  })
  await expect(deleteButton(page)).toBeEnabled()
  const answer = await hold(page, "GET", runs.path(runs.order))
  await followLink(page, runs.href(runs.order))
  await expect(page.getByText("Ask about refunds.").first()).toBeVisible()
  await expect(page.locator("button:disabled .loading")).toBeVisible()
  await expect(deleteButton(page)).toHaveCount(0)
  await page.keyboard.press("Delete")
  await expect(dialog(page)).toHaveCount(0)

  await answer()
  await expect(page.getByText("Ask about orders.").first()).toBeVisible()
  await deleteButton(page).click()
  const accept = await refuse(page, "DELETE", runs.path(runs.order))
  const confirm = dialog(page).getByRole("button", { name: "Delete" })
  await confirm.click()
  await expect(
    page.getByText("Unexpected error: Disk full", { exact: true }),
  ).toBeVisible()
  expect(await runs.stored()).toEqual(both)
  await dialog(page).getByRole("button", { name: "Close dialog" }).click()

  await accept()
  await deleteButton(page).click()
  await confirm.click()
  await expect(page.getByText("Run Deleted")).toBeVisible()
  expect(await runs.stored()).toEqual([runs.refund])
})

test("Dataset Run: a run that can't be loaded offers no Delete, and doesn't hide the next one", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  const runs = await seedRuns(apiRequest, project.id, task.id)
  // The closed Raw Data dialog has it in quotes.
  const refund = page.getByText("Ask about refunds.", { exact: true })

  await page.goto(runs.href(runs.refund))
  await expect(refund).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  const accept = await refuse(page, "GET", runs.path(runs.order))
  await followLink(page, runs.href(runs.order))
  await expect(failure(page)).toBeVisible()
  await expect(page.getByText(`Run ID: ${runs.order}`)).toBeVisible()
  await expect(refund).toHaveCount(0)
  await expect(deleteButton(page)).toHaveCount(0)
  await page.keyboard.press("Delete")
  await expect(dialog(page)).toHaveCount(0)

  await page.goBack()
  await expect(refund).toBeVisible()
  await expect(page.getByText(`Run ID: ${runs.refund}`)).toBeVisible()
  await expect(failure(page)).toHaveCount(0)
  await expect(deleteButton(page)).toBeEnabled()

  await accept()
  await followLink(page, runs.href(runs.order))
  await expect(page.getByText("Ask about orders.").first()).toBeVisible()
  await expect(failure(page)).toHaveCount(0)
  await expect(deleteButton(page)).toBeEnabled()
})

for (const move of ["the arrow key", "Back"]) {
  test(`Dataset Run: ${move} closes the Delete dialog, and doesn't delete the next run`, async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask: { project, task },
  }) => {
    void registeredUser
    const runs = await seedRuns(apiRequest, project.id, task.id)
    const both = [runs.refund, runs.order].sort()
    const row = (text: string) => page.locator("tbody tr", { hasText: text })
    const opened = (id: string) => page.getByText(`Run ID: ${id}`)

    await page.goto(`/dataset/${project.id}/${task.id}`)
    await expect(row("orders")).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
    // The newest run is first, so the arrow leads from the orders to the refunds.
    await row("orders").click()
    await expect(opened(runs.order)).toBeVisible({
      timeout: FIRST_LOAD_TIMEOUT,
    })
    if (move === "Back") {
      await page.keyboard.press("ArrowRight")
      await expect(opened(runs.refund)).toBeVisible()
    }
    const left = move === "Back" ? runs.refund : runs.order
    const next = move === "Back" ? runs.order : runs.refund

    await deleteButton(page).click()
    await expect(dialog(page)).toBeVisible()
    if (move === "Back") await page.goBack()
    else await page.keyboard.press("ArrowRight")
    await expect(opened(next)).toBeVisible()
    await expect.soft(dialog(page)).toHaveCount(0)
    const confirm = dialog(page).getByRole("button", { name: "Delete" })
    if (await confirm.isVisible()) await confirm.click()
    await page.waitForTimeout(500)
    expect(await runs.stored()).toEqual(both)

    await deleteButton(page).click()
    await confirm.click()
    await expect(page.getByText("Run Deleted")).toBeVisible()
    expect(await runs.stored()).toEqual([left])
  })
}

const star = (page: Page, count: number) =>
  page.locator("input.mask-star-2").nth(count - 1)

test("Dataset Run: Back shows the answer of the run in the address, and rates that one", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  const runs = await seedRuns(apiRequest, project.id, task.id)
  const answer = (text: string) => page.getByText(`Answer: ${text}`).first()

  await page.goto(runs.href(runs.refund))
  await expect(answer("Ask about refunds.")).toBeVisible({
    timeout: FIRST_LOAD_TIMEOUT,
  })
  await followLink(page, runs.href(runs.order))
  await expect(answer("Ask about orders.")).toBeVisible()
  await star(page, 2).click()
  await expect.poll(() => runs.rating(runs.order)).toBe(2)

  await page.goBack()
  await expect(page.getByText(`Run ID: ${runs.refund}`)).toBeVisible()
  await expect(answer("Ask about refunds.")).toBeVisible()
  await expect(page.getByText("Answer: Ask about orders.")).toHaveCount(0)
  await star(page, 4).click()
  await expect.poll(() => runs.rating(runs.refund)).toBe(4)
  expect(await runs.rating(runs.order)).toBe(2)
})

for (const { kind, more } of [
  { kind: "a run", more: {} },
  { kind: "a conversation", more: { turn_mode: "multiturn" } },
]) {
  test(`Dataset Run: the stars under the mouse aren't the rating of the next one, for ${kind}`, async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask: { project },
  }) => {
    void registeredUser
    const task = await projectApi(apiRequest, project.id).post("/tasks", {
      name: "Support",
      instruction: "Answer questions.",
      ...more,
    })
    const runs = await seedRuns(apiRequest, project.id, task.id)
    const stars = page.locator("input.mask-star-2:checked")
    // High enough to show the stars of each run at the same place.
    await page.setViewportSize({ width: 1440, height: 1400 })

    // From the list, the arrow keys lead from one run to the next.
    await page.goto(`/dataset/${project.id}/${task.id}`)
    const rows = page.locator("tbody tr")
    await expect(rows).toHaveCount(2, { timeout: FIRST_LOAD_TIMEOUT })
    await rows.first().click()
    await expect(page.getByText(/^Run ID: /)).toBeVisible()
    const first = page.url().split("/").at(-2)!
    const second = first === runs.refund ? runs.order : runs.refund
    await star(page, 3).click()
    await expect.poll(() => runs.rating(first)).toBe(3)

    await page.keyboard.press("ArrowRight")
    await expect(page.getByText(`Run ID: ${second}`)).toBeVisible()
    await expect(page.getByText(second, { exact: true })).toBeVisible()
    await page.waitForTimeout(300)
    await expect(stars).toHaveCount(0)

    // They still follow the mouse, and a click still rates this run.
    await star(page, 2).hover()
    await expect(stars).toHaveCount(1)
    await star(page, 4).click()
    await expect.poll(() => runs.rating(second)).toBe(4)
    await page.goBack()
    await expect(page.getByText(first, { exact: true })).toBeVisible()
    await page.waitForTimeout(300)
    await expect(star(page, 3)).toBeChecked()
    expect(await runs.rating(first)).toBe(3)
  })
}

test("Dataset Run: a late answer about Delete marks only the run that was deleted", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  const runs = await seedRuns(apiRequest, project.id, task.id)
  const order = page.getByText("Ask about orders.", { exact: true })

  await page.goto(runs.href(runs.refund))
  await expect(page.getByText("Ask about refunds.").first()).toBeVisible({
    timeout: FIRST_LOAD_TIMEOUT,
  })
  const answer = await hold(page, "DELETE", runs.path(runs.refund))
  await deleteButton(page).click()
  await dialog(page).getByRole("button", { name: "Delete" }).click()
  await expect.poll(runs.stored).toEqual([runs.order])
  await followLink(page, runs.href(runs.order))
  await expect(order).toBeVisible()
  await answer()

  await page.waitForTimeout(300)
  await expect(order).toBeVisible()
  await expect(page.getByText("Run Deleted")).toHaveCount(0)
  await page.goBack()
  await expect(page.getByText("Run Deleted")).toBeVisible()
})

test("Dataset Run: a Delete that fails after the person has moved on says so, and leaves the open run alone", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  const runs = await seedRuns(apiRequest, project.id, task.id)
  const both = [runs.refund, runs.order].sort()
  const refund = page.getByText("Ask about refunds.", { exact: true })
  const order = page.getByText("Ask about orders.", { exact: true })
  const confirm = dialog(page).getByRole("button", { name: "Delete" })
  const path = runs.path(runs.refund)

  await page.goto(runs.href(runs.refund))
  await expect(refund).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  let refuseNow = await hold(page, "DELETE", path, { refused: true })
  await deleteButton(page).click()
  await confirm.click()
  await followLink(page, runs.href(runs.order))
  await expect(order).toBeVisible()
  await refuseNow()
  await expect(
    dialog(page).getByText("Disk full", { exact: true }),
  ).toBeVisible()
  await closeFailure(page, "Failed to Delete Run")
  await expect(order).toBeVisible()
  await expect(page.getByText("Run Deleted")).toHaveCount(0)

  // Also when the question about the open run is there by then.
  await page.goBack()
  await expect(refund).toBeVisible()
  refuseNow = await hold(page, "DELETE", path, { refused: true })
  await deleteButton(page).click()
  await confirm.click()
  await followLink(page, runs.href(runs.order))
  await expect(order).toBeVisible()
  await deleteButton(page).click()
  await refuseNow()
  const alert = dialog(page).filter({ hasText: "Failed to Delete Run" })
  await alert.getByRole("button", { name: "OK" }).click()
  await expect(confirm).toBeVisible()
  await expect(dialog(page).getByText("Disk full")).toHaveCount(0)
  await page.keyboard.press("Escape")

  // Also when the page is gone.
  await page.goBack()
  await expect(refund).toBeVisible()
  refuseNow = await hold(page, "DELETE", path, { refused: true })
  await deleteButton(page).click()
  await confirm.click()
  await followLink(page, "/settings")
  await refuseNow()
  await closeFailure(page, "Failed to Delete Run")
  expect(await runs.stored()).toEqual(both)
})

test("Dataset Run: a run that's still loading isn't called missing", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  const runs = await seedRuns(apiRequest, project.id, task.id)
  await refuse(page, "GET", runs.path(runs.refund))
  await page.goto(runs.href(runs.refund))
  await expect(failure(page)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })

  const answer = await hold(page, "GET", runs.path(runs.order))
  await followLink(page, runs.href(runs.order))
  await expect(page.getByText(`Run ID: ${runs.order}`)).toBeVisible()
  await expect(failure(page)).toHaveCount(0)
  await expect(page.getByText("Run not found")).toHaveCount(0)
  await answer()
  await expect(page.getByText("Ask about orders.").first()).toBeVisible()
})
