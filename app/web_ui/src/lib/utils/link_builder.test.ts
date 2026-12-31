import { describe, it, expect } from "vitest"
import {
  add_sub_agent_link,
  compare_run_configs_link,
  CREATE_RUN_CONFIG_HASH,
  create_run_config_dialog_link,
  create_run_config_link,
  eval_judges_link,
  experiment_lineage_link,
  prompt_link,
  run_config_link,
  run_configs_breadcrumb,
  run_configs_link,
  sub_agent_link,
  sub_agents_link,
  tool_link,
  tool_set_type_label,
} from "./link_builder"

describe("eval_judges_link", () => {
  it.each([
    [
      "the judges of an eval",
      "spec_1",
      null,
      "/specs/p1/t1/spec_1/eval_1/eval_configs",
    ],
    [
      "one without a spec",
      null,
      "toxicity",
      "/specs/p1/t1/legacy/eval_1/eval_configs",
    ],
    [
      "a RAG eval",
      "spec_1",
      "rag",
      "/specs/p1/t1/spec_1/eval_1/compare_run_configs",
    ],
    [
      "a RAG eval without a spec",
      null,
      "rag",
      "/specs/p1/t1/legacy/eval_1/compare_run_configs",
    ],
  ] as const)("opens %s", (_, spec_id, template, link) => {
    expect(
      eval_judges_link("p1", "t1", { eval_id: "eval_1", spec_id, template }),
    ).toBe(link)
  })
})

describe("prompt_link", () => {
  const mockProjectId = "test-project"
  const mockTaskId = "test-task"

  describe("parameter validation", () => {
    it("returns undefined when project_id is missing", () => {
      const result = prompt_link("", mockTaskId, "123456")
      expect(result).toBeUndefined()
    })

    it("returns undefined when task_id is missing", () => {
      const result = prompt_link(mockProjectId, "", "123456")
      expect(result).toBeUndefined()
    })

    it("returns undefined when prompt_id is missing", () => {
      const result = prompt_link(mockProjectId, mockTaskId, "")
      expect(result).toBeUndefined()
    })

    it("returns undefined when all parameters are missing", () => {
      const result = prompt_link("", "", "")
      expect(result).toBeUndefined()
    })
  })

  describe("fine-tuned prompts", () => {
    it("handles fine-tuned prompt with simple ID", () => {
      const promptId = "fine_tune_prompt::123456"
      const result = prompt_link(mockProjectId, mockTaskId, promptId)

      expect(result).toBe(
        `/fine_tune/${mockProjectId}/${mockTaskId}/fine_tune/123456`,
      )
    })

    it("handles fine-tuned prompt with complex ID containing double colons", () => {
      const promptId = "fine_tune_prompt::789123::456789::987654"
      const result = prompt_link(mockProjectId, mockTaskId, promptId)

      // Should extract the last part after the final "::"
      expect(result).toBe(
        `/fine_tune/${mockProjectId}/${mockTaskId}/fine_tune/987654`,
      )
    })

    it("handles fine-tuned prompt with no additional parts", () => {
      const promptId = "fine_tune_prompt::"
      const result = prompt_link(mockProjectId, mockTaskId, promptId)

      expect(result).toBe(
        `/fine_tune/${mockProjectId}/${mockTaskId}/fine_tune/`,
      )
    })

    it("handles fine-tuned prompt with multiple numeric IDs", () => {
      const promptId =
        "fine_tune_prompt::306673458440::629828465317::310597603461"
      const result = prompt_link(mockProjectId, mockTaskId, promptId)

      // Should extract the last numeric ID
      expect(result).toBe(
        `/fine_tune/${mockProjectId}/${mockTaskId}/fine_tune/310597603461`,
      )
    })

    it("URL encodes fine-tuned prompt IDs with special characters", () => {
      const promptId = "fine_tune_prompt::123456789"
      const result = prompt_link(mockProjectId, mockTaskId, promptId)

      expect(result).toBe(
        `/fine_tune/${mockProjectId}/${mockTaskId}/fine_tune/123456789`,
      )
    })
  })

  describe("saved prompts (ID style)", () => {
    it("links to saved prompts for prompts with double colons", () => {
      const promptId = "111222::333444::555666"
      const result = prompt_link(mockProjectId, mockTaskId, promptId)

      expect(result).toBe(
        `/prompts/${mockProjectId}/${mockTaskId}/saved/111222%3A%3A333444%3A%3A555666`,
      )
    })

    it("handles saved prompts with single double colon", () => {
      const promptId = "777888::999000"
      const result = prompt_link(mockProjectId, mockTaskId, promptId)

      expect(result).toBe(
        `/prompts/${mockProjectId}/${mockTaskId}/saved/777888%3A%3A999000`,
      )
    })

    it("URL encodes saved prompt IDs with special characters", () => {
      const promptId = "123456::789012"
      const result = prompt_link(mockProjectId, mockTaskId, promptId)

      expect(result).toBe(
        `/prompts/${mockProjectId}/${mockTaskId}/saved/123456%3A%3A789012`,
      )
    })
  })

  describe("edge cases", () => {
    it("handles project and task IDs that need URL encoding", () => {
      const projectWithSpaces = "project with spaces"
      const taskWithSymbols = "task&symbols"
      const promptId = "777888::999000"

      const result = prompt_link(projectWithSpaces, taskWithSymbols, promptId)

      expect(result).toBe(
        `/prompts/project with spaces/task&symbols/saved/777888%3A%3A999000`,
      )
    })
  })
})

