// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/svelte"
import ChatWelcome from "./chat_welcome.svelte"

afterEach(cleanup)

describe("ChatWelcome", () => {
  it("ends with the ways to use Kiln without a suggestion", () => {
    render(ChatWelcome)
    const or_ask = screen.getByText("Or ask about any task in your project.")
    const also_in = screen.getByRole("link", { name: /^Also in/ })
    expect(also_in.textContent?.replace(/\s+/g, " ").trim()).toBe(
      "Also in Claude Codex",
    )
    expect(also_in.getAttribute("href")).toBe("/settings/connect_agent")
    expect(
      or_ask.compareDocumentPosition(also_in) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy()
    expect(
      [...also_in.querySelectorAll("img")].map((logo) =>
        logo.getAttribute("src"),
      ),
    ).toEqual(["/images/claude.svg", "/images/openai.svg"])
  })

  it("has no Beta badge", () => {
    render(ChatWelcome)
    expect(screen.queryByText(/beta/i)).toBeNull()
  })

  it("sends the prompt of a suggestion", async () => {
    const { component } = render(ChatWelcome)
    const on_select = vi.fn()
    component.$on("select", (e: CustomEvent<string>) => on_select(e.detail))
    await fireEvent.click(screen.getByRole("button", { name: /Build an eval/ }))
    expect(on_select.mock.calls).toEqual([
      ["Help me create an eval to measure and improve my AI system"],
    ])
  })
})
