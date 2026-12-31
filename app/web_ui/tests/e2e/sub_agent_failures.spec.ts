import type { APIRequestContext, Page } from "@playwright/test"
import { expect, test } from "./fixtures"
import { FIRST_LOAD_TIMEOUT, pick } from "./page_actions"

/** Makes the server refuse this request until the function it returns is called. */
async function refuse(page: Page, method: string, path: RegExp) {
  await page.route(path, (route) =>
    route.request().method() === method
      ? route.fulfill({ status: 500, json: { message: "Disk full" } })
      : route.fallback(),
  )
  return () => page.unroute(path)
}

async function seedSubAgent(
  apiRequest: APIRequestContext,
  projectId: string,
  taskId: string,
): Promise<string> {
  async function post(path: string, data: object): Promise<string> {
    const resp = await apiRequest.post(`/api/projects/${projectId}${path}`, {
      data,
    })
    expect(resp.ok(), `POST ${path}: ${await resp.text()}`).toBeTruthy()
    return (await resp.json()).id
  }
  const runConfigId = await post(`/tasks/${taskId}/run_configs`, {
    name: "Fast",
    run_config_properties: {
      type: "kiln_agent",
      model_name: "gpt_4o",
      model_provider_name: "openai",
      prompt_id: "simple_prompt_builder",
      structured_output_mode: "default",
    },
  })
  return await post("/kiln_task_tool", {
    name: "refund_expert",
    description: "Use it for refunds.",
    task_id: taskId,
    run_config_id: runConfigId,
    is_archived: false,
  })
}

/** Fills in the form, all but "When to Use It". */
async function openAddForm(page: Page, projectId: string, taskName: string) {
  await page.goto(`/sub_agents/${projectId}/add`)
  await expect(page.getByText("Task", { exact: true })).toBeVisible({
    timeout: FIRST_LOAD_TIMEOUT,
  })
  await pick(page, "Task", taskName)
  await pick(page, "Run Config", "Fast")
  const name = page.locator("#task_name")
  await name.fill("order_expert")
  return {
    name,
    whenToUse: page.locator("#task_description"),
    submit: page.getByRole("button", { name: "Add Sub-Agent" }),
  }
}

test("a sub-agent that the server refuses stays in the form, says why, and can be sent again", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask,
}) => {
  void registeredUser
  const { project, task } = seededProjectWithTask
  await seedSubAgent(apiRequest, project.id, task.id)
  const { name, whenToUse, submit } = await openAddForm(
    page,
    project.id,
    task.name,
  )
  await whenToUse.fill("Use it for orders.")

  const accept = await refuse(
    page,
    "POST",
    /\/api\/projects\/\d+\/kiln_task_tool$/,
  )
  await submit.click()
  await expect(page.getByText("Disk full")).toBeVisible()
  await expect(page).toHaveURL(`/sub_agents/${project.id}/add`)
  await expect(name).toHaveValue("order_expert")
  await expect(whenToUse).toHaveValue("Use it for orders.")

  await accept()
  await submit.click()
  await expect(page).toHaveURL(`/sub_agents/${project.id}`)
  await expect(page.getByRole("button", { name: /order_expert/ })).toBeVisible()
})

test("a sub-agent with a too long description isn't sent until it's shorter", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask,
}) => {
  void registeredUser
  const { project, task } = seededProjectWithTask
  await seedSubAgent(apiRequest, project.id, task.id)
  const { whenToUse, submit } = await openAddForm(page, project.id, task.name)
  let sent = 0
  page.on("request", (request) => {
    if (request.method() === "POST" && request.url().includes("/api/")) sent++
  })

  await whenToUse.fill("x".repeat(129))
  await expect(page.getByText("129/128")).toBeVisible()
  await submit.click()
  await expect(submit).toBeEnabled()
  await expect(page).toHaveURL(`/sub_agents/${project.id}/add`)
  expect(sent).toBe(0)

  await whenToUse.fill("x".repeat(128))
  await expect(page.getByText("/128")).toHaveCount(0)
  await submit.click()
  await expect(page).toHaveURL(`/sub_agents/${project.id}`)
  await expect(page.getByRole("button", { name: /order_expert/ })).toBeVisible()
})

test("a sub-agent that can't be archived or unarchived says why, and stays as it is", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask,
}) => {
  void registeredUser
  const { project, task } = seededProjectWithTask
  const id = await seedSubAgent(apiRequest, project.id, task.id)
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true })
  const archived = page.getByText("This sub-agent is archived")
  const failure = page.getByText("Disk full")
  const refuseEdit = () => refuse(page, "PATCH", /\/api\/projects\/\d+\/.*\d+$/)

  await page.goto(`/sub_agents/${project.id}/${id}`)
  await expect(button("Archive")).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })

  let accept = await refuseEdit()
  await button("Archive").click()
  await expect(failure).toBeVisible()
  await expect(archived).toHaveCount(0)
  await expect(button("Archive")).toBeVisible()

  await accept()
  await button("Archive").click()
  await expect(archived).toBeVisible()
  await expect(failure).toHaveCount(0)

  accept = await refuseEdit()
  await button("Unarchive").click()
  await expect(failure).toBeVisible()
  await expect(archived).toBeVisible()
  await expect(button("Unarchive")).toBeVisible()

  await accept()
  await button("Unarchive").click()
  await expect(button("Archive")).toBeVisible()
  await expect(archived).toHaveCount(0)
  await expect(failure).toHaveCount(0)
})
