// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest"
import { render, cleanup, fireEvent, screen } from "@testing-library/svelte"
import { tick } from "svelte"
import { readable } from "svelte/store"

const { mock_get, mock_patch } = vi.hoisted(() => ({
  mock_get: vi.fn(),
  mock_patch: vi.fn(),
}))
vi.mock("$lib/api_client", () => ({
  client: { GET: mock_get, PATCH: mock_patch },
}))
vi.mock("$app/stores", () => ({
  page: readable({
    params: { project_id: "p1", task_id: "t1", spec_id: "s1" },
    url: new URL("http://localhost/specs/p1/t1/s1"),
  }),
}))
vi.mock("$app/navigation", () => ({
  goto: vi.fn(),
  beforeNavigate: vi.fn(),
}))
vi.mock("posthog-js", () => ({ default: { capture: vi.fn() } }))
vi.mock("../../../../app_page.svelte", async () => ({
  default: (await import("../__tests__/app_page_stub.svelte")).default,
}))
vi.mock(
  "$lib/ui/run_config_component/create_new_run_config_dialog.svelte",
  async () => ({
    default: (await import("../__tests__/app_page_stub.svelte")).default,
  }),
)

const SpecPage = (await import("./+page.svelte")).default

const spec = {
  id: "s1",
  name: "Polite tone",
  properties: {
    spec_type: "desired_behaviour",
    desired_behaviour_description: "Is polite.",
  },
  priority: 1,
  status: "active",
  tags: ["from_spec"],
  eval_id: "e1",
}
const evaluator = {
  id: "e1",
  name: "Polite tone",
  priority: 1,
  status: "active",
  tags: ["core", "tone"],
  output_scores: [],
  splits: {},
}

function answer_with(spec: Record<string, unknown>) {
  mock_get.mockImplementation(async (path: string) => {
    if (path.endsWith("/specs/{spec_id}")) return { data: spec }
    if (path.endsWith("/evals/{eval_id}")) return { data: evaluator }
    if (path.endsWith("/progress"))
      return { data: { dataset_size: 4, current_eval_method: null } }
    if (path.endsWith("/run_configs")) return { data: [] }
    return { data: {} }
  })
}

async function render_page() {
  render(SpecPage)
  for (let i = 0; i < 5; i++) {
    await new Promise((r) => setTimeout(r, 0))
    await tick()
  }
}

beforeEach(() => {
  mock_get.mockReset()
  mock_patch.mockReset()
})
afterEach(cleanup)

describe("spec details page — eval tags", () => {
  it("shows the eval's tags and saves them on the eval", async () => {
    answer_with(spec)
    mock_patch.mockResolvedValue({ data: { ...evaluator, tags: ["tone"] } })
    await render_page()

    expect(screen.getByText("Eval Tags")).toBeTruthy()
    expect(screen.queryByText("from_spec")).toBeNull()

    await fireEvent.click(
      screen.getByText("core").parentElement!.querySelector("button")!,
    )
    await tick()

    expect(mock_patch).toHaveBeenCalledTimes(1)
    const [path, options] = mock_patch.mock.calls[0]
    expect(path).toBe(
      "/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}",
    )
    expect(options.params.path.eval_id).toBe("e1")
    expect(options.body).toEqual({ tags: ["tone"] })
    expect(screen.queryByText("core")).toBeNull()
    expect(screen.getByText("tone")).toBeTruthy()
  })

  it("shows the spec's tags read only when it has no eval", async () => {
    answer_with({ ...spec, eval_id: null })
    await render_page()

    const remove = screen
      .getByText("from_spec")
      .parentElement!.querySelector("button")!
    expect(remove.disabled).toBe(true)
  })
})
