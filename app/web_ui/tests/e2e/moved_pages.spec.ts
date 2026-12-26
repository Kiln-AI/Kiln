import type { APIRequestContext } from "@playwright/test"
import { expect, test } from "./fixtures"
import { FIRST_LOAD_TIMEOUT } from "./page_actions"

type Ids = {
  project: string
  task: string
  runConfig: string
  subAgent: string
}

type MovedPage = {
  heading: string
  oldPath: (ids: Ids) => string
  newPath: (ids: Ids) => string
  query: (ids: Ids) => string
}

const MOVED_PAGES: MovedPage[] = [
  {
    heading: "Create Run Configuration",
    oldPath: ({ project, task }) =>
      `/optimize/${project}/${task}/run_config/create`,
    newPath: ({ project, task }) => `/run_configs/${project}/${task}/create`,
    query: () => "?model=openai%2Fgpt_4o",
  },
  {
    heading: "Run Configuration",
    oldPath: ({ project, task, runConfig }) =>
      `/optimize/${project}/${task}/run_config/${runConfig}`,
    newPath: ({ project, task, runConfig }) =>
      `/run_configs/${project}/${task}/${runConfig}`,
    query: () => "?from=report",
  },
  {
    heading: "Experiment Evolution",
    oldPath: ({ project, task }) =>
      `/optimize/${project}/${task}/experiment_lineage`,
    newPath: ({ project, task }) =>
      `/optimize/${project}/${task}/experiment_evolution`,
    query: ({ runConfig }) => `?selected=${runConfig}`,
  },
  {
    heading: "Sub-Agents",
    oldPath: ({ project }) => `/tools/${project}/kiln_task_tools`,
    newPath: ({ project }) => `/sub_agents/${project}`,
    query: () => "?from=report",
  },
  {
    heading: "Add Sub-Agent",
    oldPath: ({ project }) => `/tools/${project}/add_tools/kiln_task`,
    newPath: ({ project }) => `/sub_agents/${project}/add`,
    query: () => "?name=refund_agent&description=Decides%20on%20refunds",
  },
  {
    heading: "Kiln Task as Sub-Agent",
    oldPath: ({ project, subAgent }) =>
      `/tools/${project}/kiln_task/${subAgent}`,
    newPath: ({ project, subAgent }) => `/sub_agents/${project}/${subAgent}`,
    query: () => "?from=report",
  },
]

/** Creates a run config, and a sub-agent that runs it. */
async function seedPages(
  apiRequest: APIRequestContext,
  project: string,
  task: string,
): Promise<Ids> {
  async function create(path: string, data: object): Promise<string> {
    const resp = await apiRequest.post(`/api/projects/${project}${path}`, {
      data,
    })
    expect(resp.ok(), `POST ${path}: ${await resp.text()}`).toBeTruthy()
    return ((await resp.json()) as { id: string }).id
  }

  const runConfig = await create(`/tasks/${task}/run_configs`, {
    name: "Original agent",
    run_config_properties: {
      type: "kiln_agent",
      model_name: "gpt_4o",
      model_provider_name: "openai",
      prompt_id: "simple_prompt_builder",
      structured_output_mode: "default",
    },
  })
  const subAgent = await create("/kiln_task_tool", {
    name: "refund_agent",
    description: "Decides on refunds",
    task_id: task,
    run_config_id: runConfig,
    is_archived: false,
  })
  return { project, task, runConfig, subAgent }
}

for (const { heading, oldPath, newPath, query } of MOVED_PAGES) {
  test(`the old path of ${heading} opens its new one with the query string, and Back skips it`, async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask: { project, task },
  }) => {
    void registeredUser
    const ids = await seedPages(apiRequest, project.id, task.id)
    await page.goto("/settings")
    await expect(
      page.getByRole("heading", { name: "Settings", exact: true }),
    ).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })

    await page.goto(oldPath(ids) + query(ids))
    await expect(
      page.getByRole("heading", { name: heading, exact: true }),
    ).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
    await expect(page).toHaveURL(newPath(ids) + query(ids))

    await page.goBack()
    await expect(page).toHaveURL("/settings")
    await expect(
      page.getByRole("heading", { name: "Settings", exact: true }),
    ).toBeVisible()
  })
}
