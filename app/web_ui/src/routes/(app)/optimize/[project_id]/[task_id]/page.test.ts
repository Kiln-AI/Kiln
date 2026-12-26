// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, screen } from "@testing-library/svelte"
import { readable } from "svelte/store"

const { mock_goto } = vi.hoisted(() => ({ mock_goto: vi.fn() }))

vi.mock("$app/stores", () => ({
  page: readable({
    params: { project_id: "proj1", task_id: "task1" },
    url: new URL("http://localhost/optimize/proj1/task1"),
  }),
}))
vi.mock("$app/navigation", () => ({ goto: mock_goto }))
vi.mock("$lib/agent", () => ({ agentInfo: { set: vi.fn() } }))

const Page = (await import("./+page.svelte")).default

describe("Optimize +page.svelte", () => {
  afterEach(() => {
    cleanup()
    mock_goto.mockReset()
  })

  it("shows the ways to tune by hand", () => {
    render(Page)
    expect(screen.getByRole("heading", { name: "Manual Tuning" })).toBeTruthy()
    expect(
      screen
        .getAllByRole("button")
        .map((card) => card.getAttribute("aria-label")),
    ).toEqual([
      "Refine Prompt",
      "Try Other Models",
      "Fine-Tune",
      "Add Docs & Search (RAG)",
      "Add Tools (MCP)",
      "Add Sub-Agents",
      "Add Skills",
    ])
  })

  it.each([
    ["Refine Prompt", "/prompts/proj1/task1/prompt_generators?from=optimize"],
    ["Try Other Models", "/models"],
    ["Add Skills", "/skills/proj1/create?from=optimize&task_id=task1"],
  ])("opens the page of the card %s", async (card, href) => {
    render(Page)
    await fireEvent.click(screen.getByRole("button", { name: card }))
    expect(mock_goto.mock.calls).toEqual([[href]])
  })

  it("leaves the list of run configs to its own page", () => {
    render(Page)
    expect(screen.queryByRole("table")).toBeNull()
    expect(
      screen.queryByRole("button", { name: "Create Run Config" }),
    ).toBeNull()
  })
})