describe("tool_link", () => {
  const project = "proj1"

  it("returns null for empty inputs", () => {
    expect(tool_link("", "some_id")).toBeNull()
    expect(tool_link(project, "")).toBeNull()
  })

  it("links code tools to their detail page", () => {
    expect(tool_link(project, "kiln_tool::code::abc123")).toBe(
      "/tools/proj1/code_tools/abc123",
    )
  })

  it("links mcp remote tools to their server page", () => {
    expect(tool_link(project, "mcp::remote::srv1")).toBe(
      "/tools/proj1/tool_servers/srv1",
    )
  })

  it("links mcp local tools to their server page", () => {
    expect(tool_link(project, "mcp::local::srv2")).toBe(
      "/tools/proj1/tool_servers/srv2",
    )
  })

  it("links kiln_task tools to their sub-agent page", () => {
    expect(tool_link(project, "kiln_task::server1")).toBe(
      "/sub_agents/proj1/server1",
    )
  })

  it("links skill tools", () => {
    expect(tool_link(project, "kiln_tool::skill::s1")).toBe("/skills/proj1/s1")
  })

  it("links rag tools", () => {
    expect(tool_link(project, "kiln_tool::rag::r1")).toBe(
      "/docs/rag_configs/proj1/r1/rag_config",
    )
  })

  it("falls back to tools index for unknown kiln_tool prefixes", () => {
    expect(tool_link(project, "kiln_tool::other::x")).toBe("/tools/proj1")
  })

  it("returns null for unrecognized prefixes", () => {
    expect(tool_link(project, "unknown::thing")).toBeNull()
  })
})

describe("tool_set_type_label", () => {
  it("returns friendly labels for known types", () => {
    expect(tool_set_type_label("code")).toBe("Code Tool")
    expect(tool_set_type_label("mcp")).toBe("MCP")
    expect(tool_set_type_label("openenv")).toBe("OpenEnv")
    expect(tool_set_type_label("search")).toBe("Search")
    expect(tool_set_type_label("kiln_task")).toBe("Kiln Task")
    expect(tool_set_type_label("demo")).toBe("Demo")
    expect(tool_set_type_label("skill")).toBe("Skill")
    expect(tool_set_type_label("builtin")).toBe("Built-in")
    expect(tool_set_type_label("sandbox_code")).toBe("Sandbox Code")
  })

  it("throws for an invalid type via assertNever", () => {
    expect(() =>
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      tool_set_type_label("invalid_type" as any),
    ).toThrow("Unexpected value")
  })
})

describe("experiment_lineage_link", () => {
  it("links to the page without a selection", () => {
    expect(experiment_lineage_link("p1", "t1")).toBe(
      "/optimize/p1/t1/experiment_evolution",
    )
    expect(experiment_lineage_link("p1", "t1", null)).toBe(
      "/optimize/p1/t1/experiment_evolution",
    )
    expect(experiment_lineage_link("p1", "t1", "")).toBe(
      "/optimize/p1/t1/experiment_evolution",
    )
  })

  it("adds the selected run config", () => {
    expect(experiment_lineage_link("p1", "t1", "rc_42")).toBe(
      "/optimize/p1/t1/experiment_evolution?selected=rc_42",
    )
  })

  it("encodes the selected id", () => {
    const link = experiment_lineage_link("p1", "t1", "a&b c")
    const url = new URL(link, "http://localhost")
    expect(url.searchParams.get("selected")).toBe("a&b c")
  })
})

// A run config or tool server ID can hold any character that a file name can.
const ODD_ID = "a/b%2F c::d"
const ENCODED_ODD_ID = "a%2Fb%252F%20c%3A%3Ad"

