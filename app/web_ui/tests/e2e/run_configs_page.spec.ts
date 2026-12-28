import { seedEvalResults } from "./eval_results_data"
import { expect, test } from "./fixtures"
import { FIRST_LOAD_TIMEOUT, pick } from "./page_actions"

test("Compare Overview on Run Configs opens on the core evals by cost, and keeps the metrics and scales picked for its axes after a reload", async ({
  page,
  registeredUser,
  seededProjectWithTask,
  seededEvalResults,
}) => {
  void registeredUser
  void seededEvalResults
  const { project, task } = seededProjectWithTask
  await page.goto(`/run_configs/${project.id}/${task.id}`)
  await expect(page.getByText("Compare Overview", { exact: true })).toBeVisible(
    { timeout: FIRST_LOAD_TIMEOUT },
  )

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

test("Run Configs asks for an eval until two run configs have scores, then shows the chart", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask,
}) => {
  void registeredUser
  const { project, task } = seededProjectWithTask
  const chart = page.getByRole("img", {
    name: "Scatter chart of Avg Score, Evals Tagged core by Avg Cost.",
  })
  const createAnEval = page.getByRole("link", { name: "Create an Eval" })
  for (const name of ["First", "Second"]) {
    const response = await apiRequest.post(
      `/api/projects/${project.id}/tasks/${task.id}/run_configs`,
      {
        data: {
          name,
          run_config_properties: {
            type: "kiln_agent",
            model_name: "gpt_4o",
            model_provider_name: "openai",
            prompt_id: "simple_prompt_builder",
            structured_output_mode: "default",
          },
        },
      },
    )
    expect(response.ok(), `POST run config ${name}`).toBeTruthy()
  }

  await page.goto(`/run_configs/${project.id}/${task.id}`)
  await expect(createAnEval).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  await expect(chart).toHaveCount(0)

  await createAnEval.click()
  await expect(page.getByRole("heading", { name: "Create Eval" })).toBeVisible({
    timeout: FIRST_LOAD_TIMEOUT,
  })

  await seedEvalResults(apiRequest, project.id, task.id)
  await page.getByRole("link", { name: "Run Configs", exact: true }).click()

  await expect(chart).toBeVisible()
  await expect(createAnEval).toHaveCount(0)
})
