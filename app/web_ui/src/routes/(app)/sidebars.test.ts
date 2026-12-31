// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/svelte"
import { writable, type Writable } from "svelte/store"
import { tick } from "svelte"
import { default_update_state, update_info } from "$lib/utils/update"

const { stores, empty_stub } = vi.hoisted(() => ({
  stores: {} as {
    page: Writable<{ url: URL }>
    narrow: Writable<boolean>
  },
  empty_stub: () => import("./__tests__/empty_stub.svelte"),
}))

vi.mock("$app/stores", () => {
  stores.page = writable({ url: new URL("http://localhost/run") })
  return { page: stores.page }
})
vi.mock("$app/navigation", () => ({ beforeNavigate: vi.fn(), goto: vi.fn() }))
vi.mock("$env/dynamic/public", () => ({ env: { PUBLIC_ENABLE_JOBS: "true" } }))
vi.mock("$lib/stores", () => ({
  current_project: writable({ id: "p1", name: "Project" }),
  current_task: writable({ id: "t1", name: "Task" }),
  ui_state: writable({ current_project_id: "p1", current_task_id: "t1" }),
}))
vi.mock("$lib/stores/viewport", () => {
  stores.narrow = writable(false)
  return { isLg: writable(true), isNarrowViewport: stores.narrow }
})
vi.mock("$lib/stores/chat_ui_state", () => ({
  chatBarExpanded: writable(true),
}))

vi.mock("./chat_bar.svelte", empty_stub)
vi.mock("./select_tasks_menu.svelte", empty_stub)
vi.mock("$lib/components/jobs_dialog.svelte", empty_stub)
vi.mock("$lib/components/SidebarJobsIndicator.svelte", empty_stub)

const Layout = (await import("./+layout.svelte")).default

const NESTED_ITEMS = [
  "Prompts",
  "Models",
  "Tools",
  "Sub-Agents",
  "Skills",
  "Docs & Search",
  "Fine Tunes",
]
const BOTTOM_ITEMS = ["Jobs", "Assistant", "Settings"]

function render_sidebar(sidebar: "wide" | "narrow", pathname: string) {
  stores.narrow.set(sidebar === "narrow")
  stores.page.set({ url: new URL(pathname, "http://localhost") })
  const { getByRole } = render(Layout)
  return getByRole("navigation", {
    name: sidebar === "narrow" ? "Primary" : "",
  })
}

function name_of(element: HTMLElement): string {
  return element.getAttribute("aria-label") ?? element.textContent?.trim() ?? ""
}

function item_names(sidebar: HTMLElement): string[] {
  const [first_item] = within(sidebar).getAllByRole("link")
  const controls = Array.from(
    sidebar.querySelectorAll<HTMLElement>("a, button"),
  )
  return controls.slice(controls.indexOf(first_item)).map(name_of)
}

function highlighted_names(sidebar: HTMLElement): string[] {
  return within(sidebar)
    .getAllByRole("link")
    .filter(
      (link) =>
        link.classList.contains("active") ||
        link.getAttribute("aria-current") === "page",
    )
    .map(name_of)
}