describe("run config links", () => {
  it("links to the list", () => {
    expect(run_configs_link("p1", "t1")).toBe("/run_configs/p1/t1")
  })

  it("links to one run config", () => {
    expect(run_config_link("p1", "t1", "rc_1")).toBe("/run_configs/p1/t1/rc_1")
  })

  it("links to the dialog that creates one, on the list's page", () => {
    expect(create_run_config_dialog_link("p1", "t1")).toBe(
      `/run_configs/p1/t1${CREATE_RUN_CONFIG_HASH}`,
    )
  })

  it("links to the create page, with the parameters that have a value", () => {
    expect(create_run_config_link("p1", "t1")).toBe("/run_configs/p1/t1/create")
    expect(
      create_run_config_link("p1", "t1", { model: undefined, prompt_id: "" }),
    ).toBe("/run_configs/p1/t1/create")
    const link = create_run_config_link("p1", "t1", {
      model: "openrouter/gpt_5_nano",
      prompt_id: "id::1&2",
      skill_id: "kiln_tool::skill::3",
    })
    const url = new URL(link, "http://localhost")
    expect(url.pathname).toBe("/run_configs/p1/t1/create")
    expect(Object.fromEntries(url.searchParams)).toEqual({
      model: "openrouter/gpt_5_nano",
      prompt_id: "id::1&2",
      skill_id: "kiln_tool::skill::3",
    })
  })

  it("encodes every ID", () => {
    expect(run_configs_link(ODD_ID, ODD_ID)).toBe(
      `/run_configs/${ENCODED_ODD_ID}/${ENCODED_ODD_ID}`,
    )
    expect(run_config_link(ODD_ID, ODD_ID, ODD_ID)).toBe(
      `/run_configs/${ENCODED_ODD_ID}/${ENCODED_ODD_ID}/${ENCODED_ODD_ID}`,
    )
    expect(create_run_config_link(ODD_ID, ODD_ID)).toBe(
      `/run_configs/${ENCODED_ODD_ID}/${ENCODED_ODD_ID}/create`,
    )
    expect(experiment_lineage_link(ODD_ID, ODD_ID)).toBe(
      `/optimize/${ENCODED_ODD_ID}/${ENCODED_ODD_ID}/experiment_evolution`,
    )
  })

  it("makes the breadcrumb of the pages under Run Configs", () => {
    expect(run_configs_breadcrumb("p1", "t1")).toEqual({
      label: "Run Configs",
      href: "/run_configs/p1/t1",
    })
    expect(run_configs_breadcrumb("p1", null).href).toBe("/run_configs/p1/null")
  })
})

describe("sub-agent links", () => {
  it("links to the list and to one sub-agent", () => {
    expect(sub_agents_link("p1")).toBe("/sub_agents/p1")
    expect(sub_agent_link("p1", "ts_1")).toBe("/sub_agents/p1/ts_1")
  })

  it("links to the add page, with the parameters that have a value", () => {
    expect(add_sub_agent_link("p1")).toBe("/sub_agents/p1/add")
    expect(add_sub_agent_link("p1", { name: "", task_id: undefined })).toBe(
      "/sub_agents/p1/add",
    )
    const params = {
      name: "refund_checker",
      description: "Checks refunds & says why.",
      task_id: "t1",
      run_config_id: "rc_1",
    }
    const url = new URL(add_sub_agent_link("p1", params), "http://localhost")
    expect(url.pathname).toBe("/sub_agents/p1/add")
    expect(Object.fromEntries(url.searchParams)).toEqual(params)
  })

  it("encodes every ID", () => {
    expect(sub_agents_link(ODD_ID)).toBe(`/sub_agents/${ENCODED_ODD_ID}`)
    expect(sub_agent_link(ODD_ID, ODD_ID)).toBe(
      `/sub_agents/${ENCODED_ODD_ID}/${ENCODED_ODD_ID}`,
    )
    expect(add_sub_agent_link(ODD_ID)).toBe(`/sub_agents/${ENCODED_ODD_ID}/add`)
  })
})

describe("compare_run_configs_link", () => {
  it("opens Compare without a selection when there are no run configs", () => {
    expect(compare_run_configs_link("p1", "t1", [])).toBe(
      "/specs/p1/t1/compare?from=run_configs",
    )
  })

  it("fills both columns", () => {
    expect(compare_run_configs_link("p1", "t1", ["rc_a", "rc_b"])).toBe(
      "/specs/p1/t1/compare?from=run_configs&columns=2&models=rc_a%2Crc_b",
    )
  })

  it("leaves a null column empty", () => {
    const link = compare_run_configs_link("p1", "t1", ["rc_a", null])
    const url = new URL(link, "http://localhost")
    expect(url.pathname).toBe("/specs/p1/t1/compare")
    expect(url.searchParams.get("from")).toBe("run_configs")
    expect(url.searchParams.get("columns")).toBe("2")
    expect(url.searchParams.get("models")).toBe("rc_a,")
  })

  it("round trips the ids the way the Compare page reads them", () => {
    const link = compare_run_configs_link("p1", "t1", [null, "rc_b", "rc_c"])
    const models = new URL(link, "http://localhost").searchParams.get("models")
    expect(models?.split(",").map((id) => (id === "" ? null : id))).toEqual([
      null,
      "rc_b",
      "rc_c",
    ])
    expect(new URL(link, "http://localhost").searchParams.get("columns")).toBe(
      "3",
    )
  })
})
