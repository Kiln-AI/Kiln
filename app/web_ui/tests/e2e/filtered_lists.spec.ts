import type { Page } from "@playwright/test"
import { expect, test } from "./fixtures"
import { FIRST_LOAD_TIMEOUT } from "./page_actions"

const nothingMatches = (page: Page) =>
  page.getByText("Nothing matches this filter.")
const clearFilter = (page: Page) =>
  page.getByRole("button", { name: "Clear Filter" })
/** The number of tags it filters by is part of its name. */
const filterButton = (page: Page, count: string) =>
  page.getByRole("button", { name: `filter${count}`, exact: true })
const rows = (page: Page) => page.locator("tbody tr")
const selectButton = (page: Page) =>
  page.getByRole("button", { name: "Select", exact: true })

test("Evals says when a tag filter matches nothing, and clears it", async ({
  page,
  registeredUser,
  seededProjectWithTask,
  seededEvalResults,
}) => {
  void registeredUser
  void seededEvalResults
  const { project, task } = seededProjectWithTask
  const evalsUrl = `/specs/${project.id}/${task.id}`

  await page.goto(`${evalsUrl}?tags=billing`)
  await expect(rows(page)).toHaveCount(1, { timeout: FIRST_LOAD_TIMEOUT })
  await expect(rows(page)).toContainText("Follows refund policy")
  await expect(nothingMatches(page)).toHaveCount(0)

  await page.goto(`${evalsUrl}?tags=billing&tags=gifts`)
  await expect(nothingMatches(page)).toBeVisible()
  await expect(filterButton(page, " 2")).toBeVisible()
  await expect(page.locator("table")).toHaveCount(0)

  await clearFilter(page).click()
  await expect(rows(page)).toHaveCount(3)
  await expect(nothingMatches(page)).toHaveCount(0)
  await expect(filterButton(page, "")).toBeVisible()
  await expect(page).toHaveURL(evalsUrl)

  await page.reload()
  await expect(rows(page)).toHaveCount(3)
})

test("Evals lets go of a selection when its only match is archived", async ({
  page,
  registeredUser,
  seededProjectWithTask,
  seededEvalResults,
}) => {
  void registeredUser
  void seededEvalResults
  const { project, task } = seededProjectWithTask
  await page.goto(`/specs/${project.id}/${task.id}?tags=billing`)
  await expect(rows(page)).toHaveCount(1, { timeout: FIRST_LOAD_TIMEOUT })

  await selectButton(page).click()
  await rows(page).getByRole("checkbox").click()
  await expect(page.getByText("1 selected")).toBeVisible()
  await rows(page).getByRole("button", { name: "Status" }).click()
  await rows(page).getByRole("button", { name: "Archived" }).click()
  await expect(nothingMatches(page)).toBeVisible()

  await page.getByRole("button", { name: "Cancel Selection" }).click()
  await expect(filterButton(page, " 1")).toBeVisible()
  await expect(selectButton(page)).toHaveCount(0)

  await clearFilter(page).click()
  await expect(rows(page)).toHaveCount(2)
  await selectButton(page).click()
  await expect(page.getByText("0 selected")).toBeVisible()
})

test("Dataset says when a tag filter matches nothing, and clears it", async ({
  page,
  registeredUser,
  seededProjectWithTask,
  seededEvalResults,
}) => {
  void registeredUser
  void seededEvalResults
  const { project, task } = seededProjectWithTask
  const datasetUrl = `/dataset/${project.id}/${task.id}`

  await page.goto(`${datasetUrl}?tags=train_follows_refund_policy`)
  await expect(rows(page)).toHaveCount(4, { timeout: FIRST_LOAD_TIMEOUT })
  await expect(nothingMatches(page)).toHaveCount(0)

  await page.goto(`${datasetUrl}?tags=gifts`)
  await expect(nothingMatches(page)).toBeVisible()
  await expect(filterButton(page, " 1")).toBeVisible()
  await expect(page.locator("table")).toHaveCount(0)

  await clearFilter(page).click()
  await expect(rows(page)).toHaveCount(10)
  await expect(nothingMatches(page)).toHaveCount(0)
  await expect(filterButton(page, "")).toBeVisible()
  await expect(page).toHaveURL(`${datasetUrl}?page=1`)

  await page.reload()
  await expect(rows(page)).toHaveCount(10)
})
