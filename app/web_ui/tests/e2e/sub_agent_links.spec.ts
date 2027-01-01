import type { APIRequestContext, Page } from "@playwright/test"
import { expect, test } from "./fixtures"
import { FIRST_LOAD_TIMEOUT, followLink, hold, refuse } from "./page_actions"
import { seedSubAgent } from "./sub_agent_data"

const REFUNDS = { name: "refund_expert", description: "Use it for refunds." }
const ORDERS = { name: "order_expert", description: "Use it for orders." }

async function seedTwo(
  apiRequest: APIRequestContext,
  projectId: string,
  taskId: string,
) {
  const refunds = await seedSubAgent(apiRequest, projectId, taskId, REFUNDS)
  const orders = await seedSubAgent(apiRequest, projectId, taskId, ORDERS)
  /** What the server has for both sub-agents. */
  async function stored() {
    const read = async (id: string) => {
      const url = `/api/projects/${projectId}/tool_servers/${id}`
      const { properties } = await (await apiRequest.get(url)).json()
      const { name, description, is_archived } = properties
      return { name, description, is_archived }
    }
    return { refunds: await read(refunds), orders: await read(orders) }
  }
  return {
    stored,
    refundsHref: `/sub_agents/${projectId}/${refunds}`,
    ordersHref: `/sub_agents/${projectId}/${orders}`,
    ordersPath: new RegExp(
      `/api/projects/${projectId}/(tool_servers|edit_kiln_task_tool)/${orders}$`,
    ),
    refundsPath: new RegExp(
      `/api/projects/${projectId}/tool_servers/${refunds}$`,
    ),
  }
}

const button = (page: Page, name: string) =>
  page.getByRole("button", { name, exact: true })
const shows = (page: Page, { name }: { name: string }) =>
  page.getByText(name, { exact: true }).first()

async function openFirst(page: Page, href: string) {
  await page.goto(href)
  await expect(shows(page, REFUNDS)).toBeVisible({
    timeout: FIRST_LOAD_TIMEOUT,
  })
}

async function expectNothingOfTheFirst(page: Page) {
  await expect(shows(page, REFUNDS)).toHaveCount(0)
  await expect(page.getByText(REFUNDS.description)).toHaveCount(0)
  for (const name of ["Clone", "Archive", "Unarchive"]) {
    await expect(button(page, name)).toHaveCount(0)
  }
}

test("Archive and Unarchive change only the sub-agent that a link led to", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask,
}) => {
  void registeredUser
  const { project, task } = seededProjectWithTask
  const { stored, refundsHref, ordersHref } = await seedTwo(
    apiRequest,
    project.id,
    task.id,
  )
  const refunds = { ...REFUNDS, is_archived: false }
  await openFirst(page, refundsHref)
  await followLink(page, ordersHref)
  await expect(shows(page, ORDERS)).toBeVisible()
  await expect(shows(page, REFUNDS)).toHaveCount(0)

  await button(page, "Archive").click()
  await expect(button(page, "Unarchive")).toBeVisible()
  expect(await stored()).toEqual({
    refunds,
    orders: { ...ORDERS, is_archived: true },
  })

  await button(page, "Unarchive").click()
  await expect(button(page, "Archive")).toBeVisible()
  expect(await stored()).toEqual({
    refunds,
    orders: { ...ORDERS, is_archived: false },
  })

  await page.goBack()
  await expect(shows(page, REFUNDS)).toBeVisible()
  await expect(shows(page, ORDERS)).toHaveCount(0)
})

test("a sub-agent that a link led to stays as it is when it can't be archived", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask,
}) => {
  void registeredUser
  const { project, task } = seededProjectWithTask
  const { stored, refundsHref, ordersHref, ordersPath } = await seedTwo(
    apiRequest,
    project.id,
    task.id,
  )
  const before = await stored()
  await openFirst(page, refundsHref)
  await followLink(page, ordersHref)
  await expect(shows(page, ORDERS)).toBeVisible()

  const accept = await refuse(page, "PATCH", ordersPath)
  await button(page, "Archive").click()
  await expect(page.getByText("Disk full")).toBeVisible()
  await expect(shows(page, ORDERS)).toBeVisible()
  await expect(shows(page, REFUNDS)).toHaveCount(0)
  expect(await stored()).toEqual(before)

  await accept()
  await button(page, "Archive").click()
  await expect(button(page, "Unarchive")).toBeVisible()
  await expect(page.getByText("Disk full")).toHaveCount(0)
  expect(await stored()).toEqual({
    ...before,
    orders: { ...ORDERS, is_archived: true },
  })
})

test("nothing of the first sub-agent stays when a link leads to one that doesn't exist", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask,
}) => {
  void registeredUser
  const { project, task } = seededProjectWithTask
  const { refundsHref } = await seedTwo(apiRequest, project.id, task.id)
  await openFirst(page, refundsHref)

  await followLink(page, `/sub_agents/${project.id}/123456789012`)
  await expect(page.getByText("Error Loading Sub-Agent")).toBeVisible()
  await expectNothingOfTheFirst(page)

  await page.goBack()
  await expect(shows(page, REFUNDS)).toBeVisible()
  await expect(page.getByText("Error Loading Sub-Agent")).toHaveCount(0)
})

test("a slow answer never shows one sub-agent in place of another", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask,
}) => {
  void registeredUser
  const { project, task } = seededProjectWithTask
  const { refundsHref, ordersHref, ordersPath, refundsPath } = await seedTwo(
    apiRequest,
    project.id,
    task.id,
  )
  await openFirst(page, refundsHref)

  const answerOrders = await hold(page, "GET", ordersPath)
  await followLink(page, ordersHref)
  await expectNothingOfTheFirst(page)
  await answerOrders()
  await expect(shows(page, ORDERS)).toBeVisible()

  const answerRefunds = await hold(page, "GET", refundsPath)
  await page.goBack()
  await expect(shows(page, ORDERS)).toHaveCount(0)
  await page.goForward()
  await expect(shows(page, ORDERS)).toBeVisible()
  await answerRefunds()
  await page.waitForTimeout(300)
  await expect(shows(page, ORDERS)).toBeVisible()
  await expect(shows(page, REFUNDS)).toHaveCount(0)
})
