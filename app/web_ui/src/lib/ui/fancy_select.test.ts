// @vitest-environment jsdom
import {
  afterEach,
  beforeAll,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from "vitest"
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/svelte"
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

afterEach(cleanup)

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

describe("FancySelect Escape", () => {
  function render_select(multi_select: boolean) {
    return render(FancySelect, {
      props: { options, multi_select, selected: multi_select ? [] : null },
    })
  }

  const select = () => screen.getByRole("listbox")
  const list_is_open = () => screen.queryAllByRole("option").length > 0

  /** Presses a key where focus is. True when the select took the key. */
  async function press(key: string): Promise<boolean> {
    return !(await fireEvent.keyDown(document.activeElement!, { key }))
  }

  /** Opens the list, and waits until it's placed. */
  async function open_with_keyboard() {
    select().focus()
    await press("Enter")
    const option = screen.getAllByRole("option")[0]
    const list = option.closest<HTMLElement>(".fixed")!
    await waitFor(() => expect(list.style.left).not.toBe(""))
  }

  /** Clicks an option, with the focus move that a browser makes. */
  async function pick_with_mouse(name: string) {
    const option = screen.getByRole("option", { name })
    await fireEvent.mouseDown(option)
    option.focus()
    await fireEvent.click(option)
  }

  async function expect_escape_closes_only_the_list() {
    expect(list_is_open()).toBe(true)
    expect(await press("Escape")).toBe(true)
    expect(list_is_open()).toBe(false)
    expect(await press("Escape")).toBe(false)
  }

  describe.each([
    { mode: "single", multi_select: false },
    { mode: "multi", multi_select: true },
  ])("in a $mode select", ({ multi_select }) => {
    // A single select closes its list after a pick.
    async function reopen_after_pick() {
      if (!multi_select) {
        await waitFor(() => expect(list_is_open()).toBe(false))
        await waitFor(() => expect(document.activeElement).toBe(select()))
        await open_with_keyboard()
      }
    }

    it("closes only the list before a pick", async () => {
      render_select(multi_select)
      await open_with_keyboard()
      await expect_escape_closes_only_the_list()
    })

    it("closes only the list after a mouse pick", async () => {
      render_select(multi_select)
      await open_with_keyboard()
      await pick_with_mouse("Fetch")
      expect(select().textContent?.trim()).toBe("Fetch")
      await reopen_after_pick()
      await expect_escape_closes_only_the_list()
      expect(document.activeElement).toBe(select())
    })

    it("closes only the list after a keyboard pick", async () => {
      render_select(multi_select)
      await open_with_keyboard()
      await press("ArrowDown")
      await press("Enter")
      expect(select().textContent?.trim()).toBe("Fetch")
      await reopen_after_pick()
      await expect_escape_closes_only_the_list()
      expect(document.activeElement).toBe(select())
    })
  })

  it("closes only the list when focus is elsewhere on the page", async () => {
    render_select(true)
    await open_with_keyboard()
    select().blur()
    expect(document.activeElement).toBe(document.body)
    await expect_escape_closes_only_the_list()
  })

  it("clears a search first, wherever focus is in the list", async () => {
    render_select(true)
    await open_with_keyboard()
    await press("f")
    expect(screen.getAllByRole("option")).toHaveLength(1)
    await pick_with_mouse("Fetch")

    expect(await press("Escape")).toBe(true)
    expect(screen.getAllByRole("option")).toHaveLength(2)
    expect(document.activeElement).toBe(select())
    await expect_escape_closes_only_the_list()
  })

  it("leaves Escape alone once it's removed with its list open", async () => {
    const { unmount } = render_select(true)
    await open_with_keyboard()
    unmount()
    expect(await press("Escape")).toBe(false)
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

describe("FancySelect selected_prefix", () => {
  const text = (props: Record<string, unknown>) =>
    label_for({ selected: "fetch", ...props }).replace(/\s+/g, " ")

  it("goes before the selected option, and isn't there by default", () => {
    expect(text({})).toBe("Fetch")
    expect(text({ selected_prefix: "Tool:" })).toBe("Tool: Fetch")
  })
})

/** Opens the list of the only select, and waits until it's placed. */
async function open_list(): Promise<HTMLElement> {
  await fireEvent.click(screen.getByRole("listbox"))
  const list = screen.getAllByRole("option")[0].closest<HTMLElement>(".fixed")!
  await waitFor(() => expect(list.style.left).not.toBe(""))
  return list
}

describe("FancySelect focus and Escape", () => {
  it("takes focus with focus()", () => {
    cleanup()
    const { component } = render(FancySelect, {
      props: { options, selected: null },
    })
    component.focus()
    expect(document.activeElement).toBe(screen.getByRole("listbox"))
  })

  it("takes Escape to close its list, and leaves it alone when closed", async () => {
    cleanup()
    render(FancySelect, { props: { options, selected: null } })
    // False when the default action, closing a dialog, was prevented.
    const press_escape = () =>
      fireEvent.keyDown(screen.getByRole("listbox"), { key: "Escape" })

    await open_list()
    expect(await press_escape()).toBe(false)
    expect(screen.queryAllByRole("option")).toHaveLength(0)
    expect(await press_escape()).toBe(true)
  })
})

describe("FancySelect list position", () => {
  const LIST_WIDTH = 320

  beforeEach(() => {
    cleanup()
    vi.stubGlobal("innerWidth", 1000)
    // jsdom has none. It's only used for a select with a size.
    vi.stubGlobal(
      "IntersectionObserver",
      vi.fn(() => ({ observe() {}, disconnect() {} })),
    )
  })

  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  /** Where the open list starts, for a select at `x` in a 1000px window. */
  async function list_left(x: number, width: number): Promise<number> {
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(
      function (this: Element) {
        return this.getAttribute("role") === "listbox"
          ? rect(x, width)
          : rect(0, LIST_WIDTH)
      },
    )
    render(FancySelect, { props: { options, selected: null } })
    return parseFloat((await open_list()).style.left)
  }

  function rect(x: number, width: number): DOMRect {
    const y = 100
    const height = 32
    const edges = { left: x, top: y, right: x + width, bottom: y + height }
    return { x, y, width, height, ...edges, toJSON: () => edges }
  }

  it("starts where the select does", async () => {
    expect(await list_left(100, 192)).toBe(100)
  })

  it("ends where the select does when it doesn't fit on the right", async () => {
    expect(await list_left(780, 192)).toBe(780 + 192 - LIST_WIDTH)
  })

  it("starts where the select does when neither side has room", async () => {
    vi.stubGlobal("innerWidth", 400)
    expect(await list_left(120, 192)).toBe(120)
  })
})
