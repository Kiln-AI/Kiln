// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/svelte"
import { Section } from "$lib/ui/section"

type Navigation = { to: { url: URL } | null }
const { navigation } = vi.hoisted(() => ({
  navigation: { after: (_: Navigation) => {} },
}))

vi.mock("$app/navigation", () => ({
  goto: vi.fn(),
  afterNavigate: (callback: (navigation: Navigation) => void) => {
    navigation.after = callback
  },
}))
vi.mock("$env/dynamic/public", () => ({ env: {} }))

const { kilnCopilotConnected } = await import(
  "$lib/stores/copilot_connection_store"
)
const ChatBar = (await import("./chat_bar.svelte")).default

const links_in = (element: HTMLElement) =>
  within(element)
    .queryAllByRole("link")
    .map((link) => [
      link.textContent?.replace(/\s+/g, " ").trim(),
      link.getAttribute("href"),
    ])

function open_page(path: string) {
  navigation.after({ to: { url: new URL(path, "http://localhost") } })
}

async function open_dialog(): Promise<HTMLDialogElement> {
  await fireEvent.click(screen.getByRole("button", { name: "Open assistant" }))
  return screen.getByRole<HTMLDialogElement>("dialog")
}

describe("ChatBar", () => {
  beforeEach(() => {
    // jsdom has no window sizes and doesn't open dialogs.
    vi.stubGlobal(
      "matchMedia",
      vi.fn(() => ({ matches: false })),
    )
    HTMLDialogElement.prototype.showModal = function () {
      this.open = true
    }
    HTMLDialogElement.prototype.close = function () {
      this.open = false
      this.dispatchEvent(new Event("close"))
    }
  })

  afterEach(() => {
    cleanup()
    kilnCopilotConnected.set(null)
    vi.unstubAllGlobals()
  })

  it.each([
    {
      state: "logged in",
      connected: true,
      links: [["Also in Claude Codex", "/settings/connect_agent"]],
    },
    {
      state: "logged out",
      connected: false,
      links: [
        ["Connect MCP", "/settings/connect_agent"],
        ["Log In to Kiln", "/assistant/pro_auth"],
      ],
    },
    { state: "not known yet", connected: null, links: [] },
  ])(
    "has the same links in the side panel and the dialog, $state",
    async ({ connected, links }) => {
      kilnCopilotConnected.set(connected)
      const { container } = render(ChatBar, { props: { section: Section.Run } })
      expect(links_in(container)).toEqual(links)

      expect(links_in(await open_dialog())).toEqual(links)
      expect(screen.queryByText(/beta/i)).toBeNull()
    },
  )

  it("closes the dialog when Connect Your Agent is there", async () => {
    kilnCopilotConnected.set(false)
    render(ChatBar, { props: { section: Section.Run } })
    const dialog = await open_dialog()

    open_page("/run")
    expect(dialog.open).toBe(true)

    open_page("/settings/connect_agent")
    expect(dialog.open).toBe(false)
  })
})
