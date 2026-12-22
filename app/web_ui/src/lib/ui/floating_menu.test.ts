// @vitest-environment jsdom
import { describe, it, expect, vi } from "vitest"
import { render, fireEvent } from "@testing-library/svelte"
import FloatingMenu from "./floating_menu.svelte"
import type { FloatingMenuItem } from "./floating_menu_types"

function renderMenu(items: FloatingMenuItem[], props = {}) {
  return render(FloatingMenu, {
    props: { items, ...props },
    // Provide a trigger slot via the default slot content approach isn't
    // straightforward in Svelte 4 testing-library. We'll test with items
    // and check the wrapper renders.
  })
}

describe("FloatingMenu component rendering", () => {
  it("renders nothing when all items are hidden", () => {
    const items: FloatingMenuItem[] = [
      { label: "A", onclick: () => {}, hidden: true },
      { label: "B", onclick: () => {}, hidden: true },
    ]
    const { container } = renderMenu(items)
    expect(container.querySelector(".relative")).toBeNull()
  })

  it("renders nothing when items array is empty", () => {
    const { container } = renderMenu([])
    expect(container.querySelector(".relative")).toBeNull()
  })

  it("renders the wrapper when there are visible items", () => {
    const items: FloatingMenuItem[] = [
      { label: "Edit", onclick: () => {} },
      { label: "Delete", onclick: () => {} },
    ]
    const { container } = renderMenu(items)
    expect(container.querySelector(".relative.inline-block")).not.toBeNull()
  })

  it("does not render menu items until trigger is clicked", () => {
    const items: FloatingMenuItem[] = [{ label: "Edit", onclick: () => {} }]
    const { container } = renderMenu(items)
    expect(container.querySelector("ul")).toBeNull()
  })

  it("renders menu items after trigger click", async () => {
    const items: FloatingMenuItem[] = [
      { label: "Edit", onclick: () => {} },
      { label: "Delete", onclick: () => {} },
    ]
    const { container } = renderMenu(items)
    const trigger = container.querySelector(
      ".relative.inline-block > div",
    ) as HTMLElement
    await fireEvent.click(trigger)
    const listItems = container.querySelectorAll("li")
    expect(listItems).toHaveLength(2)
  })

  it("excludes hidden items from the rendered menu", async () => {
    const items: FloatingMenuItem[] = [
      { label: "Edit", onclick: () => {} },
      { label: "Secret", onclick: () => {}, hidden: true },
      { label: "Delete", onclick: () => {} },
    ]
    const { container } = renderMenu(items)
    const trigger = container.querySelector(
      ".relative.inline-block > div",
    ) as HTMLElement
    await fireEvent.click(trigger)
    const listItems = container.querySelectorAll("li")
    expect(listItems).toHaveLength(2)
    expect(container.textContent).toContain("Edit")
    expect(container.textContent).not.toContain("Secret")
    expect(container.textContent).toContain("Delete")
  })

  it("renders href items as <a> tags", async () => {
    const items: FloatingMenuItem[] = [
      { label: "Link Item", href: "/some/path" },
    ]
    const { container } = renderMenu(items)
    const trigger = container.querySelector(
      ".relative.inline-block > div",
    ) as HTMLElement
    await fireEvent.click(trigger)
    const anchor = container.querySelector("a")
    expect(anchor).not.toBeNull()
    expect(anchor?.getAttribute("href")).toBe("/some/path")
    expect(anchor?.textContent?.trim()).toBe("Link Item")
    expect(container.querySelector("li button")).toBeNull()
  })

  it("renders onclick items as <button> tags", async () => {
    const items: FloatingMenuItem[] = [
      { label: "Action Item", onclick: () => {} },
    ]
    const { container } = renderMenu(items)
    const trigger = container.querySelector(
      ".relative.inline-block > div",
    ) as HTMLElement
    await fireEvent.click(trigger)
    const button = container.querySelector("li button")
    expect(button).not.toBeNull()
    expect(button?.textContent?.trim()).toBe("Action Item")
    expect(container.querySelector("a")).toBeNull()
  })

  it("calls onclick when a button item is clicked", async () => {
    const handler = vi.fn()
    const items: FloatingMenuItem[] = [{ label: "Do It", onclick: handler }]
    const { container } = renderMenu(items)
    const trigger = container.querySelector(
      ".relative.inline-block > div",
    ) as HTMLElement
    await fireEvent.click(trigger)
    const button = container.querySelector("li button") as HTMLElement
    await fireEvent.click(button)
    expect(handler).toHaveBeenCalledOnce()
  })

  it("calls onclick on href items when both href and onclick are provided", async () => {
    const handler = vi.fn()
    const items: FloatingMenuItem[] = [
      { label: "Both", href: "/path", onclick: handler },
    ]
    const { container } = renderMenu(items)
    const trigger = container.querySelector(
      ".relative.inline-block > div",
    ) as HTMLElement
    await fireEvent.click(trigger)
    const anchor = container.querySelector("a") as HTMLElement
    await fireEvent.click(anchor)
    expect(handler).toHaveBeenCalledOnce()
  })

  it("closes menu after clicking a button item", async () => {
    const items: FloatingMenuItem[] = [{ label: "Action", onclick: () => {} }]
    const { container } = renderMenu(items)
    const trigger = container.querySelector(
      ".relative.inline-block > div",
    ) as HTMLElement
    await fireEvent.click(trigger)
    expect(container.querySelector("ul")).not.toBeNull()
    const button = container.querySelector("li button") as HTMLElement
    await fireEvent.click(button)
    expect(container.querySelector("ul")).toBeNull()
  })

  it("toggles menu open and closed on trigger clicks", async () => {
    const items: FloatingMenuItem[] = [{ label: "Item", onclick: () => {} }]
    const { container } = renderMenu(items)
    const trigger = container.querySelector(
      ".relative.inline-block > div",
    ) as HTMLElement
    await fireEvent.click(trigger)
    expect(container.querySelector("ul")).not.toBeNull()
    await fireEvent.click(trigger)
    expect(container.querySelector("ul")).toBeNull()
  })
})

