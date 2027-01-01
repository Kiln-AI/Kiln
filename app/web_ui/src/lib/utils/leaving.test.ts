// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/svelte"
import { writable } from "svelte/store"
import { afterEach, describe, expect, it, vi } from "vitest"

const navigating = writable<object | null>(null)
vi.mock("$app/stores", () => ({ navigating }))

const Page = (await import("./__tests__/leaving_wrapper.svelte")).default

/** Opens a page with a link, as SvelteKit does. */
function open() {
  navigating.set({ type: "link" })
  const { component, unmount } = render(Page)
  return { left: component.left, unmount }
}

afterEach(() => {
  cleanup()
  navigating.set(null)
})

describe("track_leaving", () => {
  it("doesn't take the navigation that opens the page for one that leaves it", () => {
    const { left } = open()
    expect(left()).toBe(false)
    navigating.set(null)
    expect(left()).toBe(false)
  })

  it("is true from the click on a link, while the next page still loads", () => {
    const { left, unmount } = open()
    navigating.set(null)
    navigating.set({ type: "link" })
    expect(left()).toBe(true)
    unmount()
    navigating.set(null)
    expect(left()).toBe(true)
  })

  it("is false again when the page stays after all", () => {
    const { left } = open()
    navigating.set(null)
    navigating.set({ type: "link" })
    navigating.set(null)
    expect(left()).toBe(false)
  })
})
