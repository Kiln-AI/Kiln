import type { Page } from "@playwright/test"

/** For the first check on a page: the first visit waits for vite to compile it. */
export const FIRST_LOAD_TIMEOUT = 20_000

/** Picks an option in one of the app's selects. */
export async function pick(page: Page, select: string, option: string) {
  await page.getByRole("listbox", { name: select, exact: true }).click()
  await page.getByRole("option", { name: option }).click()
}
