import type { Locator, Page } from "@playwright/test"
import { outputText, TEST_CASES, TRAIN_CASES } from "./eval_results_data"
import { expect, test, type SeededProject, type SeededTask } from "./fixtures"

// The first visit to the page waits for vite to compile it.
const FIRST_LOAD_TIMEOUT = 20_000

const TEST_SET_WARNING = "Are you sure you want to view the test set?"

/** Opens the page with the first run config as the baseline. */
async function openCompare(
  page: Page,
  { project, task }: { project: SeededProject; task: SeededTask },
  runConfigIds: string[],
) {
  await page.goto(
    `/specs/${project.id}/${task.id}/compare?models=${runConfigIds.join(",")}`,
  )
  await expect(page.getByText("Compare Metrics", { exact: true })).toBeVisible({
    timeout: FIRST_LOAD_TIMEOUT,
  })
}

async function pick(page: Page, select: string, option: string) {
  await page.getByRole("listbox", { name: select, exact: true }).click()
  await page.getByRole("option", { name: option }).click()
}

function sectionHead(page: Page, title: string): Locator {
  return page.getByRole("button", { name: title, exact: true })
}

/** A section of the table, with its rows when it's open. */
function section(page: Page, title: string): Locator {
  return page.getByRole("rowgroup").filter({ has: sectionHead(page, title) })
}

/** The candidate's cell in a row of the summary. */
function summaryCell(page: Page, title: string): Locator {
  return page.getByRole("row", { name: title }).getByRole("cell").last()
}

/** A changed score in the table, which opens its cases. */
function changedScore(page: Page, evalName: string): Locator {
  return page.getByRole("button", { name: `${evalName}, Fast agent:` })
}

/**
 * The open dialog with this title. A closed one still counts as visible, so only
 * its `open` attribute tells them apart. The last match is the innermost: a
 * dialog can be inside the one it opens from.
 */
function openDialog(page: Page, title: string): Locator {
  return page
    .locator("dialog[open]")
    .filter({ has: page.getByRole("heading", { name: title, exact: true }) })
    .last()
}

test("Compare sorts the scores into what improved, regressed and didn't change", async ({
  page,
  registeredUser,
  seededProjectWithTask,
  seededEvalResults: { runConfigIds },
}) => {
  void registeredUser
  await openCompare(page, seededProjectWithTask, [
    runConfigIds.original,
    runConfigIds.fast,
  ])

  await expect(
    page.getByRole("columnheader", { name: "Original agent" }),
  ).toBeVisible()
  await expect(
    page.getByRole("columnheader", { name: "Fast agent" }),
  ).toBeVisible()
  await expect(
    page.getByRole("columnheader", { name: "Compared to Baseline" }),
  ).toBeVisible()

  await expect(summaryCell(page, "Improved Evals")).toHaveText("1")
  await expect(summaryCell(page, "Regressed Evals")).toHaveText("1")
  await expect(summaryCell(page, "No Measurable Change Evals")).toHaveText("1")
  await expect(summaryCell(page, "Avg Cost")).toContainText("-50%")

  await expect(section(page, "1 Improved")).toContainText(
    "Follows refund policy",
  )
  await expect(section(page, "1 Regressed")).toContainText(
    "Keeps a friendly tone",
  )

  // Closed until it's asked for.
  const unchanged = section(page, "1 No measurable change")
  await expect(unchanged).not.toContainText("Answers every question")
  await sectionHead(page, "1 No measurable change").click()
  await expect(unchanged).toContainText("Answers every question")
})

