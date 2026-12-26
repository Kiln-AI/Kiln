// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/svelte"
import ChatWelcome from "./chat_welcome.svelte"

afterEach(cleanup)

describe("ChatWelcome", () => {
  it("ends with the ways to use Kiln without a suggestion", () => {
    const { container } = render(ChatWelcome)
    const lines = [...container.querySelectorAll("p")].map((p) =>
      p.textContent?.replace(/\s+/g, " ").trim(),
    )
    expect(lines).toEqual([
      "Or just ask — I can work with any task in your project.",
      "Or connect Claude/Codex to Kiln.",
    ])
    expect(
      screen
        .getByRole("link", { name: "connect Claude/Codex to Kiln" })
        .getAttribute("href"),
    ).toBe("/settings/connect_agent")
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
