import type { APIRequestContext, Page } from "@playwright/test"
import { expect, test } from "./fixtures"
import {
  closeFailure,
  FIRST_LOAD_TIMEOUT,
  hold,
  openDatasetSlowly,
  refuse,
} from "./page_actions"
import { projectApi } from "./same_page_data"

const SAVED = "Customers ask short questions."
const EDITED = `${SAVED} Some are angry.`
const GUIDE = /\/api\/.*\/data_gen_guide$/
const QUESTION = "You have unsaved changes which will be lost if you leave."

const button = (page: Page, name: string) =>
  page.getByRole("button", { name, exact: true })
const dialog = (page: Page) => page.locator("dialog[open]")
const text = (page: Page) => page.locator("#edit_guide_text")

const save = (page: Page) => button(page, "Save Without Verifying")
const error = (page: Page) => dialog(page).getByText("Disk full")
const close = (page: Page) =>
  dialog(page).last().getByRole("button", { name: "Close dialog" }).click()

/** Opens a saved Data Guide. */
async function openGuide(
  page: Page,
  apiRequest: APIRequestContext,
  project: string,
  task: string,
) {
  const api = projectApi(apiRequest, project)
  const path = `/tasks/${task}/data_gen_guide`
  await api.post(path, { guide: SAVED })
  await page.goto(`/generate/${project}/${task}/data_guide`)
  await expect(page.getByText(SAVED).first()).toBeVisible({
    timeout: FIRST_LOAD_TIMEOUT,
  })
  return {
    stored: async () => (await api.get<{ guide: string }>(path)).guide,
  }
}

/** Answers the browser's questions, and keeps them. */
function answerQuestions(page: Page, answer: "OK" | "Cancel") {
  const answers = { asked: [] as string[], answer }
  page.on("dialog", (dialog) => {
    answers.asked.push(dialog.message().split("\n")[0])
    return answers.answer === "OK" ? dialog.accept() : dialog.dismiss()
  })
  return answers
}

async function openEdit(page: Page) {
  await button(page, "Edit").click()
  await page.getByText("Edit Manually", { exact: true }).click()
  await expect(text(page)).toHaveValue(SAVED)
}

test("Data Guide: an edit that can't be saved stays in the dialog, which says why, and can be saved again", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  const { stored } = await openGuide(page, apiRequest, project.id, task.id)
  const answers = answerQuestions(page, "OK")

  await openEdit(page)
  await text(page).fill(EDITED)
  const accept = await refuse(page, "POST", GUIDE)
  await save(page).click()
  await expect(error(page)).toBeVisible()
  await expect(text(page)).toHaveValue(EDITED)
  expect(await stored()).toBe(SAVED)

  // The error belongs to that attempt.
  await close(page)
  await expect(dialog(page)).toHaveCount(0)
  expect(answers.asked).toEqual([QUESTION])
  await openEdit(page)
  await text(page).fill(EDITED)
  await expect(error(page)).toHaveCount(0)
  await save(page).click()
  await expect(error(page)).toBeVisible()

  await accept()
  const answer = await hold(page, "POST", GUIDE)
  await save(page).click()
  await expect(dialog(page).getByText("Saving…")).toBeVisible()
  await expect(text(page)).toHaveValue(EDITED)
  await answer()
  await expect(dialog(page)).toHaveCount(0)
  await expect(page.getByText(EDITED).first()).toBeVisible()
  expect(await stored()).toBe(EDITED)

  // It was saved, so there's nothing to ask about.
  await page.reload()
  await expect(page.getByText(EDITED).first()).toBeVisible({
    timeout: FIRST_LOAD_TIMEOUT,
  })
  expect(answers.asked).toHaveLength(1)
})

for (const fails of [true, false]) {
  test(`Data Guide: an edit that's closed while it saves ${fails ? "comes back when it can't be saved" : "is saved"}`, async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask: { project, task },
  }) => {
    void registeredUser
    const { stored } = await openGuide(page, apiRequest, project.id, task.id)
    const answers = answerQuestions(page, "Cancel")
    await openEdit(page)
    await text(page).fill(EDITED)
    const answer = await hold(page, "POST", GUIDE, { refused: fails })
    await save(page).click()
    await expect(dialog(page).getByText("Saving…")).toBeVisible()
    await expect.soft(text(page)).toBeDisabled()
    await expect.soft(button(page, "Reset")).toBeDisabled()
    await close(page)
    await expect(dialog(page)).toHaveCount(0)
    await answer()

    if (fails) {
      await expect(error(page)).toBeVisible()
      await expect(text(page)).toBeEnabled()
      await expect(text(page)).toHaveValue(EDITED)
      expect(await stored()).toBe(SAVED)
      await save(page).click()
    }
    await expect(page.getByText(EDITED).first()).toBeVisible()
    await expect(dialog(page)).toHaveCount(0)
    expect(await stored()).toBe(EDITED)
    expect(answers.asked).toEqual([])
  })
}