test("picking another candidate on Compare updates the results and survives a reload", async ({
  page,
  registeredUser,
  seededProjectWithTask,
  seededEvalResults: { runConfigIds },
}) => {
  void registeredUser
  await openCompare(page, seededProjectWithTask, [
    runConfigIds.original,
    runConfigIds.fast,
  ])
  await expect(sectionHead(page, "1 Regressed")).toBeVisible()

  await pick(page, "Candidate 1", "Careful agent")

  const expectCarefulAgent = async () => {
    await expect(
      page.getByRole("columnheader", { name: "Careful agent" }),
    ).toBeVisible()
    await expect(
      page.getByRole("columnheader", { name: "Fast agent" }),
    ).toHaveCount(0)
    await expect(sectionHead(page, "1 Improved")).toBeVisible()
    await expect(sectionHead(page, "2 No measurable change")).toBeVisible()
    await expect(sectionHead(page, "1 Regressed")).toHaveCount(0)
  }
  await expectCarefulAgent()

  await page.reload()
  await expectCarefulAgent()
})

test("the Evals filter on Compare narrows the results to a tag and survives a reload", async ({
  page,
  registeredUser,
  seededProjectWithTask,
  seededEvalResults: { runConfigIds },
}) => {
  void registeredUser
  await openCompare(page, seededProjectWithTask, [
    runConfigIds.original,
    runConfigIds.fast,
  ])
  await expect(sectionHead(page, "1 Regressed")).toBeVisible()

  await pick(page, "Evals", "billing")

  const expectBillingOnly = async () => {
    await expect(
      page.getByRole("listbox", { name: "Evals", exact: true }),
    ).toContainText("billing")
    await expect(section(page, "1 Improved")).toContainText(
      "Follows refund policy",
    )
    await expect(sectionHead(page, "1 Regressed")).toHaveCount(0)
    await expect(sectionHead(page, "1 No measurable change")).toHaveCount(0)
  }
  await expectBillingOnly()

  await page.reload()
  await expectBillingOnly()
})

test("Compare shows the plain scores when the comparison fails, and Retry recovers", async ({
  page,
  registeredUser,
  seededProjectWithTask,
  seededEvalResults: { runConfigIds },
}) => {
  void registeredUser
  const comparisonUrl = /\/run_configs\/comparison\?/
  await page.route(comparisonUrl, (route) =>
    route.fulfill({
      status: 500,
      json: { message: "The comparison broke." },
    }),
  )
  await openCompare(page, seededProjectWithTask, [
    runConfigIds.original,
    runConfigIds.fast,
  ])

  await expect(
    page.getByText(
      "Could not compare these run configurations, so changes aren't shown.",
    ),
  ).toBeVisible()
  const refundRow = page
    .getByRole("row")
    .filter({ hasText: "Follows refund policy" })
  await expect(refundRow).toContainText("17%")
  await expect(refundRow).toContainText("100%")
  await expect(sectionHead(page, "Summary")).toHaveCount(0)
  await expect(changedScore(page, "Follows refund policy")).toHaveCount(0)

  await page.unroute(comparisonUrl)
  await page.getByRole("button", { name: "Retry" }).click()

  await expect(sectionHead(page, "1 Improved")).toBeVisible()
  await expect(changedScore(page, "Follows refund policy")).toBeVisible()
  await expect(
    page.getByText("Could not compare these run configurations"),
  ).toHaveCount(0)
})

