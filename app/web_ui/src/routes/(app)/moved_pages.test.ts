import { isRedirect } from "@sveltejs/kit"
import { describe, expect, it } from "vitest"
import { load as load_create_run_config } from "./optimize/[project_id]/[task_id]/run_config/create/+page"
import { load as load_run_config } from "./optimize/[project_id]/[task_id]/run_config/[run_config_id]/+page"
import { load as load_experiment_lineage } from "./optimize/[project_id]/[task_id]/experiment_lineage/+page"
import { load as load_kiln_task_tools } from "./tools/[project_id]/kiln_task_tools/+page"
import { load as load_add_kiln_task_tool } from "./tools/[project_id]/add_tools/kiln_task/+page"
import { load as load_kiln_task_tool } from "./tools/[project_id]/kiln_task/[tool_server_id]/+page"

type MovedPage = {
  old_path: string
  load: (event: never) => unknown
  params: Record<string, string>
  new_path: string
}

const MOVED_PAGES: MovedPage[] = [
  {
    old_path: "/optimize/p1/t1/run_config/create",
    load: load_create_run_config,
    params: { project_id: "p1", task_id: "t1" },
    new_path: "/run_configs/p1/t1/create",
  },
  {
    old_path: "/optimize/p1/t1/run_config/rc_1",
    load: load_run_config,
    params: { project_id: "p1", task_id: "t1", run_config_id: "rc_1" },
    new_path: "/run_configs/p1/t1/rc_1",
  },
  {
    old_path: "/optimize/p1/t1/experiment_lineage",
    load: load_experiment_lineage,
    params: { project_id: "p1", task_id: "t1" },
    new_path: "/optimize/p1/t1/experiment_evolution",
  },
  {
    old_path: "/tools/p1/kiln_task_tools",
    load: load_kiln_task_tools,
    params: { project_id: "p1" },
    new_path: "/sub_agents/p1",
  },
  {
    old_path: "/tools/p1/add_tools/kiln_task",
    load: load_add_kiln_task_tool,
    params: { project_id: "p1" },
    new_path: "/sub_agents/p1/add",
  },
  {
    old_path: "/tools/p1/kiln_task/ts_1",
    load: load_kiln_task_tool,
    params: { project_id: "p1", tool_server_id: "ts_1" },
    new_path: "/sub_agents/p1/ts_1",
  },
  // The router decodes the params, so the new path has to encode them again.
  {
    old_path: "/tools/p1/kiln_task/a%2Fb%3F",
    load: load_kiln_task_tool,
    params: { project_id: "p1", tool_server_id: "a/b?" },
    new_path: "/sub_agents/p1/a%2Fb%3F",
  },
]

function redirect_of({ load, params }: MovedPage, href: string) {
  try {
    load({ params, url: new URL(href, "http://localhost") } as never)
  } catch (thrown) {
    if (isRedirect(thrown)) {
      return { status: thrown.status, location: thrown.location }
    }
    throw thrown
  }
  throw new Error(`${href} didn't redirect`)
}

describe("the old paths of moved pages", () => {
  it.each(MOVED_PAGES)("redirects $old_path to $new_path", (moved_page) => {
    expect(redirect_of(moved_page, moved_page.old_path)).toEqual({
      status: 308,
      location: moved_page.new_path,
    })
  })

  it.each(MOVED_PAGES)("keeps the query string of $old_path", (moved_page) => {
    const query = "?selected=rc%201&name=a%26b"
    expect(redirect_of(moved_page, moved_page.old_path + query)).toEqual({
      status: 308,
      location: moved_page.new_path + query,
    })
  })
})
