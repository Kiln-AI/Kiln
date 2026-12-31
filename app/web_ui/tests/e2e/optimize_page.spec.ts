import { expect, type APIRequestContext } from "@playwright/test"
import { test } from "./fixtures"
import { FIRST_LOAD_TIMEOUT } from "./page_actions"

type Post = <T>(path: string, data: object) => Promise<T>

function postTo(apiRequest: APIRequestContext, taskUrl: string): Post {
  return async (path, data) => {
    const resp = await apiRequest.post(`${taskUrl}${path}`, { data })
    expect(resp.ok(), `POST ${path}: ${await resp.text()}`).toBeTruthy()
    return await resp.json()
  }
}

test("Select Judge on Optimize opens the judges of the eval, and a default judge there makes the task ready", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  const post = postTo(
    apiRequest,
    `/api/projects/${project.id}/tasks/${task.id}`,
  )
  await post("/run_configs", {
    name: "Fast",
    run_config_properties: {
      type: "kiln_agent",
      model_name: "gpt_4o",
      model_provider_name: "openai",
      prompt_id: "simple_prompt_builder",
      structured_output_mode: "default",
    },
  })
  const spec = await post<{ id: string; eval_id: string }>("/specs", {
    name: "Follows refund policy",
    definition: "The agent follows the refund policy.",
    properties: {
      spec_type: "desired_behaviour",
      desired_behaviour_description: "The agent follows the refund policy.",
    },
    tags: [],
  })
  await post(`/evals/${spec.eval_id}/create_llm_judge_config`, {
    name: "House judge",
    model_name: "gpt_4o",
    provider: "openai",
    g_eval: false,
  })

  const optimizeUrl = `/optimize/${project.id}/${task.id}`
  await page.goto(optimizeUrl)
  await expect(
    page.getByRole("heading", { name: "One Step Before You Can Tune" }),
  ).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
  await page.getByRole("link", { name: "Select Judge" }).click()

  await expect(page).toHaveURL(
    `/specs/${project.id}/${task.id}/${spec.id}/${spec.eval_id}/eval_configs`,
  )
  await page.getByRole("button", { name: "Set as Default" }).click()
  await expect(page.getByRole("button", { name: /^Default/ })).toBeVisible()

  await page.goto(optimizeUrl)
  await expect(
    page.getByRole("heading", { name: "Ready to Tune" }),
  ).toBeVisible()
  await expect(page.getByRole("link", { name: "Select Judge" })).toHaveCount(0)
})

for (const { kind, template, path, page_title, button } of [
  {
    kind: "an eval without a spec",
    template: "toxicity",
    path: "eval_configs",
    page_title: "Compare Judges",
    button: "Add Judge",
  },
  {
    kind: "a RAG eval",
    template: "rag",
    path: "compare_run_configs",
    page_title: "Compare Run Configs",
    button: "Create Judge",
  },
]) {
  test(`Select Judge on Optimize opens the page where ${kind} gets its first judge`, async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask: { project, task },
  }) => {
    void registeredUser
    const post = postTo(
      apiRequest,
      `/api/projects/${project.id}/tasks/${task.id}`,
    )
    const { id } = await post<{ id: string }>("/create_evaluator", {
      name: "Refunds",
      template,
      evaluation_data_type:
        template === "rag" ? "reference_answer" : "final_answer",
    })

    await page.goto(`/optimize/${project.id}/${task.id}`)
    await page
      .getByRole("link", { name: "Select Judge" })
      .click({ timeout: FIRST_LOAD_TIMEOUT })

    await expect(page).toHaveURL(
      `/specs/${project.id}/${task.id}/legacy/${id}/${path}`,
    )
    await expect(
      page.getByRole("heading", { name: page_title, exact: true }),
    ).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
    await expect(page.getByRole("link", { name: button })).toBeVisible()
  })
}

test("Experiment Evolution shows every changed setting in full", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  const post = postTo(
    apiRequest,
    `/api/projects/${project.id}/tasks/${task.id}`,
  )
  const runConfig = (settings: object) => ({
    type: "kiln_agent",
    model_name: "gpt_4o",
    model_provider_name: "openai",
    prompt_id: "simple_prompt_builder",
    structured_output_mode: "default",
    ...settings,
  })
  const parent = await post<{ id: string }>("/run_configs", {
    name: "Parent",
    run_config_properties: runConfig({}),
  })
  const child = await post<{ id: string }>("/run_configs", {
    name: "Child",
    provenance: { origin: "human", derived_from_ids: [parent.id] },
    run_config_properties: runConfig({
      temperature: 0.8,
      top_p: 0.5,
      thinking_level: "high",
      structured_output_mode: "json_schema",
    }),
  })

  await page.goto(
    `/optimize/${project.id}/${task.id}/experiment_evolution?selected=${child.id}`,
  )
  const changes = page.getByTestId("lineage-change-rows")
  await expect(changes).toContainText(/Temperature 0\.8.*Structured Output/, {
    timeout: FIRST_LOAD_TIMEOUT,
  })
  const cutOff = await changes.locator("div").evaluateAll((elements) =>
    elements
      .filter((element) => !element.closest("dialog"))
      .filter((element) => element.scrollWidth > element.clientWidth)
      .map((element) => element.textContent?.trim()),
  )
  expect(cutOff).toEqual([])
})
