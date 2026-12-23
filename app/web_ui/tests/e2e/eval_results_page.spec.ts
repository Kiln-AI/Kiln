import type { Locator, Page } from "@playwright/test"
import { outputText, TEST_CASES } from "./eval_results_data"
import { expect, test } from "./fixtures"

// The first visit to a page waits for vite to compile it.
const FIRST_LOAD_TIMEOUT = 20_000

const TEST_SET_WARNING = "Are you sure you want to view the test set?"

function fastAgentRow(page: Page): Locator {
  return page.getByRole("row").filter({ hasText: "Fast agent" })
}

/** The dialog that's open. A closed one still counts as visible. */
function openDialog(page: Page): Locator {
  return page.locator("dialog[open]")
}

/** Opens Fast agent's results from the eval's list of run configs. */
async function openResults(page: Page, runConfigsUrl: string) {
  await page.goto(runConfigsUrl)
  await fastAgentRow(page)
    .getByRole("link", { name: "View Data" })
    .click({ timeout: FIRST_LOAD_TIMEOUT })
  await expect(
    openDialog(page).getByRole("heading", { name: TEST_SET_WARNING }),
  ).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  // The results have loaded, and none of the test cases is on the page.
  await expect(page.getByText("The test cases are hidden")).toBeVisible()
  await expect(page.getByText(TEST_CASES[0])).toHaveCount(0)
}

test("Cancel on the eval results' test-set warning goes back a page", async ({
  page,
  registeredUser,
  seededProjectWithTask: { project, task },
  seededEvalResults: { evals },
}) => {
  void registeredUser
  const { id, specId } = evals.refund
  const runConfigsUrl = `/specs/${project.id}/${task.id}/${specId}/${id}/compare_run_configs`
  await openResults(page, runConfigsUrl)

  await openDialog(page).getByRole("button", { name: "Cancel" }).click()

  await expect(page).toHaveURL(runConfigsUrl)
  await expect(fastAgentRow(page)).toBeVisible()
})

test("Look Anyways shows the test cases on the eval results page", async ({
  page,
  registeredUser,
  seededProjectWithTask: { project, task },
  seededEvalResults: { evals },
}) => {
  void registeredUser
  const { id, specId } = evals.refund
  await openResults(
    page,
    `/specs/${project.id}/${task.id}/${specId}/${id}/compare_run_configs`,
  )

  await openDialog(page).getByRole("button", { name: "Look Anyways" }).click()

  await expect(openDialog(page)).toHaveCount(0)
  for (const input of TEST_CASES) {
    await expect(
      page.getByText(outputText("Fast agent", input), { exact: true }),
    ).toBeVisible()
  }
  await expect(page.getByText("The test cases are hidden")).toHaveCount(0)
})
