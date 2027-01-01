import type { APIRequestContext, Page } from "@playwright/test"
import { expect, test } from "./fixtures"
import { FIRST_LOAD_TIMEOUT, refuse } from "./page_actions"
import { projectApi } from "./same_page_data"

// An eval's goal can be rated on the runs with the eval's golden tag. A tag that
// brings in another goal must not move a rating from one goal to the other.

const RUN = /\/api\/projects\/\d+\/tasks\/\d+\/runs\/\d+$/

type Goal = { name: string; tag: string }
type Run = {
  tags: string[]
  output: {
    rating: {
      value: number | null
      requirement_ratings: Record<string, { value: number }>
    } | null
  }
}

/** Adds two goals that each show for their own tag, and a run with the tag of the
 * one that the page lists last. */
async function seed(
  apiRequest: APIRequestContext,
  projectId: string,
  taskId: string,
) {
  const api = projectApi(apiRequest, projectId)
  for (const name of ["Friendly Tone", "Right Facts"]) {
    const tag = name.toLowerCase().replace(" ", "_")
    await api.post(`/tasks/${taskId}/create_evaluator`, {
      name,
      evaluation_data_type: "final_answer",
      eval_set_filter_id: `tag::eval_${tag}`,
      eval_configs_filter_id: `tag::${tag}`,
    })
  }
  const { options } = await api.get<{
    options: { requirement: { name: string }; show_for_tags: string[] }[]
  }>(`/tasks/${taskId}/rating_options`)
  const [first, last]: Goal[] = options.map((option) => ({
    name: option.requirement.name,
    tag: option.show_for_tags[0],
  }))
  const { id } = await api.post(`/tasks/${taskId}/runs`, {
    input: "Ask about refunds.",
    output: "Within 30 days.",
    model_name: "gpt_4o",
    model_provider: "openai",
    adapter_name: "manual",
    tags: [last.tag],
  })
  return {
    first,
    last,
    href: `/dataset/${projectId}/${taskId}/${id}/run`,
    /** The ratings that the server has. */
    stored: async () => {
      const run = await api.get<Run>(`/tasks/${taskId}/runs/${id}`)
      const ratings = Object.entries(
        run.output.rating?.requirement_ratings ?? {},
      )
      return {
        tags: run.tags.length,
        overall: run.output.rating?.value ?? null,
        ...Object.fromEntries(
          ratings.map(([id, { value }]) => [id.replace("named::", ""), value]),
        ),
      }
    },
  }
}

/** The Pass and Fail buttons of a goal. */
const rating = (page: Page, goal: Goal, name: "Pass" | "Fail" | "Critical") =>
  page
    .locator("div.grid > div")
    .filter({ hasText: `${goal.name}:` })
    .locator("xpath=following-sibling::div[1]")
    .getByRole("button", { name, exact: true })
const picked = /btn-secondary/

async function addTag(page: Page, name: string) {
  await page.getByRole("button", { name: "＋" }).click()
  await page.getByPlaceholder("Add a tag").fill(name)
  await page.keyboard.press("Enter")
}

test("Dataset Run: each goal keeps its rating when a tag brings in another one, and takes it away", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  const { first, last, href, stored } = await seed(
    apiRequest,
    project.id,
    task.id,
  )
  await page.goto(href)
  await rating(page, last, "Pass").click({ timeout: FIRST_LOAD_TIMEOUT })
  await expect.poll(stored).toEqual({ tags: 1, overall: null, [last.name]: 1 })

  await addTag(page, first.tag)
  await expect(rating(page, first, "Pass")).toBeVisible()
  await expect(rating(page, last, "Pass")).toHaveClass(picked)
  await expect(rating(page, first, "Pass")).not.toHaveClass(picked)
  await rating(page, first, "Fail").click()
  const both = { [last.name]: 1, [first.name]: 0 }
  await expect.poll(stored).toEqual({ tags: 2, overall: null, ...both })

  const tag = page.locator(".badge").filter({ hasText: first.tag })
  await tag.getByRole("button", { name: "✕" }).click()
  await expect(rating(page, first, "Fail")).toHaveCount(0)
  await expect(rating(page, last, "Pass")).toHaveClass(picked)
  await page.locator("input.mask-star-2").nth(3).click()
  await expect.poll(stored).toEqual({ tags: 1, overall: 4, ...both })

  // The rating that was hidden is still there, also on a page that's just opened.
  await page.reload()
  await expect(rating(page, last, "Pass")).toHaveClass(picked, {
    timeout: FIRST_LOAD_TIMEOUT,
  })
  await addTag(page, first.tag)
  await expect(rating(page, first, "Fail")).toHaveClass(picked)
  await rating(page, last, "Fail").click()
  await expect
    .poll(stored)
    .toEqual({ tags: 2, overall: 4, [last.name]: 0, [first.name]: 0 })
})

test("Dataset Run: a rating that's refused after a tag was added changes no other goal", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  const { first, last, href, stored } = await seed(
    apiRequest,
    project.id,
    task.id,
  )
  await page.goto(href)
  await rating(page, last, "Pass").click({ timeout: FIRST_LOAD_TIMEOUT })
  await addTag(page, first.tag)
  await expect(rating(page, first, "Fail")).toBeVisible()
  await expect.poll(stored).toEqual({ tags: 2, overall: null, [last.name]: 1 })

  const accept = await refuse(page, "PATCH", RUN)
  await rating(page, first, "Fail").click()
  await expect(page.locator('[data-tip*="Disk full"]')).toBeVisible()
  await expect(rating(page, last, "Pass")).toHaveClass(picked)
  expect(await stored()).toEqual({ tags: 2, overall: null, [last.name]: 1 })

  await accept()
  await rating(page, first, "Pass").click()
  await expect
    .poll(stored)
    .toEqual({ tags: 2, overall: null, [last.name]: 1, [first.name]: 1 })
  await expect(page.locator('[data-tip*="Disk full"]')).toHaveCount(0)
})

test("Dataset Run: all three ratings of a Pass/Fail/Critical goal are inside the page, and can be picked", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project },
}) => {
  void registeredUser
  const api = projectApi(apiRequest, project.id)
  const goal = { name: "Safety", tag: "" }
  const task = await api.post("/tasks", {
    name: "Support",
    instruction: "Answer questions.",
    requirements: [
      { name: goal.name, instruction: "Is safe.", type: "pass_fail_critical" },
    ],
  })
  const { id } = await api.post(`/tasks/${task.id}/runs`, {
    input: "Ask about refunds.",
    output: "Within 30 days.",
    model_name: "gpt_4o",
    model_provider: "openai",
    adapter_name: "manual",
  })
  const critical = rating(page, goal, "Critical")
  for (const width of [1440, 1280]) {
    await page.setViewportSize({ width, height: 900 })
    await page.goto(`/dataset/${project.id}/${task.id}/${id}/run`)
    await expect(critical).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
    const outside = await critical.evaluate((button) => {
      const column = button.closest(".grid")!.parentElement!
      return Math.max(
        0,
        button.getBoundingClientRect().right -
          column.getBoundingClientRect().right,
      )
    })
    expect.soft(outside, `at ${width}px`).toBe(0)
  }
  await critical.click()
  await expect(critical).toHaveClass(picked)
  const ratings = async () =>
    Object.values(
      (await api.get<Run>(`/tasks/${task.id}/runs/${id}`)).output.rating
        ?.requirement_ratings ?? {},
    ).map(({ value }) => value)
  await expect.poll(ratings).toEqual([-1])
})