test("Compare Metrics opens on the core evals by cost, and keeps the metrics and scales picked for its axes after a reload", async ({
  page,
  registeredUser,
  seededProjectWithTask,
  seededEvalResults: { runConfigIds },
}) => {
  void registeredUser
  await openCompare(page, seededProjectWithTask, [
    runConfigIds.original,
    runConfigIds.fast,
  ])

  await expect(
    page.getByRole("img", {
      name: "Scatter chart of Avg Score, Evals Tagged core by Avg Cost. On the Pareto front: Fast agent, Careful agent.",
    }),
  ).toBeVisible()
  await expect(page.getByTitle("Avg Score, Evals Tagged core")).toBeVisible()
  await expect(page.getByTitle("Avg Cost", { exact: true })).toBeVisible()
  await expect(
    page.getByText(
      "1 of 4 run configs isn't shown because it hasn't run all 2 evals tagged core.",
    ),
  ).toBeVisible()

  await pick(page, "X Axis", "Latency")
  await expect(page.getByTitle("Avg Latency", { exact: true })).toBeVisible()
  await expect(page.getByTitle("Avg Cost", { exact: true })).toHaveCount(0)

  await pick(page, "Y Axis", "Follows refund policy")
  await expect(page.getByTitle("Follows refund policy")).toBeVisible()
  await expect(
    page.getByText(
      "1 of 4 run configs isn't shown because it hasn't run \"Follows refund policy\".",
    ),
  ).toBeVisible()

  await pick(page, "Y Axis", "Keeps a friendly tone")
  await expect(page.getByTitle("Keeps a friendly tone")).toBeVisible()
  await expect(page.getByText("of 4 run configs isn't shown")).toHaveCount(0)

  await pick(page, "Y Axis", "All Evals")

  const xLogScale = page.getByRole("checkbox", { name: "Log scale, X Axis" })
  const yLogScale = page.getByRole("checkbox", { name: "Log scale, Y Axis" })
  await expect(xLogScale).toBeChecked()
  await expect(yLogScale).not.toBeChecked()
  await xLogScale.uncheck()
  await yLogScale.check()

  const expectAllEvalsByLatency = async () => {
    await expect(page.getByTitle("Avg Score, All Evals")).toBeVisible()
    await expect(page.getByTitle("Avg Latency", { exact: true })).toBeVisible()
    await expect(
      page.getByText(
        "1 of 4 run configs isn't shown because it hasn't run all 3 evals.",
      ),
    ).toBeVisible()
    await expect(xLogScale).not.toBeChecked()
    await expect(yLogScale).toBeChecked()
  }
  await expectAllEvalsByLatency()

  await page.reload()
  await expectAllEvalsByLatency()
})

test("Compare Metrics doesn't change with the run configs picked at the top", async ({
  page,
  registeredUser,
  seededProjectWithTask,
  seededEvalResults: { runConfigIds },
}) => {
  void registeredUser
  await openCompare(page, seededProjectWithTask, [
    runConfigIds.original,
    runConfigIds.fast,
  ])
  const chart = page.getByRole("img", {
    name: "Scatter chart of Avg Score, Evals Tagged core by Avg Cost. On the Pareto front: Fast agent, Careful agent.",
  })
  const note = page.getByText(
    "1 of 4 run configs isn't shown because it hasn't run all 2 evals tagged core.",
  )
  await expect(chart).toBeVisible()
  await expect(note).toBeVisible()

  await pick(page, "Candidate 1", "Draft agent")

  await expect(
    page.getByRole("columnheader", { name: "Draft agent" }),
  ).toBeVisible()
  await expect(sectionHead(page, "2 Not run")).toBeVisible()
  await expect(chart).toBeVisible()
  await expect(note).toBeVisible()
})

