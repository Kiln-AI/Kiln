// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest"
import { render, cleanup, fireEvent, screen } from "@testing-library/svelte"
import { get } from "svelte/store"
import { tick } from "svelte"

const { mock_patch } = vi.hoisted(() => ({ mock_patch: vi.fn() }))
vi.mock("$lib/api_client", () => ({
  client: { PATCH: mock_patch, GET: vi.fn() },
}))
vi.mock("posthog-js", () => ({ default: { capture: vi.fn() } }))

import { eval_tag_store_by_task_id } from "$lib/stores/eval_tag_store"
import EditableEvalTags from "./editable_eval_tags.svelte"

const on_update = vi.fn()

function render_tags(eval_id: string | null = "e1") {
  render(EditableEvalTags, {
    project_id: "p1",
    task_id: "t1",
    eval_id,
    tags: ["core", "tone"],
    onUpdate: on_update,
  })
}

async function remove_first_tag() {
  await fireEvent.click(screen.getAllByText("✕")[0])
  await tick()
}

beforeEach(() => {
  mock_patch.mockReset()
  on_update.mockReset()
  eval_tag_store_by_task_id.set({ t1: { core: 1, tone: 1 } })
})
afterEach(cleanup)

describe("EditableEvalTags", () => {
  it("saves the new list on the eval and hands back the updated eval", async () => {
    const updated = { id: "e1", tags: ["tone"] }
    mock_patch.mockResolvedValue({ data: updated })
    render_tags()
    expect(screen.getByText("Eval Tags")).toBeTruthy()

    await remove_first_tag()

    const [path, options] = mock_patch.mock.calls[0]
    expect(path).toBe(
      "/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}",
    )
    expect(options.body).toEqual({ tags: ["tone"] })
    expect(on_update.mock.calls).toEqual([[updated]])
    // The next picker to open counts the task's tags again.
    expect(get(eval_tag_store_by_task_id)).toEqual({})
  })

  it("shows the error and keeps the tags when saving fails", async () => {
    mock_patch.mockResolvedValue({ error: { message: "Disk is full" } })
    render_tags()

    await remove_first_tag()

    expect(screen.getByText(/Disk is full/)).toBeTruthy()
    expect(screen.getByText("core")).toBeTruthy()
    expect(on_update).not.toHaveBeenCalled()
  })

  it("clears the error once a save works", async () => {
    mock_patch.mockResolvedValueOnce({ error: { message: "Disk is full" } })
    mock_patch.mockResolvedValueOnce({ data: { id: "e1", tags: ["tone"] } })
    render_tags()

    await remove_first_tag()
    await remove_first_tag()

    expect(screen.queryByText(/Disk is full/)).toBeNull()
  })

  it("takes no other edit until the first one is saved", async () => {
    let finish_save: (response: unknown) => void = () => {}
    mock_patch.mockReturnValueOnce(
      new Promise((resolve) => (finish_save = resolve)),
    )
    render_tags()
    // Open, so the picker's input is there as well as its buttons.
    await fireEvent.click(screen.getByText("＋"))
    const input = screen.getByPlaceholderText("Add a tag") as HTMLInputElement
    const remove_buttons = () =>
      ["core", "tone"].map(
        (tag) =>
          screen.getByText(tag).parentElement?.querySelector("button")
            ?.disabled,
      )
    expect(input.disabled).toBe(false)
    expect(remove_buttons()).toEqual([false, false])

    await remove_first_tag()

    expect(input.disabled).toBe(true)
    expect(remove_buttons()).toEqual([true, true])

    finish_save({ error: { message: "Disk is full" } })
    await screen.findByText(/Disk is full/)

    expect(input.disabled).toBe(false)
    expect(remove_buttons()).toEqual([false, false])
  })

  it("is read only without an eval", () => {
    render_tags(null)

    expect(screen.getByText("core")).toBeTruthy()
    const buttons = screen.getAllByRole("button") as HTMLButtonElement[]
    expect(buttons.map((button) => button.disabled)).toEqual([true, true, true])
  })
})
