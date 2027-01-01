import { expect, type Page, type Request, type Route } from "@playwright/test"

/** For the first check on a page: the first visit waits for vite to compile it. */
export const FIRST_LOAD_TIMEOUT = 20_000

/** Picks an option in one of the app's selects. */
export async function pick(page: Page, select: string, option: string) {
  await page.getByRole("listbox", { name: select, exact: true }).click()
  await page.getByRole("option", { name: option }).click()
}

const REFUSAL = { status: 500, json: { message: "Disk full" } }

/** Makes the server refuse this request until the function it returns is called. */
export async function refuse(page: Page, method: string, path: RegExp) {
  await page.route(path, (route) =>
    route.request().method() === method
      ? route.fulfill(REFUSAL)
      : route.fallback(),
  )
  return () => page.unroute(path)
}

/** Checks the app-wide message about a request that was refused, and closes it. */
export async function closeFailure(page: Page, title: string) {
  const alert = page.locator("dialog[open]")
  // It can replace another one.
  await expect(alert).toHaveCount(1)
  await expect(alert.getByRole("heading")).toHaveText(title)
  await expect(alert.getByText("Disk full")).toBeInViewport()
  await alert.getByRole("button", { name: "OK", exact: true }).click()
  await expect(alert).toHaveCount(0)
}

/**
 * Goes to an address the way a link in the Assistant's chat does: inside the
 * app, so a page of the same kind is reused rather than built again. `opens` is
 * where it ends up, when the page sends the person on.
 */
export async function followLink(page: Page, href: string, opens = href) {
  await page.evaluate((href) => {
    const link = document.createElement("a")
    link.href = href
    document.body.append(link)
    link.click()
    link.remove()
  }, href)
  await page.waitForURL((url) => url.pathname === opens.split("?")[0])
}

/**
 * Keeps the server's answers from the page until the function it returns is
 * called. With `refused`, the server does nothing, and refuses the request then.
 */
export async function hold(
  page: Page,
  method: string,
  path: RegExp,
  { refused = false } = {},
) {
  let answer = () => {}
  const held = new Promise<void>((resolve) => (answer = resolve))
  const matches = (request: Request) =>
    request.method() === method && path.test(request.url())
  const reply = async (route: Route) => {
    const response = refused ? null : await route.fetch()
    await held
    await route.fulfill(response ? { response } : REFUSAL)
  }
  // The app can send the same request twice.
  const answers: Promise<void>[] = []
  await page.route(path, async (route) => {
    if (!matches(route.request())) return await route.fallback()
    answers.push(reply(route))
    await answers.at(-1)
  })
  return async () => {
    const answered = page.waitForResponse((response) =>
      matches(response.request()),
    )
    answer()
    await (await answered).finished()
    await Promise.all(answers)
    // Sent twice, a change could also be made twice.
    if (method !== "GET") expect(answers, `${method} requests`).toHaveLength(1)
    await page.unroute(path)
  }
}

/**
 * Keeps a page from opening, as on a slow connection. `code` matches the address
 * of its source.
 */
export async function holdPage(page: Page, code: RegExp) {
  let open = () => {}
  const held = new Promise<void>((resolve) => (open = resolve))
  await page.route(code, async (route) => {
    await held
    await route.continue()
  })
  return {
    /** Ends once the app wants to open the page. */
    asked: page.waitForRequest(code),
    open,
  }
}

/**
 * Clicks Dataset in the sidebar, and keeps it from opening, as on a slow
 * connection, until the function it returns is called.
 */
export async function openDatasetSlowly(page: Page) {
  const { asked, open } = await holdPage(
    page,
    /\/dataset\/[^/]+\/[^/]+\/\+page\.svelte/,
  )
  await page.getByRole("link", { name: "Dataset", exact: true }).click()
  await asked
  return async () => {
    open()
    await page.waitForURL(/\/dataset\/\d+\/\d+$/)
  }
}