test("Data Guide: an edit that's opened again while it saves still has the text, also when it can't be saved", async ({
  page,
  apiRequest,
  registeredUser,
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  const { stored } = await openGuide(page, apiRequest, project.id, task.id)
  const reopen = async () => {
    await close(page)
    await expect(dialog(page)).toHaveCount(0)
    await button(page, "Edit").click()
    await page.getByText("Edit Manually", { exact: true }).click()
    await expect(dialog(page).getByText("Saving…")).toBeVisible()
    await expect(text(page)).toHaveValue(EDITED)
  }
  await openEdit(page)
  await text(page).fill(EDITED)
  const refuseNow = await hold(page, "POST", GUIDE, { refused: true })
  await save(page).click()
  await reopen()
  await refuseNow()
  await expect(error(page)).toBeVisible()
  await expect(text(page)).toHaveValue(EDITED)
  expect(await stored()).toBe(SAVED)

  const answer = await hold(page, "POST", GUIDE)
  await save(page).click()
  await reopen()
  await answer()
  await expect(dialog(page)).toHaveCount(0)
  await expect(page.getByText(EDITED).first()).toBeVisible()
  expect(await stored()).toBe(EDITED)
})

for (const fails of [true, false]) {
  test(`Data Guide can be left while an edit saves: that asks nothing${fails ? ", and says so when it can't be saved" : ""}`, async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask: { project, task },
  }) => {
    void registeredUser
    const { stored } = await openGuide(page, apiRequest, project.id, task.id)
    const answers = answerQuestions(page, "Cancel")
    const dataset = page.getByRole("link", { name: "Dataset", exact: true })
    await openEdit(page)
    await text(page).fill(EDITED)
    // The dialog covers the link.
    await dataset.evaluate((link: HTMLElement) => link.click())
    await expect.poll(() => answers.asked).toEqual([QUESTION])
    await expect(text(page)).toHaveValue(EDITED)

    const answer = await hold(page, "POST", GUIDE, { refused: fails })
    await save(page).click()
    await close(page)
    await dataset.click()
    await page.waitForURL(/\/dataset\/\d+\/\d+$/)
    expect(answers.asked).toHaveLength(1)
    await answer()
    if (fails) await closeFailure(page, "Failed to Save Data Guide")
    await page.waitForTimeout(300)
    await expect(dialog(page)).toHaveCount(0)
    await expect(page).toHaveURL(/\/dataset\/\d+\/\d+$/)
    expect(await stored()).toBe(fails ? SAVED : EDITED)
  })
}

for (const reopened of [false, true]) {
  test(`Data Guide: an edit that can't be saved${reopened ? ", and is open again," : ""} only says so while a slow page opens`, async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask: { project, task },
  }) => {
    void registeredUser
    const { stored } = await openGuide(page, apiRequest, project.id, task.id)
    const answers = answerQuestions(page, "Cancel")
    await openEdit(page)
    await text(page).fill(EDITED)
    const answer = await hold(page, "POST", GUIDE, { refused: true })
    await save(page).click()
    await close(page)
    const arrive = await openDatasetSlowly(page)
    if (reopened) {
      await button(page, "Edit").click()
      await page.getByText("Edit Manually", { exact: true }).click()
      await expect(text(page)).toHaveValue(EDITED)
    }
    await answer()
    await closeFailure(page, "Failed to Save Data Guide")
    await arrive()
    await expect(dialog(page)).toHaveCount(0)
    expect(answers.asked).toEqual([])
    expect(await stored()).toBe(SAVED)
  })
}

test("Data Guide: Ctrl+Enter in the edit dialog does nothing while its button is off", async ({
  page,
  apiRequest,
  registeredUser,
  connectedMockProvider,
  seededProjectWithTask: { project, task },
}) => {
  void registeredUser
  void connectedMockProvider
  const { stored } = await openGuide(page, apiRequest, project.id, task.id)
  // In place of the model's answer.
  let generated = 0
  await page.route(/\/api\/.*\/data_gen_guide_preview$/, (route) => {
    generated++
    return route.fulfill({ json: [{ input: "When do you open?" }] })
  })
  const verify = page.getByRole("button", { name: /^Verify Changes/ })
  const submit = () => page.keyboard.press("ControlOrMeta+Enter")
  const nothingHappens = async () => {
    await expect(verify).toBeDisabled()
    await submit()
    await page.waitForTimeout(500)
    await expect(page).toHaveURL(/\/data_guide$/)
    await expect(text(page)).toBeVisible()
    expect(generated).toBe(0)
  }

  await openEdit(page)
  await nothingHappens()
  await text(page).fill(EDITED)
  const answer = await hold(page, "POST", GUIDE)
  await save(page).click()
  await nothingHappens()
  await answer()
  await expect(dialog(page)).toHaveCount(0)
  expect(await stored()).toBe(EDITED)

  await button(page, "Edit").click()
  await page.getByText("Edit Manually", { exact: true }).click()
  await text(page).fill(SAVED)
  await submit()
  await page.waitForURL(/\/data_guide\/refine$/)
  await expect.poll(() => generated).toBe(1)
})

for (const { way, leave } of [
  { way: "Escape", leave: (page: Page) => page.keyboard.press("Escape") },
  { way: "the ✕", leave: close },
  {
    way: "a click beside it",
    leave: (page: Page) => page.mouse.click(5, 5),
  },
]) {
  test(`Data Guide: closing the edit dialog with ${way} asks before an edit is lost, and only then`, async ({
    page,
    apiRequest,
    registeredUser,
    seededProjectWithTask: { project, task },
  }) => {
    void registeredUser
    const { stored } = await openGuide(page, apiRequest, project.id, task.id)
    const answers = answerQuestions(page, "Cancel")

    await openEdit(page)
    await leave(page)
    await expect(dialog(page)).toHaveCount(0)
    expect(answers.asked).toEqual([])

    await openEdit(page)
    await text(page).fill(EDITED)
    for (const count of [1, 2]) {
      await leave(page)
      await expect
        .poll(() => answers.asked)
        .toEqual(Array<string>(count).fill(QUESTION))
      await expect(text(page)).toBeVisible()
      await expect(text(page)).toHaveValue(EDITED)
    }

    answers.answer = "OK"
    await leave(page)
    await expect(dialog(page)).toHaveCount(0)
    expect(answers.asked).toHaveLength(3)
    await openEdit(page)
    expect(await stored()).toBe(SAVED)
  })
}
