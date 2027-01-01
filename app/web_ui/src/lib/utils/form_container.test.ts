// @vitest-environment jsdom
import { tick } from "svelte"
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

  it("skips a field in a closed dialog when it takes the focus", () => {
    render(Form, { focus_on_mount: true, with_closed_dialog: true })
    expect(document.activeElement).toBe(document.querySelector("#name"))
  })

  it("doesn't submit with Ctrl+Enter while its button is off", async () => {
    const { component } = render(Form, { value: "Ada", submit_disabled: true })
    const on_submit = vi.fn()
    component.$on("submit", on_submit)
    const press = async () => {
      await fireEvent.keyDown(window, { key: "Enter", ctrlKey: true })
      await vi.runAllTimersAsync()
    }
    await press()
    expect(on_submit).not.toHaveBeenCalled()
    component.$set({ submit_disabled: false })
    await tick()
    await press()
    expect(on_submit).toHaveBeenCalledOnce()
  })

  it("doesn't submit with Ctrl+Enter when a dialog covers the page", async () => {
    const dialog = document.createElement("dialog")
    dialog.setAttribute("open", "")
    document.body.append(dialog)
    const { component } = render(Form, { value: "Ada" })
    const on_submit = vi.fn()
    component.$on("submit", on_submit)
    const press = async () => {
      const event = { key: "Enter", ctrlKey: true }
      const passed_on = await fireEvent.keyDown(window, event)
      await vi.runAllTimersAsync()
      return passed_on
    }
    expect(await press()).toBe(true)
    expect(on_submit).not.toHaveBeenCalled()
    dialog.remove()
    expect(await press()).toBe(false)
    expect(on_submit).toHaveBeenCalledOnce()
  })

  it("submits once when Ctrl+Enter is held down", async () => {
    const { component } = render(Form, { value: "Ada" })
    const on_submit = vi.fn()
    component.$on("submit", on_submit)
    const press = async (repeat: boolean) => {
      const event = { key: "Enter", ctrlKey: true, repeat }
      await fireEvent.keyDown(window, event)
      await vi.runAllTimersAsync()
    }
    // The keys were first pressed in a dialog, which has closed since.
    await press(true)
    expect(on_submit).not.toHaveBeenCalled()
    await press(false)
    await press(true)
    expect(on_submit).toHaveBeenCalledOnce()
  })

  describe.each(["the page", "an open dialog", "a closed dialog"])(
    "in %s",
    (place) => {
      const works = place !== "a closed dialog"
      const on_submit = vi.fn()

      beforeEach(() => {
        on_submit.mockReset()
        const target = document.createElement(
          place === "the page" ? "div" : "dialog",
        )
        if (place === "an open dialog") target.setAttribute("open", "")
        document.body.append(target)
        const { component } = render(Form, {
          target,
          props: { focus_on_mount: true, value: "Ada" },
        })
        component.$on("submit", on_submit)
      })

      it(`${works ? "takes" : "doesn't take"} the focus`, () => {
        const field = document.querySelector("#name")
        expect(document.activeElement === field).toBe(works)
      })

      it(`${works ? "submits" : "doesn't submit"} with Ctrl+Enter`, async () => {
        const passed_on = await fireEvent.keyDown(window, {
          key: "Enter",
          ctrlKey: true,
        })
        await vi.runAllTimersAsync()
        expect(on_submit).toHaveBeenCalledTimes(works ? 1 : 0)
        expect(passed_on).toBe(!works)
      })
    },
  )
})