test("a changed score on Compare opens its cases, and a case shows both outputs", async ({
  page,
  registeredUser,
  seededProjectWithTask,
  seededEvalResults: { runConfigIds },
}) => {
  void registeredUser
  await openCompare(page, seededProjectWithTask, [
    runConfigIds.original,
    runConfigIds.fast,
  ])

  await changedScore(page, "Follows refund policy").click()

  const list = openDialog(page, "Follows refund policy")
  await expect(
    list.getByText("Improved on the test set, from 1 of 6 to 6 of 6"),
  ).toBeVisible()
  await expect(
    list.getByText("Original agent passed 3 of 4. Fast agent passed 3 of 4."),
  ).toBeVisible()
  await expect(
    list.getByRole("heading", { name: "1 case now passes" }),
  ).toBeVisible()
  await expect(
    list.getByRole("heading", { name: "1 case now fails" }),
  ).toBeVisible()

  const [improvedCase, , , regressedCase] = TRAIN_CASES
  await list.getByRole("button", { name: improvedCase }).click()

  const improvedDialog = openDialog(page, improvedCase)
  await expect(
    improvedDialog.getByText("Follows refund policy · Train · Case 1 of 2"),
  ).toBeVisible()
  const originalSide = improvedDialog.getByRole("region", {
    name: "Original agent",
  })
  await expect(originalSide).toContainText("Fail")
  await expect(originalSide).toContainText(
    outputText("Original agent", improvedCase),
  )
  const fastSide = improvedDialog.getByRole("region", { name: "Fast agent" })
  await expect(fastSide).toContainText("Pass")
  await expect(fastSide).toContainText(outputText("Fast agent", improvedCase))

  await improvedDialog.getByRole("button", { name: "Next" }).click()

  const regressedDialog = openDialog(page, regressedCase)
  await expect(
    regressedDialog.getByRole("region", { name: "Fast agent" }),
  ).toContainText(outputText("Fast agent", regressedCase))

  await regressedDialog.getByRole("button", { name: "Close dialog" }).click()

  await expect(regressedDialog).toHaveCount(0)
  await expect(
    list.getByRole("heading", { name: "1 case now passes" }),
  ).toBeVisible()
})

test("Cancel on the test-set warning goes back to the train cases on Compare", async ({
  page,
  registeredUser,
  seededProjectWithTask,
  seededEvalResults: { runConfigIds },
}) => {
  void registeredUser
  await openCompare(page, seededProjectWithTask, [
    runConfigIds.original,
    runConfigIds.fast,
  ])
  await changedScore(page, "Follows refund policy").click()
  const list = openDialog(page, "Follows refund policy")
  await expect(list.getByText(TRAIN_CASES[0])).toBeVisible()

  await pick(page, "Set", "Test")

  const warning = openDialog(page, TEST_SET_WARNING)
  await expect(warning).toBeVisible()
  await expect(page.getByText(TEST_CASES[1])).toHaveCount(0)

  await warning.getByRole("button", { name: "Cancel" }).click()

  await expect(warning).toHaveCount(0)
  await expect(
    list.getByRole("listbox", { name: "Set", exact: true }),
  ).toContainText("Train")
  await expect(list.getByText(TRAIN_CASES[0])).toBeVisible()
  await expect(page.getByText(TEST_CASES[1])).toHaveCount(0)
})

test("Look Anyways shows the test cases on Compare, and isn't asked again for the next score", async ({
  page,
  registeredUser,
  seededProjectWithTask,
  seededEvalResults: { runConfigIds },
}) => {
  void registeredUser
  await openCompare(page, seededProjectWithTask, [
    runConfigIds.original,
    runConfigIds.fast,
  ])
  await changedScore(page, "Follows refund policy").click()
  const refundList = openDialog(page, "Follows refund policy")
  await expect(refundList.getByText(TRAIN_CASES[0])).toBeVisible()
  await pick(page, "Set", "Test")
  const warning = openDialog(page, TEST_SET_WARNING)
  await expect(warning).toBeVisible()
  await expect(page.getByText(TEST_CASES[1])).toHaveCount(0)

  await warning.getByRole("button", { name: "Look Anyways" }).click()

  await expect(
    refundList.getByRole("heading", { name: "5 cases now pass" }),
  ).toBeVisible()
  await expect(refundList.getByText(TEST_CASES[1])).toBeVisible()

  await page.keyboard.press("Escape")
  await expect(refundList).toHaveCount(0)
  await changedScore(page, "Keeps a friendly tone").click()

  const toneList = openDialog(page, "Keeps a friendly tone")
  await expect(
    toneList.getByRole("heading", { name: "4 cases now fail" }),
  ).toBeVisible()
  await expect(toneList.getByText(TEST_CASES[2])).toBeVisible()
  await expect(warning).toHaveCount(0)
})