/** The links that a screen reader calls the current page. */
function current_names(sidebar: HTMLElement): string[] {
  return Array.from(
    sidebar.querySelectorAll<HTMLElement>('[aria-current="page"]'),
  ).map(name_of)
}

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("No network")))
  update_info.set(default_update_state)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe.each(["wide", "narrow"] as const)("the %s sidebar", (sidebar) => {
  it("shows the items under Run Configs inside Run Configs", () => {
    expect(item_names(render_sidebar(sidebar, "/run_configs/p1/t1"))).toEqual([
      "Run",
      "Run Configs",
      ...NESTED_ITEMS,
      "Evals",
      "Optimize",
      "Dataset",
      ...BOTTOM_ITEMS,
    ])
  })

  it("folds them away elsewhere", () => {
    expect(item_names(render_sidebar(sidebar, "/optimize/p1/t1"))).toEqual([
      "Run",
      "Run Configs",
      "Evals",
      "Optimize",
      "Dataset",
      ...BOTTOM_ITEMS,
    ])
  })

  it("unfolds them when you go to Run Configs", async () => {
    const rendered = render_sidebar(sidebar, "/run")
    expect(within(rendered).queryByRole("link", { name: "Skills" })).toBeNull()

    stores.page.set({ url: new URL("http://localhost/run_configs/p1/t1") })
    await tick()

    expect(
      within(rendered).getByRole("link", { name: "Skills" }),
    ).not.toBeNull()
  })

  it.each([
    ["/run", "Run"],
    ["/run_configs/p1/t1", "Run Configs"],
    ["/run_configs/p1/t1/rc1", "Run Configs"],
    ["/prompts/p1/t1", "Prompts"],
    ["/models", "Models"],
    ["/tools/p1/add_tools", "Tools"],
    ["/sub_agents/p1", "Sub-Agents"],
    ["/skills/p1", "Skills"],
    ["/docs/p1", "Docs & Search"],
    ["/fine_tune/p1/t1", "Fine Tunes"],
    ["/specs/p1/t1/compare", "Evals"],
    ["/optimize/p1/t1", "Optimize"],
    ["/dataset/p1/t1", "Dataset"],
    ["/generate/p1/t1/synth", "Dataset"],
    ["/settings", "Settings"],
  ])("on %s, highlights only %s", (pathname, label) => {
    const rendered = render_sidebar(sidebar, pathname)
    expect(highlighted_names(rendered)).toEqual([label])
    expect(current_names(rendered)).toEqual([label])
  })

  it("highlights nothing on a page without an item", () => {
    const rendered = render_sidebar(sidebar, "/jobs")
    expect(highlighted_names(rendered)).toEqual([])
    expect(current_names(rendered)).toEqual([])
  })

  it("links to the current project and task", () => {
    const rendered = render_sidebar(sidebar, "/run_configs/p1/t1")
    const href_of = (name: string) =>
      within(rendered).getByRole("link", { name }).getAttribute("href")
    expect(href_of("Run Configs")).toBe("/run_configs/p1/t1")
    expect(href_of("Sub-Agents")).toBe("/sub_agents/p1")
    expect(href_of("Dataset")).toBe("/dataset/p1/t1")
  })
})

describe("the wide sidebar", () => {
  it("shows an arrow on Run Configs only while it's folded", async () => {
    const rendered = render_sidebar("wide", "/run")
    const configs = within(rendered).getByRole("link", { name: "Run Configs" })
    expect(within(rendered).getAllByTestId("folded-arrow")).toHaveLength(1)
    expect(within(configs).getByTestId("folded-arrow")).not.toBeNull()

    stores.page.set({ url: new URL("http://localhost/prompts/p1/t1") })
    await tick()

    expect(within(rendered).queryByTestId("folded-arrow")).toBeNull()
  })

  it("opens and closes with controls that say so", async () => {
    render_sidebar("wide", "/run")
    const menu = screen.getByRole<HTMLInputElement>("checkbox", {
      name: "Menu",
    })
    await fireEvent.click(menu)
    expect(menu.checked).toBe(true)

    const cross = screen.getByText("\u2715")
    expect(cross.getAttribute("aria-hidden")).toBe("true")
    const close_menu = screen.getByText("Close Menu")
    expect(close_menu.closest("label")).toBe(cross.closest("label"))
    await fireEvent.click(cross)
    expect(menu.checked).toBe(false)

    await fireEvent.click(menu)
    await fireEvent.click(screen.getByLabelText("Close Menu"))
    expect(menu.checked).toBe(false)
  })

  it("shows an available update above Jobs", () => {
    update_info.set({
      ...default_update_state,
      update_result: { has_update: true, latest_version: "9.9.9", link: "/" },
    })
    expect(item_names(render_sidebar("wide", "/run")).slice(-4)).toEqual([
      expect.stringMatching(/^App\s+Update Available$/),
      ...BOTTOM_ITEMS,
    ])
  })

  it("shows on the Assistant's page at every window width, and highlights it", () => {
    stores.narrow.set(true)
    stores.page.set({ url: new URL("http://localhost/assistant") })
    const { getByRole } = render(Layout)
    expect(highlighted_names(getByRole("navigation", { name: "" }))).toEqual([
      "Assistant",
    ])
  })
})
