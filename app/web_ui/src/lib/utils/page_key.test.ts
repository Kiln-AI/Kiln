import { describe, expect, it } from "vitest"
import type { RouteId } from "$app/types"
import { page_key } from "./page_key"

function key(id: RouteId, params: Record<string, string>, search = "") {
  const url = new URL(`http://localhost/page${search}`)
  return page_key({ route: { id }, params, url })
}

const EDIT_TASK: RouteId = "/(app)/settings/edit_task/[project_id]/[task_id]"
const FROM_TOOL: RouteId = "/(app)/tools/[project_id]/create_task_from_tool"
const DATASET: RouteId = "/(app)/dataset/[project_id]/[task_id]"
const JUDGE: RouteId =
  "/(app)/specs/[project_id]/[task_id]/[spec_id]/[eval_id]/create_eval_config/[eval_config_type]"

describe("page_key", () => {
  it("changes when a link leads to another project or task", () => {
    const first = key(EDIT_TASK, { project_id: "p1", task_id: "t1" })
    expect(first).not.toBe("")
    expect(key(EDIT_TASK, { project_id: "p1", task_id: "t2" })).not.toBe(first)
    expect(key(EDIT_TASK, { project_id: "p2", task_id: "t1" })).not.toBe(first)
  })

  it("doesn't change with what the page itself keeps in the address", () => {
    const ids = { project_id: "p1", task_id: "t1" }
    expect(key(EDIT_TASK, ids, "?filter=a")).toBe(key(EDIT_TASK, ids))

    const judge = { ...ids, spec_id: "s1", eval_id: "e1" }
    expect(key(JUDGE, { ...judge, eval_config_type: "g_eval" })).toBe(
      key(JUDGE, { ...judge, eval_config_type: "llm_judge" }),
    )
  })

  it("changes with a search parameter that says what the page read", () => {
    const ids = { project_id: "p1" }
    const first = key(FROM_TOOL, ids, "?tool_id=a")
    expect(key(FROM_TOOL, ids, "?tool_id=a&from=list")).toBe(first)
    expect(key(FROM_TOOL, ids, "?tool_id=b")).not.toBe(first)
  })

  it("is empty for a page that follows its address by itself", () => {
    expect(key(DATASET, { project_id: "p1", task_id: "t1" })).toBe("")
    expect(
      page_key({
        route: { id: null },
        params: {},
        url: new URL("http://localhost/"),
      }),
    ).toBe("")
  })
})
