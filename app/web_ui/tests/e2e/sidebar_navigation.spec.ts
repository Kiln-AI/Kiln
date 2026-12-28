import { expect, test } from "./fixtures"
import { FIRST_LOAD_TIMEOUT } from "./page_actions"

// In order, so that Run Configs is unfolded when its items are clicked.
// Assistant is last, because its page always has the wide sidebar.
const PAGE_OF_ITEM = [
  { item: "Run Configs", heading: "Run Configs" },
  { item: "Prompts", heading: "Prompts" },
  { item: "Models", heading: "Model Library" },
  { item: "Tools", heading: "Tools" },
  { item: "Sub-Agents", heading: "Sub-Agents" },
  { item: "Skills", heading: "Skills" },
  { item: "Docs & Search", heading: "Documents & Search" },
  { item: "Fine Tunes", heading: "Fine Tunes" },
  { item: "Evals", heading: "Evals" },
  { item: "Optimize", heading: "Optimize" },
  { item: "Dataset", heading: "Dataset" },
  { item: "Settings", heading: "Settings" },
  { item: "Run", heading: "Run" },
  { item: "Assistant", heading: "Assistant" },
]

const SIDEBARS = [
  { sidebar: "wide", assistantPanelOpen: false },
  { sidebar: "narrow", assistantPanelOpen: true },
]

for (const { sidebar, assistantPanelOpen } of SIDEBARS) {
  test(`every item in the ${sidebar} sidebar opens its page, starting from Run`, async ({
    page,
    registeredUser,
    seededProjectWithTask,
  }) => {
    void registeredUser
    void seededProjectWithTask
    test.slow()
    await page.addInitScript(
      (open) => localStorage.setItem("chat_bar_expanded", String(open)),
      assistantPanelOpen,
    )
    const title = (heading: string) =>
      page.getByRole("heading", { level: 1, name: heading, exact: true })

    await page.goto("/run")
    await expect(title("Run")).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
    const narrowSidebar = page.getByRole("navigation", { name: "Primary" })

    for (const { item, heading } of PAGE_OF_ITEM) {
      await expect(narrowSidebar).toHaveCount(sidebar === "narrow" ? 1 : 0)
      await page
        .locator(".drawer-side")
        .getByRole("link", { name: item, exact: true })
        .click()
      await expect(title(heading)).toBeVisible({ timeout: FIRST_LOAD_TIMEOUT })
    }
  })
}
