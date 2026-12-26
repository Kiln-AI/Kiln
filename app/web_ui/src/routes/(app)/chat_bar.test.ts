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

const HINT = { name: "connect Claude/Codex to Kiln" }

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
    { state: "logged in", connected: true },
    { state: "logged out", connected: false },
  ])(
    "offers to connect Claude or Codex in the side panel and the dialog, $state",
    async ({ connected }) => {
      kilnCopilotConnected.set(connected)
      render(ChatBar, { props: { section: Section.Run } })
      const side_panel = screen.getByRole("link", HINT)
      expect(side_panel.getAttribute("href")).toBe("/settings/connect_agent")

      const in_dialog = within(await open_dialog()).getByRole("link", HINT)
      expect(in_dialog.getAttribute("href")).toBe("/settings/connect_agent")
      expect(screen.queryByText(/beta/i)).toBeNull()
    },
  )

  it("closes the dialog when the page that the hint opens is there", async () => {
    kilnCopilotConnected.set(false)
    render(ChatBar, { props: { section: Section.Run } })
    const dialog = await open_dialog()

    open_page("/run")
    expect(dialog.open).toBe(true)

    open_page("/settings/connect_agent")
    expect(dialog.open).toBe(false)
  })
})
