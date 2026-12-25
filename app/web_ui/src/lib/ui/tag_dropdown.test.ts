// @vitest-environment jsdom
import { describe, it, expect, afterEach, vi } from "vitest"
import { render, cleanup, fireEvent, screen } from "@testing-library/svelte"
import { tag_store_by_task_id } from "$lib/stores/tag_store"
import { eval_tag_store_by_task_id } from "$lib/stores/eval_tag_store"

vi.mock("$lib/stores/tag_store", async (importOriginal) => ({
  ...(await importOriginal<typeof import("$lib/stores/tag_store")>()),
  load_tags: vi.fn(),
}))
vi.mock("$lib/stores/eval_tag_store", async (importOriginal) => ({
  ...(await importOriginal<typeof import("$lib/stores/eval_tag_store")>()),
  load_eval_tags: vi.fn(),
}))

import TagDropdown from "./tag_dropdown.svelte"

function suggestions(container: HTMLElement): string[] {
  return Array.from(container.querySelectorAll("datalist option")).map(
    (option) => option.getAttribute("value") ?? "",
  )
}

afterEach(() => {
  cleanup()
  tag_store_by_task_id.set({})
  eval_tag_store_by_task_id.set({})
})

function eval_suggestions(): string[] {
  const { container } = render(TagDropdown, {
    project_id: "p1",
    task_id: "t1",
    example_tag_set: "eval",
  })
  return suggestions(container)
}

describe("TagDropdown eval suggestions", () => {
  it("suggests the task's eval tags, most used first, without task run tags", () => {
    tag_store_by_task_id.set({ t1: { manual_run: 9 } })
    eval_tag_store_by_task_id.set({ t1: { billing: 1, v3: 4 } })

    expect(eval_suggestions()).toEqual(["v3", "billing"])
  })

  it("suggests task run tags for task runs", () => {
    tag_store_by_task_id.set({ t1: { manual_run: 9 } })
    eval_tag_store_by_task_id.set({ t1: { v3: 4 } })

    const { container } = render(TagDropdown, {
      project_id: "p1",
      task_id: "t1",
      example_tag_set: "task_run",
    })

    expect(suggestions(container)[0]).toBe("manual_run")
    expect(suggestions(container)).not.toContain("v3")
  })

  it("suggests starter tags when the task has no eval tags", () => {
    eval_tag_store_by_task_id.set({ t1: {}, t2: { v3: 4 } })

    expect(eval_suggestions()).toEqual([
      "core",
      "pre_release",
      "daily",
      "sanity",
    ])
  })

  it("keeps the starter tags after one is picked, as it isn't saved yet", async () => {
    eval_tag_store_by_task_id.set({ t1: {} })
    const on_select = vi.fn()
    const { container } = render(TagDropdown, {
      project_id: "p1",
      task_id: "t1",
      example_tag_set: "eval",
      on_select,
    })

    const input = screen.getByPlaceholderText("Add a tag")
    await fireEvent.input(input, { target: { value: "core" } })
    await fireEvent.keyUp(input, { key: "Enter" })

    expect(on_select.mock.calls).toEqual([["core"]])
    expect(suggestions(container)).toEqual([
      "core",
      "pre_release",
      "daily",
      "sanity",
    ])
    // The next picker to open suggests them too.
    cleanup()
    expect(eval_suggestions()).toContain("daily")
  })

  it("suggests nothing while the task's eval tags haven't loaded", () => {
    eval_tag_store_by_task_id.set({ t2: {} })

    expect(eval_suggestions()).toEqual([])
  })
})

describe("TagDropdown disabled", () => {
  it("takes no input while disabled", () => {
    eval_tag_store_by_task_id.set({ t1: {} })
    const { container } = render(TagDropdown, {
      project_id: "p1",
      task_id: "t1",
      example_tag_set: "eval",
      tag: "core",
      disabled: true,
    })

    expect(container.querySelector("input")?.disabled).toBe(true)
    expect(container.querySelector("button")?.disabled).toBe(true)
  })
})
