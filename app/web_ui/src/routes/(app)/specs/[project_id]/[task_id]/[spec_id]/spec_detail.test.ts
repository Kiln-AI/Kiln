// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, waitFor } from "@testing-library/svelte"

const { responses, mock_patch } = vi.hoisted(() => ({
  /** By the last part of the endpoint's path. */
  responses: {} as Record<string, unknown>,
  mock_patch: vi.fn(),
}))

vi.mock("$app/stores", async () => {
  const { readable } = await import("svelte/store")
  return {
    page: readable({
      params: { project_id: "p1", task_id: "t1", spec_id: "s1" },
      url: new URL("http://localhost/specs/p1/t1/s1"),
    }),
  }
})
vi.mock("$app/navigation", () => ({ goto: vi.fn(), beforeNavigate: vi.fn() }))
vi.mock("$lib/api_client", () => ({
  base_url: "http://localhost:8757",
  client: {
    GET: async (path: string) => ({
      data: responses[path.split("/").at(-1) ?? ""] ?? null,
    }),
    PATCH: mock_patch,
  },
}))
vi.mock("$lib/api/default_run_config_scores", () => ({
  load_default_run_config_scores: vi.fn().mockResolvedValue(null),
}))
vi.mock("$lib/agent", () => ({ agentInfo: { set: vi.fn() } }))
vi.mock("../../../../app_page.svelte", async () => ({
  default: (await import("./[eval_id]/__tests__/app_page_stub.svelte")).default,
}))
vi.mock("$lib/ui/edit_dialog.svelte", async () => ({
  default: (await import("./[eval_id]/__tests__/edit_dialog_stub.svelte"))
    .default,
}))
vi.mock(
  "$lib/ui/run_config_component/create_new_run_config_dialog.svelte",
  async () => ({
    default: (await import("./[eval_id]/__tests__/edit_dialog_stub.svelte"))
      .default,
  }),
)

const SpecDetailPage = (await import("./+page.svelte")).default

const correct = {
  name: "Correct",
  type: "pass_fail",
  direction: "higher_is_better",
}

function eval_with(output_scores: Record<string, unknown>[]) {
  return {
    id: "e1",
    name: "Reply quality",
    priority: 1,
    status: "active",
    current_config_id: null,
    output_scores,
  }
}

function render_page(evaluator: Record<string, unknown> | null) {
  responses["{spec_id}"] = {
    id: "s1",
    name: "Reply quality",
    priority: 1,
    status: "active",
    tags: [],
    eval_id: evaluator ? "e1" : null,
    properties: { spec_type: "desired_behaviour" },
  }
  responses["{eval_id}"] = evaluator
  responses["{task_id}"] = { id: "t1", name: "Support" }
  responses["run_configs"] = []
  responses["progress"] = { dataset_size: 8, current_eval_method: null }
  return render(SpecDetailPage)
}

afterEach(() => {
  cleanup()
  mock_patch.mockReset()
})

describe("the target on the eval details page", () => {
  it("is edited in the dialog, and the new one shows", async () => {
    HTMLDialogElement.prototype.showModal = vi.fn()
    HTMLDialogElement.prototype.close = vi.fn()
    mock_patch.mockResolvedValue({
      data: eval_with([
        { ...correct, target: { type: "min_pass_rate", value: 0.8 } },
      ]),
    })
    const view = render_page(eval_with([correct]))

    await waitFor(() => expect(view.getByText("Target")).toBeTruthy())
    await fireEvent.click(view.getByText("Edit", { selector: "button.link" }))
    await fireEvent.click(view.getByText("Usually 80%"))
    expect(
      view.getByText("At least 7 of the 8 test-set cases must pass."),
    ).toBeTruthy()
    await fireEvent.click(view.getByText("Save"))

    await waitFor(() =>
      expect(view.getByText("Minimum pass rate 80%")).toBeTruthy(),
    )
    expect(mock_patch.mock.calls[0][1].body).toEqual({
      output_score_targets: {
        correct: { type: "min_pass_rate", value: 0.8 },
      },
    })
  })

  it("isn't there until the spec has an eval", async () => {
    const view = render_page(null)
    await waitFor(() => expect(view.getByText("Eval Status")).toBeTruthy())
    expect(view.queryByText("Target")).toBeNull()
  })
})
