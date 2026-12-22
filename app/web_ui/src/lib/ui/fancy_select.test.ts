// @vitest-environment jsdom
import { describe, it, expect, vi, beforeAll } from "vitest"
import { cleanup, render, screen } from "@testing-library/svelte"
import type { OptionGroup } from "./fancy_select_types"

// The list only opens on a mounted control.
vi.mock("svelte", async (importOriginal) =>
  (await import("$lib/test_support/browser_svelte")).browser_svelte(
    importOriginal,
  ),
)
vi.mock("$app/navigation", () => ({ goto: vi.fn() }))

const FancySelect = (await import("./fancy_select.svelte")).default

beforeAll(() => {
  if (typeof globalThis.ResizeObserver === "undefined") {
    // eslint-disable-next-line @typescript-eslint/no-extraneous-class
    class ResizeObserverStub {
      observe() {}
      unobserve() {}
      disconnect() {}
    }
    ;(
      globalThis as unknown as { ResizeObserver: typeof ResizeObserverStub }
    ).ResizeObserver = ResizeObserverStub
  }
})

const options: OptionGroup[] = [
  {
    options: [
      { label: "Search", value: "search" },
      { label: "Fetch", value: "fetch" },
    ],
  },
]

function label_for(
  props: { selected: unknown } & Record<string, unknown>,
): string {
  const { container } = render(FancySelect, {
    props: { options, empty_label: "None", ...props },
  })
  return container.querySelector("span.truncate")?.textContent?.trim() ?? ""
}

const name_unlisted = (value: unknown) =>
  value === "unlisted_tool" ? "Unlisted Tool" : null

describe("FancySelect selected label", () => {
  it("shows empty_label for an unlisted value by default", () => {
    expect(
      label_for({ multi_select: true, selected: ["search", "unlisted_tool"] }),
    ).toBe("2 Selected: Search, None")
  })

  it("names unlisted values with unlisted_value_label in a multi select", () => {
    expect(
      label_for({
        multi_select: true,
        selected: ["search", "unlisted_tool", "other"],
        unlisted_value_label: name_unlisted,
      }),
    ).toBe("3 Selected: Search, Unlisted Tool, None")
  })

  it("names a lone unlisted value", () => {
    expect(
      label_for({
        multi_select: true,
        selected: ["unlisted_tool"],
        unlisted_value_label: name_unlisted,
      }),
    ).toBe("Unlisted Tool")
    expect(
      label_for({
        selected: "unlisted_tool",
        unlisted_value_label: name_unlisted,
      }),
    ).toBe("Unlisted Tool")
  })

  it("still shows empty_label when nothing is selected", () => {
    expect(
      label_for({
        multi_select: true,
        selected: [],
        unlisted_value_label: name_unlisted,
      }),
    ).toBe("None")
  })
})

describe("FancySelect open_on_mount and select_class", () => {
  function render_select(props: Record<string, unknown>) {
    cleanup()
    render(FancySelect, { props: { options, selected: null, ...props } })
    return screen.getByRole("listbox")
  }

  it("starts closed, with no added classes, by default", async () => {
    const select = render_select({})
    await new Promise((resolve) => setTimeout(resolve, 5))
    expect(screen.queryAllByRole("option")).toHaveLength(0)
    expect(select.className).toMatch(/^select select-bordered +w-full/)
  })

  it("opens and takes focus with open_on_mount", async () => {
    const select = render_select({ open_on_mount: true })
    expect(await screen.findAllByRole("option")).toHaveLength(2)
    expect(document.activeElement).toBe(select)
  })

  it("stays closed with open_on_mount when it's disabled", async () => {
    render_select({ open_on_mount: true, disabled: true })
    await new Promise((resolve) => setTimeout(resolve, 5))
    expect(screen.queryAllByRole("option")).toHaveLength(0)
  })

  it("adds select_class to its classes", () => {
    const select = render_select({ select_class: "select-sm" })
    expect(select.classList).toContain("select-sm")
    expect(select.classList).toContain("select-bordered")
  })
})