describe("FloatingMenu notes, current item and dividers", () => {
  async function open_menu(items: FloatingMenuItem[], props = {}) {
    const { container } = renderMenu(items, props)
    await fireEvent.click(
      container.querySelector(".relative.inline-block > div") as HTMLElement,
    )
    return container.querySelector("ul") as HTMLElement
  }

  it("shows none of them by default", async () => {
    const list = await open_menu([{ label: "Edit", onclick: () => {} }])
    const button = list.querySelector("button") as HTMLElement
    expect(list.querySelectorAll("li")).toHaveLength(1)
    expect(button.textContent?.trim()).toBe("Edit")
    expect(button.classList).not.toContain("active")
    expect(button.hasAttribute("aria-current")).toBe(false)
    expect(list.className).not.toContain("overflow-y-auto")
  })

  it("shows a note, marks the current item and draws a divider", async () => {
    const list = await open_menu([
      { label: "All", active: true, onclick: () => {} },
      {
        label: "core",
        note: "13 evals",
        divider_before: true,
        onclick: () => {},
      },
    ])
    const [all, core] = Array.from(list.querySelectorAll("button"))
    expect(all.classList).toContain("active")
    expect(all.getAttribute("aria-current")).toBe("true")
    expect(core.hasAttribute("aria-current")).toBe(false)
    expect(core.textContent?.replace(/\s+/g, " ").trim()).toBe("core 13 evals")

    const entries = Array.from(list.querySelectorAll("li"))
    expect(entries).toHaveLength(3)
    expect(entries[1].getAttribute("aria-hidden")).toBe("true")
    expect(entries[1].childElementCount).toBe(0)
  })

  it("lines the notes up at the end of their rows only when asked", async () => {
    const items = [{ label: "Train", note: "7 changed", onclick: () => {} }]
    for (const align_notes of [false, true]) {
      const { container, unmount } = renderMenu(items, { align_notes })
      await fireEvent.click(
        container.querySelector(".relative.inline-block > div") as HTMLElement,
      )
      const row = container.querySelector("li button > span") as HTMLElement
      expect(row.classList.contains("justify-between")).toBe(align_notes)
      unmount()
    }
  })

  it("makes the current item bold, and darkens its note for contrast", async () => {
    const list = await open_menu([
      { label: "core", note: "13 evals", active: true, onclick: () => {} },
      { label: "tone", note: "7 evals", onclick: () => {} },
    ])
    const items = Array.from(list.querySelectorAll("button"))
    expect(items.map((item) => item.classList.contains("font-medium"))).toEqual(
      [true, false],
    )
    expect(
      items.map((item) => item.querySelector("span span")?.className),
    ).toEqual(["font-normal text-gray-600", "text-gray-500"])
  })

  it("scrolls a long list with scrollable", async () => {
    const list = await open_menu([{ label: "Edit", onclick: () => {} }], {
      scrollable: true,
    })
    expect(list.className).toContain("overflow-y-auto")
  })
})

describe("FloatingMenu in a dialog", () => {
  it("takes Escape while it's open, wherever focus is, and leaves it alone when closed", async () => {
    const { container } = renderMenu([{ label: "Edit", onclick: () => {} }])
    const trigger = container.querySelector(
      ".relative.inline-block > div",
    ) as HTMLElement
    const on_keydown = vi.fn()
    document.body.addEventListener("keydown", on_keydown)
    // False when the default action, closing the dialog, was prevented.
    const press_escape = () =>
      fireEvent.keyDown(document.body, { key: "Escape" })

    await fireEvent.click(trigger)
    expect(await press_escape()).toBe(false)
    expect(container.querySelector("ul")).toBeNull()
    expect(on_keydown).not.toHaveBeenCalled()

    expect(await press_escape()).toBe(true)
    expect(on_keydown).toHaveBeenCalledOnce()
    document.body.removeEventListener("keydown", on_keydown)
  })
})
