// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, render, screen } from "@testing-library/svelte"
import { writable } from "svelte/store"

vi.mock("$app/navigation", () => ({ goto: vi.fn() }))
vi.mock("$env/dynamic/public", () => ({ env: {} }))
vi.mock("$lib/agent", () => ({ agentInfo: { set: vi.fn() } }))

const { kilnCopilotConnected } = await import(
  "$lib/stores/copilot_connection_store"
)
const Page = (await import("./+page.svelte")).default

function open_page(connected: boolean | null) {
  kilnCopilotConnected.set(connected)
  render(Page, {
    context: new Map([["noLayoutBottomPadding", writable(false)]]),
  })
}

const links = () =>
  screen
    .queryAllByRole("link")
    .map((link) => [
      link.textContent?.replace(/\s+/g, " ").trim(),
      link.getAttribute("href"),
    ])

describe("Assistant +page.svelte", () => {
  afterEach(() => {
    cleanup()
    kilnCopilotConnected.set(null)
  })

  it("offers to connect Claude or Codex when logged in", () => {
    open_page(true)
    expect(screen.getByText("What are you optimizing?")).toBeTruthy()
    expect(links()).toEqual([
      ["Also in Claude Codex", "/settings/connect_agent"],
    ])
  })

  it("offers to connect an agent or log in when logged out", () => {
    open_page(false)
    expect(links()).toEqual([
      ["Connect MCP", "/settings/connect_agent"],
      ["Log In to Kiln", "/assistant/pro_auth"],
    ])
  })

  it("offers nothing until it knows whether you're logged in", () => {
    open_page(null)
    expect(links()).toEqual([])
  })
})
