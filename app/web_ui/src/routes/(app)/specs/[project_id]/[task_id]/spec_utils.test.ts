import { describe, it, expect, vi, beforeEach } from "vitest"

const { mock_patch, mock_post } = vi.hoisted(() => ({
  mock_patch: vi.fn(),
  mock_post: vi.fn(),
}))
vi.mock("$lib/api_client", () => ({
  client: { PATCH: mock_patch, POST: mock_post },
}))
vi.mock("posthog-js", () => ({ default: { capture: vi.fn() } }))

import { editEvalTags, updateEvalTags } from "./spec_utils"

const server_error = { message: "Eval not found" }

beforeEach(() => {
  mock_patch.mockReset()
  mock_post.mockReset()
})

describe("updateEvalTags", () => {
  it.each([{ tags: ["core", "daily"] }, { tags: [] }])(
    "saves $tags on the eval and returns it",
    async ({ tags }) => {
      const updated = { id: "e1", tags }
      mock_patch.mockResolvedValue({ data: updated, error: undefined })

      expect(await updateEvalTags("p1", "t1", "e1", tags)).toBe(updated)
      expect(mock_patch.mock.calls).toEqual([
        [
          "/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}",
          {
            params: {
              path: { project_id: "p1", task_id: "t1", eval_id: "e1" },
            },
            body: { tags },
          },
        ],
      ])
    },
  )

  it("throws the server's error", async () => {
    mock_patch.mockResolvedValue({ data: undefined, error: server_error })

    await expect(updateEvalTags("p1", "t1", "e1", [])).rejects.toBe(
      server_error,
    )
  })
})

describe("editEvalTags", () => {
  const changes = { add_tags: ["core"], remove_tags: ["old"] }

  it("edits all the evals in one request", async () => {
    mock_post.mockResolvedValue({ data: { success: true }, error: undefined })

    await editEvalTags("p1", "t1", ["e1", "e2"], changes)

    expect(mock_post.mock.calls).toEqual([
      [
        "/api/projects/{project_id}/tasks/{task_id}/evals/edit_tags",
        {
          params: { path: { project_id: "p1", task_id: "t1" } },
          body: { eval_ids: ["e1", "e2"], ...changes },
        },
      ],
    ])
  })

  it("throws the server's error", async () => {
    mock_post.mockResolvedValue({ data: undefined, error: server_error })

    await expect(editEvalTags("p1", "t1", ["e1"], changes)).rejects.toBe(
      server_error,
    )
  })
})
