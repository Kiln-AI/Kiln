// @vitest-environment jsdom
import { describe, it, expect, afterEach } from "vitest"
import { render, cleanup } from "@testing-library/svelte"
import Dialog from "./dialog.svelte"
import ActionsLeftHarness from "./dialog_actions_left_harness.test.svelte"

afterEach(cleanup)

// The width prop is the dialog's only sizing control, and each value maps to
// one Tailwind max-width. Tailwind purges classes it can't see in the source,
// so the widths are also force-listed in a hidden div in the component.
function modal_box_class(width?: "normal" | "wide" | "extra_wide"): string {
  const props = width ? { title: "Trace", width } : { title: "Trace" }
  const { container } = render(Dialog, { props })
  const box = container.querySelector(".modal-box")
  if (!box) throw new Error("no modal-box rendered")
  return box.className
}

describe("Dialog width", () => {
  it("caps a normal dialog at the daisyUI default", () => {
    const className = modal_box_class()
    expect(className).not.toContain("w-11/12")
    expect(className).not.toContain("max-w-3xl")
    expect(className).not.toContain("max-w-7xl")
  })

  it("caps a wide dialog at 3xl", () => {
    const className = modal_box_class("wide")
    expect(className).toContain("w-11/12")
    expect(className).toContain("max-w-3xl")
  })

  it("caps an extra wide dialog at 7xl", () => {
    const className = modal_box_class("extra_wide")
    expect(className).toContain("w-11/12")
    expect(className).toContain("max-w-7xl")
    expect(className).not.toContain("max-w-3xl")
  })

  it("keeps every width class in the source for the compiler", () => {
    const { container } = render(Dialog, { props: { title: "Trace" } })
    const forced = container.querySelector(".modal-box > .hidden")
    expect(forced?.className).toContain("max-w-3xl")
    expect(forced?.className).toContain("max-w-7xl")
  })
})

describe("Dialog scroll_content", () => {
  it("scrolls the whole dialog unless asked", () => {
    expect(modal_box_class()).not.toContain("overflow-hidden")
  })

  it("leaves scrolling to the content, so the rest stays in view", () => {
    const { container } = render(Dialog, {
      props: { title: "Trace", scroll_content: true },
    })
    expect(container.querySelector(".modal-box")?.className).toContain(
      "flex flex-col overflow-hidden",
    )
  })
})

describe("Dialog truncate_title", () => {
  const heading = (truncate_title: boolean) =>
    render(Dialog, {
      props: { title: "A long title", truncate_title },
    }).container.querySelector("h3")

  it("wraps the title unless asked", () => {
    expect(heading(false)?.className).not.toContain("truncate")
    expect(heading(false)?.hasAttribute("title")).toBe(false)
  })

  it("cuts the title to one line, with all of it on hover", () => {
    expect(heading(true)?.className).toContain("truncate")
    expect(heading(true)?.title).toBe("A long title")
  })
})

describe("Dialog actions_left", () => {
  function row_of(button: HTMLElement): HTMLElement {
    const row = button.closest<HTMLElement>(".justify-end")
    if (!row) throw new Error("no action row rendered")
    return row
  }

  it("puts the slot before the buttons, in their row", () => {
    const { getByText, getByTestId } = render(ActionsLeftHarness)
    const row = row_of(getByText("Cancel"))
    expect(row.children).toHaveLength(2)
    expect(row.children[0].contains(getByTestId("clear"))).toBe(true)
  })

  it("leaves the row to the buttons without it", () => {
    const { getByText } = render(Dialog, {
      props: {
        title: "Edit",
        action_buttons: [{ label: "Cancel", isCancel: true }],
      },
    })
    expect(row_of(getByText("Cancel")).children).toHaveLength(1)
  })
})
