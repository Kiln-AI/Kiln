// @vitest-environment jsdom
import { describe, it, expect, beforeAll, afterEach } from "vitest"
import { render, fireEvent, cleanup, waitFor } from "@testing-library/svelte"
import BadgeList from "./badge_list.svelte"

// jsdom does not implement HTMLDialogElement.showModal/close. The "+N more"
// modal relies on them, so polyfill with no-ops that track the open state.
beforeAll(() => {
  if (!HTMLDialogElement.prototype.showModal) {
    HTMLDialogElement.prototype.showModal = function () {
      this.open = true
    }
  }
  if (!HTMLDialogElement.prototype.close) {
    HTMLDialogElement.prototype.close = function () {
      this.open = false
    }
  }
})

afterEach(() => {
  cleanup()
})

describe("BadgeList", () => {
  it("renders a plain string as-is", () => {
    const { container } = render(BadgeList, { props: { items: "None" } })
    expect(container.textContent?.trim()).toBe("None")
  })

  it("renders all badges by default (no collapse)", () => {
    const { container } = render(BadgeList, {
      props: { items: ["alpha", "beta", "gamma"] },
    })
    expect(container.textContent).toContain("alpha")
    expect(container.textContent).toContain("beta")
    expect(container.textContent).toContain("gamma")
    expect(container.textContent).not.toContain("more")
  })

  it("collapses to the first badge plus a '+N more' badge", () => {
    const { container } = render(BadgeList, {
      props: { items: ["alpha", "beta", "gamma"], collapse: true },
    })
    // The inline row (distinguished by `items-center`) shows only the first
    // item plus the "+N more" badge; the rest live in the (hidden) modal.
    const inline = container.querySelector(".items-center")
    expect(inline?.textContent).toContain("alpha")
    expect(inline?.textContent).toContain("+2 more")
    expect(inline?.textContent).not.toContain("beta")
    expect(inline?.textContent).not.toContain("gamma")
  })

  it("does not collapse a single item", () => {
    const { container } = render(BadgeList, {
      props: { items: ["alpha"], collapse: true },
    })
    expect(container.textContent).toContain("alpha")
    expect(container.textContent).not.toContain("more")
  })

  it("truncates inline badges and keeps the full name on hover", () => {
    const name = "Owner all days to 2040-04-22"
    const { getByText } = render(BadgeList, {
      props: { items: [name, "beta"], links: ["/t/a", null] },
    })
    for (const item of [name, "beta"]) {
      const text = getByText(item)
      expect(text.classList.contains("truncate")).toBe(true)
      expect(text.closest(".badge")?.getAttribute("title")).toBe(item)
    }
  })

  it("shows full names, wrapped, in the modal", async () => {
    const { container, getByText } = render(BadgeList, {
      props: {
        items: ["alpha", "beta"],
        links: ["/t/a", null],
        collapse: true,
      },
    })
    await fireEvent.click(getByText("+1 more"))
    const badges = container.querySelectorAll("dialog .badge")
    expect(badges.length).toBe(2)
    for (const badge of badges) {
      expect(badge.classList.contains("badge-wrap")).toBe(true)
      expect(badge.querySelector(".truncate")).toBeNull()
    }
  })

  it.each([
    [11, false],
    [12, true],
  ])("with %i items, a wide modal is %s", async (count, wide) => {
    const items = Array.from({ length: count }, (_, i) => `item_${i}`)
    const { container, getByText } = render(BadgeList, {
      props: { items, collapse: true },
    })
    await fireEvent.click(getByText(`+${count - 1} more`))
    const box = container.querySelector("dialog .modal-box")
    expect(box?.classList.contains("max-w-3xl")).toBe(wide)
  })

  it("mounts the modal only once it is opened", async () => {
    const { container, getByText } = render(BadgeList, {
      props: { items: ["alpha", "beta"], collapse: true },
    })
    expect(container.querySelector("dialog")).toBeNull()
    await fireEvent.click(getByText("+1 more"))
    await waitFor(() =>
      expect(container.querySelector("dialog")?.open).toBe(true),
    )
  })

  it("opens a titled modal with the full list when '+N more' is clicked", async () => {
    const { container, getByText } = render(BadgeList, {
      props: {
        items: ["alpha", "beta", "gamma"],
        links: ["/t/a", "/t/b", "/t/c"],
        collapse: true,
        modal_title: "Available Tools",
      },
    })
    await fireEvent.click(getByText("+2 more"))
    const dialog = container.querySelector("dialog")
    expect(dialog?.textContent).toContain("Available Tools")
    expect(dialog?.textContent).toContain("beta")
    expect(dialog?.textContent).toContain("gamma")
    // Links render as anchors in the modal.
    const anchors = dialog?.querySelectorAll("a.badge")
    expect(anchors?.length).toBe(3)
    expect(anchors?.[2].getAttribute("href")).toBe("/t/c")
  })
})
