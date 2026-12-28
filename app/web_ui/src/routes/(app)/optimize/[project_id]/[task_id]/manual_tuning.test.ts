// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/svelte"
import { afterEach, describe, expect, it, vi } from "vitest"

const { mock_goto } = vi.hoisted(() => ({ mock_goto: vi.fn() }))
vi.mock("$app/navigation", () => ({ goto: mock_goto }))

const ManualTuning = (await import("./manual_tuning.svelte")).default

const CARDS = [
  ["Refine Prompt", "/prompts/p1/t1/prompt_generators?from=optimize"],
  ["Try Other Models", "/models"],
  ["Add Tools (MCP)", "/tools/p1"],
  ["Add Sub-Agents", "/sub_agents/p1"],
  ["Add Skills", "/skills/p1/create?from=optimize&task_id=t1"],
  ["Add Docs & Search (RAG)", "/docs/p1"],
  ["Fine-Tune", "/fine_tune/p1/t1"],
]

afterEach(() => {
  cleanup()
  mock_goto.mockReset()
})

const render_cards = () =>
  render(ManualTuning, { props: { project_id: "p1", task_id: "t1" } })

describe("ManualTuning", () => {
  it("has a card for each item under Run Configs, in the same order", () => {
    render_cards()
    expect(screen.getByRole("heading", { name: "Manual Tuning" })).toBeTruthy()
    expect(
      screen
        .getAllByRole("button")
        .map((card) => card.getAttribute("aria-label")),
    ).toEqual(CARDS.map(([name]) => name))
  })

  it.each(CARDS)("opens the page of %s", async (name, href) => {
    render_cards()
    await fireEvent.click(screen.getByRole("button", { name }))
    expect(mock_goto.mock.calls).toEqual([[href]])
  })

  it("draws each score out of five", () => {
    render_cards()
    const card = screen.getByRole("button", { name: "Fine-Tune" })
    const scores = ["Impact", "Cost Efficiency", "Ease"].map((label) => {
      const row = [...card.querySelectorAll("span")].find(
        (span) => span.textContent === label,
      )?.parentElement
      return [
        row?.querySelectorAll(".bg-secondary").length,
        row?.querySelectorAll(".bg-gray-200").length,
      ]
    })
    expect(scores).toEqual([
      [3, 2],
      [4, 1],
      [1, 4],
    ])
  })
})
