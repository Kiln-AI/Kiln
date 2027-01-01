// @vitest-environment jsdom
// The edit dialog's text is a buffer over the saved guide. While it differs
// from the saved guide the dialog offers Save Without Verifying, and its form
// warns before the page unloads, so the buffer must follow every saved guide.
import { cleanup, fireEvent, render, screen } from "@testing-library/svelte"
import { tick } from "svelte"
import { afterEach, describe, expect, it, vi } from "vitest"
import { KilnError } from "$lib/utils/error_handlers"

vi.mock("$app/navigation", () => ({ beforeNavigate: vi.fn(), goto: vi.fn() }))
vi.mock("$lib/utils/leaving", () => ({ track_leaving: () => () => false }))
// The run options tiles load models and run configs this test has no data for.
vi.mock("./run_options_tiles.svelte", async () => {
  const { default: Stub } = await import(
    "$lib/ui/run_config_component/__tests__/empty_stub.svelte"
  )
  return { default: Stub }
})

const GuideRefineView = (await import("./guide_refine_view.svelte")).default

afterEach(() => cleanup())

function edit_text(container: HTMLElement): string {
  return (container.querySelector("#edit_guide_text") as HTMLTextAreaElement)
    .value
}

function offers_unsaved_edits(container: HTMLElement): boolean {
  return (container.textContent ?? "").includes("Save Without Verifying")
}

describe("guide_refine_view", () => {
  it("holds no unsaved edits once the saved guide loads", async () => {
    const { component, container } = render(GuideRefineView, {
      props: { project_id: "p1", guide: "" },
    })
    component.$set({ guide: "The loaded guide." })
    await tick()

    expect(edit_text(container)).toBe("The loaded guide.")
    expect(offers_unsaved_edits(container)).toBe(false)
  })

  it("holds no unsaved edits after the guide is saved from outside the view", async () => {
    const { component, container } = render(GuideRefineView, {
      props: { project_id: "p1", guide: "The first guide." },
    })
    component.$set({ guide: "The guide saved from the text dialog." })
    await tick()

    expect(edit_text(container)).toBe("The guide saved from the text dialog.")
    expect(offers_unsaved_edits(container)).toBe(false)
  })
  it.each([
    { result: "fails", save_error: new KilnError("Disk full") },
    { result: "works", save_error: null },
  ])(
    "keeps the dialog open while it saves, and closes it only if that works: it $result",
    async ({ save_error }) => {
      // jsdom doesn't have these.
      const close = vi.fn()
      HTMLDialogElement.prototype.close = close
      HTMLDialogElement.prototype.showModal = function () {
        this.open = true
      }
      const { component, container } = render(GuideRefineView, {
        props: { project_id: "p1", guide: "The saved guide." },
      })
      const save = vi.fn()
      component.$on("save", (event) => save(event.detail))
      component.open_edit_dialog()
      await fireEvent.input(container.querySelector("#edit_guide_text")!, {
        target: { value: "My edit." },
      })
      await fireEvent.click(
        screen.getByRole("button", { name: "Save Without Verifying" }),
      )
      expect(save).toHaveBeenCalledWith({ guide: "My edit." })
      expect(close).not.toHaveBeenCalled()

      component.$set({ save_submitting: false, save_error })
      await tick()
      expect(close).toHaveBeenCalledTimes(save_error ? 0 : 1)
      expect(edit_text(container)).toBe("My edit.")
      expect(screen.queryByText("Disk full") !== null).toBe(!!save_error)
    },
  )

  describe("when the edit dialog is closed", () => {
    const question = vi.fn()

    async function edit() {
      vi.stubGlobal("confirm", question)
      question.mockReset()
      HTMLDialogElement.prototype.showModal = function () {
        this.open = true
      }
      HTMLDialogElement.prototype.close = function () {
        this.open = false
        this.dispatchEvent(new Event("close"))
      }
      const { component, container } = render(GuideRefineView, {
        props: { project_id: "p1", guide: "The saved guide." },
      })
      component.open_edit_dialog()
      const text =
        container.querySelector<HTMLTextAreaElement>("#edit_guide_text")!
      await fireEvent.input(text, { target: { value: "My edit." } })
      return { component, text, dialog: text.closest("dialog")! }
    }
    afterEach(() => {
      vi.unstubAllGlobals()
    })

    it.each([
      { answer: "Cancel", open: true, value: "My edit." },
      { answer: "OK", open: false, value: "The saved guide." },
    ])(
      "asks about a changed text: $answer",
      async ({ answer, open, value }) => {
        const { text, dialog } = await edit()
        question.mockReturnValue(answer === "OK")
        dialog.close()
        await tick()
        expect(question).toHaveBeenCalledOnce()
        expect(dialog.open).toBe(open)
        expect(text.value).toBe(value)
      },
    )

    it.each([
      { result: "fails", save_error: new KilnError("Disk full"), open: true },
      { result: "works", save_error: null, open: false },
    ])(
      "while it saves, asks nothing, and opens again only if that fails: it $result",
      async ({ save_error, open }) => {
        const { component, text, dialog } = await edit()
        await fireEvent.click(
          screen.getByRole("button", { name: "Save Without Verifying" }),
        )
        expect(text.disabled).toBe(true)
        dialog.close()
        await tick()
        expect(dialog.open).toBe(false)

        if (!save_error) component.$set({ guide: "My edit." })
        component.$set({ save_submitting: false, save_error })
        await tick()
        expect(dialog.open).toBe(open)
        expect(text.value).toBe("My edit.")
        expect(question).not.toHaveBeenCalled()
      },
    )

    it("still has the text when it's opened again while that saves, and the save fails", async () => {
      const { component, text, dialog } = await edit()
      await fireEvent.click(
        screen.getByRole("button", { name: "Save Without Verifying" }),
      )
      dialog.close()
      await tick()
      component.open_edit_dialog()
      await tick()
      expect(dialog.open).toBe(true)
      expect(text.value).toBe("My edit.")

      const save_error = new KilnError("Disk full")
      component.$set({ save_submitting: false, save_error })
      await tick()
      expect(text.value).toBe("My edit.")
      expect(screen.queryByText("Disk full")).not.toBeNull()
    })
  })
})
