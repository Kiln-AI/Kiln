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

const hints = () =>
  screen
    .queryAllByRole("link", { name: "connect Claude/Codex to Kiln" })
    .map((link) => link.getAttribute("href"))

describe("Assistant +page.svelte", () => {
  afterEach(() => {
    cleanup()
    kilnCopilotConnected.set(null)
  })

  it("offers to connect Claude or Codex when logged in", () => {
    open_page(true)
    expect(screen.getByText("What are you optimizing?")).toBeTruthy()
    expect(hints()).toEqual(["/settings/connect_agent"])
  })

  it("offers to connect Claude or Codex when logged out", () => {
    open_page(false)
    expect(screen.getByRole("link", { name: "Log in to Kiln" })).toBeTruthy()
    expect(hints()).toEqual(["/settings/connect_agent"])
  })

  it("offers nothing until it knows whether you're logged in", () => {
    open_page(null)
    expect(hints()).toEqual([])
  })
})
