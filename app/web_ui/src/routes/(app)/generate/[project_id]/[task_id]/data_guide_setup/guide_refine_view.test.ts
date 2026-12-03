// @vitest-environment jsdom
// The edit dialog's text is a buffer over the saved guide. While it differs
// from the saved guide the dialog offers Save Without Verifying, and its form
// warns before the page unloads, so the buffer must follow every saved guide.
import { cleanup, render } from "@testing-library/svelte"
import { tick } from "svelte"
import { afterEach, describe, expect, it, vi } from "vitest"

vi.mock("$app/navigation", () => ({ beforeNavigate: vi.fn(), goto: vi.fn() }))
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
})
