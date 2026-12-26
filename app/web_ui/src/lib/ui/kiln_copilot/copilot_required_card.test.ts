// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest"
import { cleanup, render } from "@testing-library/svelte"
import AssistantProRequired from "./assistant_pro_required.svelte"
import CopilotRequiredCard from "./copilot_required_card.svelte"

afterEach(cleanup)

const card = (container: HTMLElement) => container.firstElementChild!

describe("CopilotRequiredCard", () => {
  it("has only its intro when nothing goes below the buttons", () => {
    const { container } = render(CopilotRequiredCard, {
      props: { description_markdown: "Needs Kiln Pro.", auth_href: "/auth" },
    })
    expect(card(container).children).toHaveLength(1)
  })

  it("shows what goes below the buttons after them", () => {
    const { container } = render(AssistantProRequired)
    expect(card(container).children).toHaveLength(2)
    expect(
      [...container.querySelectorAll("a")].map((a) => a.textContent?.trim()),
    ).toEqual(["Log in to Kiln", "connect Claude/Codex to Kiln"])
  })
})
