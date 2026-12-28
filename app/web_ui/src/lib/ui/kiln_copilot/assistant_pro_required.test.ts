// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest"
import { cleanup, render, screen } from "@testing-library/svelte"
import AssistantProRequired from "./assistant_pro_required.svelte"

afterEach(cleanup)

const text = (element: Element) =>
  element.textContent?.replace(/\s+/g, " ").trim()

describe.each([
  { place: "on the page", compact: false },
  { place: "in the side panel and the dialog", compact: true },
])("AssistantProRequired $place", ({ compact }) => {
  it("offers to connect an agent first, then the Kiln Assistant", () => {
    const { container } = render(AssistantProRequired, { props: { compact } })
    expect(text(container)).toBe(
      [
        "Connect Your Agent",
        "Let Claude or Codex optimize agents with Kiln.",
        "Connect MCP",
        "or",
        "Kiln Assistant",
        "Use Kiln's assistant in app, to build and optimize.",
        "Log In to Kiln",
      ].join(" "),
    )
  })

  it("gives both choices the same button", () => {
    render(AssistantProRequired, { props: { compact } })
    const buttons = screen.getAllByRole("link")
    expect(
      buttons.map((button) => [text(button), button.getAttribute("href")]),
    ).toEqual([
      ["Connect MCP", "/settings/connect_agent"],
      ["Log In to Kiln", "/assistant/pro_auth"],
    ])
    for (const button of buttons) {
      expect([...button.classList].sort()).toEqual([
        "btn",
        "btn-outline",
        "btn-primary",
      ])
    }
  })

  it("names the agents of its logos", () => {
    render(AssistantProRequired, { props: { compact } })
    expect(
      screen
        .getAllByRole("img")
        .map((logo) => [logo.getAttribute("alt"), logo.getAttribute("src")]),
    ).toEqual([
      ["Claude", "/images/claude.svg"],
      ["Codex", "/images/openai.svg"],
      ["OpenCode", "/images/opencode.svg"],
    ])
  })
})
