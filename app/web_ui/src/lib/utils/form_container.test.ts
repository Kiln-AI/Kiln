// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/svelte"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

// The fields register for validation from onMount.
vi.mock("svelte", async (importOriginal) =>
  (await import("$lib/test_support/browser_svelte")).browser_svelte(
    importOriginal,
  ),
)
vi.mock("$app/navigation", () => ({ beforeNavigate: vi.fn(), goto: vi.fn() }))

const Form = (await import("./__tests__/form_container_wrapper.svelte")).default

beforeEach(() => {
  vi.useFakeTimers()
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
})

describe("FormContainer", () => {
  async function submit_blank() {
    render(Form)
    await fireEvent.click(screen.getByRole("button", { name: /Submit/ }))
    expect(screen.getByText("Please correct the errors above")).toBeTruthy()
  }

  it("focuses the first field with an error", async () => {
    await submit_blank()
    await vi.runAllTimersAsync()
    expect(document.activeElement).toBe(screen.getByRole("textbox"))
  })

  it("has no timer left when it's removed before it focuses a field", async () => {
    await submit_blank()
    expect(vi.getTimerCount()).toBeGreaterThan(0)
    cleanup()
    expect(vi.getTimerCount()).toBe(0)
  })
})
