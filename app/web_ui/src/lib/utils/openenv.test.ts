import { describe, it, expect } from "vitest"
import type { OpenEnvServer, RunConfigProperties } from "$lib/types"
import {
  skipped_items_message,
  skipped_run_configs_message,
  has_incomplete_fitting_results,
  openenv_misfit,
  openenv_misfit_note,
  matching_preset_name,
  RESET_ARGUMENTS_INVALID_JSON,
  RESET_ARGUMENTS_NOT_OBJECT,
  OPENENV_SERVER_URL_ERROR,
  openenv_server_detail_link,
  openenv_server_url_error,
  environment_preset_field_state,
  environment_preset_groups,
  format_reset_arguments,
  openenv_tool_name,
  is_openenv_tool_id,
  keeps_unlisted_openenv_tool,
  openenv_server_id_of_tool,
  parse_reset_arguments,
  reset_kwargs_for,
  run_request_error,
  selected_preset_after_change,
} from "./openenv"

describe("openenv_server_url_error", () => {
  it.each([
    "http://127.0.0.1:8000",
    "https://env.example.com/openenv",
    "  http://localhost:8000  ",
  ])("accepts %s", (url) => {
    expect(openenv_server_url_error(url)).toBeNull()
  })

  it.each([
    "127.0.0.1:8000",
    "ftp://example.com",
    "http://",
    "not a url",
    "http:example.com",
    "http:/host",
  ])("refuses %s", (url) => {
    expect(openenv_server_url_error(url)).toBe(OPENENV_SERVER_URL_ERROR)
  })

  it.each(["", "   ", null, undefined])("requires a value: %s", (url) => {
    expect(openenv_server_url_error(url)).toBe('"Server URL" is required')
  })

  it("gives an example URL on the default Seahaven port", () => {
    expect(OPENENV_SERVER_URL_ERROR).toBe(
      "Enter a full URL starting with http:// or https://, like http://127.0.0.1:8000.",
    )
  })
})

describe("format_reset_arguments", () => {
  it("formats over several lines with a 2-space indent", () => {
    expect(format_reset_arguments({ fixture: "acme", user: { id: 7 } })).toBe(
      '{\n  "fixture": "acme",\n  "user": {\n    "id": 7\n  }\n}',
    )
  })

  it("shows missing arguments as an empty object", () => {
    expect(format_reset_arguments(undefined)).toBe("{}")
    expect(format_reset_arguments(null)).toBe("{}")
    expect(format_reset_arguments({})).toBe("{}")
  })
})

describe("parse_reset_arguments", () => {
  it("parses a JSON object", () => {
    expect(parse_reset_arguments('{"fixture": "acme", "seed": 3}')).toEqual({
      reset_kwargs: { fixture: "acme", seed: 3 },
      error: null,
    })
  })

  it("treats an empty object and blank text as no arguments", () => {
    expect(parse_reset_arguments("{}")).toEqual({
      reset_kwargs: {},
      error: null,
    })
    expect(parse_reset_arguments("  \n ")).toEqual({
      reset_kwargs: {},
      error: null,
    })
  })

  it("rejects invalid JSON", () => {
    expect(parse_reset_arguments('{"fixture": ')).toEqual({
      reset_kwargs: null,
      error: RESET_ARGUMENTS_INVALID_JSON,
    })
  })

  it.each(['["acme", "tech"]', '"acme"', "3", "null", "true"])(
    "rejects JSON that isn't an object: %s",
    (text) => {
      expect(parse_reset_arguments(text)).toEqual({
        reset_kwargs: null,
        error: RESET_ARGUMENTS_NOT_OBJECT,
      })
    },
  )

  it("round-trips formatted arguments", () => {
    const kwargs = { fixture: "beta", role: "tech", flags: [1, 2] }
    expect(parse_reset_arguments(format_reset_arguments(kwargs))).toEqual({
      reset_kwargs: kwargs,
      error: null,
    })
  })
})

const ACME: OpenEnvServer = {
  id: "openenv_1",
  name: "Acme",
  is_archived: false,
  url: "http://127.0.0.1:8004",
  named_reset_kwargs: [
    {
      name: "Acme Tech",
      description: "  Acme's data, as an admin  ",
      reset_kwargs: { company: "acme", role: "tech" },
    },
    {
      name: "Acme Manager",
      reset_kwargs: { company: "acme", role: "manager" },
    },
  ],
}

const BARE: OpenEnvServer = {
  id: "openenv_2",
  name: "Beta",
  is_archived: false,
  named_reset_kwargs: [],
}

describe("is_openenv_tool_id", () => {
  it("matches only OpenEnv tool ids", () => {
    expect(
      is_openenv_tool_id("kiln_tool::openenv::openenv_1::list_items"),
    ).toBe(true)
    expect(is_openenv_tool_id("mcp::remote::server::search")).toBe(false)
    expect(is_openenv_tool_id("kiln_tool::add_numbers")).toBe(false)
  })
})

describe("openenv_tool_name", () => {
  it("takes the tool name from an OpenEnv tool id", () => {
    expect(openenv_tool_name("kiln_tool::openenv::openenv_1::list_items")).toBe(
      "list_items",
    )
  })

  it("is null for other tool ids", () => {
    expect(openenv_tool_name("mcp::remote::server::search")).toBe(null)
    expect(openenv_tool_name("kiln_tool::add_numbers")).toBe(null)
  })

  it("is null for a malformed OpenEnv tool id", () => {
    expect(openenv_tool_name("kiln_tool::openenv::openenv_1")).toBe(null)
    expect(openenv_tool_name("kiln_tool::openenv::openenv_1::")).toBe(null)
    expect(openenv_tool_name("kiln_tool::openenv::::list_items")).toBe(null)
    expect(openenv_tool_name("kiln_tool::openenv::openenv_1::a::b")).toBe(null)
  })
})

describe("openenv_server_id_of_tool", () => {
  it("takes the server id from an OpenEnv tool id", () => {
    expect(
      openenv_server_id_of_tool("kiln_tool::openenv::openenv_1::list_items"),
    ).toBe("openenv_1")
  })

  it("is null for other or malformed tool ids", () => {
    expect(openenv_server_id_of_tool("mcp::remote::s::search")).toBeNull()
    expect(openenv_server_id_of_tool("kiln_tool::openenv::::list")).toBeNull()
  })
})

describe("keeps_unlisted_openenv_tool", () => {
  const archived = new Set(["openenv_2"])

  it("keeps an offline server's tool", () => {
    expect(
      keeps_unlisted_openenv_tool(
        "kiln_tool::openenv::openenv_1::list_items",
        archived,
      ),
    ).toBe(true)
  })

  it("drops an archived server's tool", () => {
    expect(
      keeps_unlisted_openenv_tool(
        "kiln_tool::openenv::openenv_2::list_items",
        archived,
      ),
    ).toBe(false)
  })

  it("drops anything that isn't an OpenEnv tool", () => {
    expect(
      keeps_unlisted_openenv_tool("mcp::remote::s::search", archived),
    ).toBe(false)
  })
})

describe("openenv_server_detail_link", () => {
  it("links the OpenEnv detail page", () => {
    expect(openenv_server_detail_link("p1", "openenv_1")).toBe(
      "/tools/p1/openenv_servers/openenv_1",
    )
  })
})

describe("environment_preset_field_state", () => {
  it("is hidden when the tools reach no OpenEnv", () => {
    expect(
      environment_preset_field_state({ openenv_server: null, error: null }),
    ).toEqual({
      kind: "hidden",
    })
  })

  it("shows the error when the tools can't run", () => {
    const message =
      "Your tools use more than one OpenEnv (Acme, Beta). A run can only use one."
    expect(
      environment_preset_field_state({ openenv_server: null, error: message }),
    ).toEqual({
      kind: "error",
      message,
    })
  })

  it("is empty for an OpenEnv server with no Environment Presets", () => {
    expect(environment_preset_field_state({ openenv_server: BARE })).toEqual({
      kind: "empty",
      openenv_server: BARE,
    })
    const no_list: OpenEnvServer = {
      id: "openenv_3",
      name: "Gamma",
      is_archived: false,
    }
    expect(
      environment_preset_field_state({ openenv_server: no_list }).kind,
    ).toBe("empty")
  })

  it("lists the presets otherwise", () => {
    expect(environment_preset_field_state({ openenv_server: ACME })).toEqual({
      kind: "presets",
      openenv_server: ACME,
    })
  })
})

describe("environment_preset_groups", () => {
  it("lists presets in order, described by their own description", () => {
    const [group] = environment_preset_groups(ACME)
    expect(group.options).toEqual([
      {
        label: "Acme Tech",
        value: "Acme Tech",
        description: "Acme's data, as an admin",
      },
      { label: "Acme Manager", value: "Acme Manager", description: undefined },
    ])
  })

  it("shows no description for a blank one", () => {
    const env: OpenEnvServer = {
      id: "openenv_5",
      name: "Beta",
      is_archived: false,
      named_reset_kwargs: [{ name: "Blank", description: "   " }],
    }
    expect(environment_preset_groups(env)[0].options[0].description).toBe(
      undefined,
    )
  })
})

describe("selected_preset_after_change", () => {
  it("keeps a name that still exists", () => {
    expect(selected_preset_after_change(ACME, "Acme Manager")).toBe(
      "Acme Manager",
    )
  })

  it("falls back to the first preset", () => {
    expect(selected_preset_after_change(ACME, null)).toBe("Acme Tech")
    expect(selected_preset_after_change(ACME, "Removed")).toBe("Acme Tech")
  })

  it("is null with no presets", () => {
    expect(selected_preset_after_change(BARE, "Acme Tech")).toBeNull()
  })
})

describe("reset_kwargs_for", () => {
  it("returns the named preset's reset arguments", () => {
    expect(reset_kwargs_for(ACME, "Acme Manager")).toEqual({
      company: "acme",
      role: "manager",
    })
  })

  it("is null for an unknown or missing name", () => {
    expect(reset_kwargs_for(ACME, "Removed")).toBeNull()
    expect(reset_kwargs_for(ACME, null)).toBeNull()
  })

  it("treats a preset without arguments as an empty object", () => {
    const env: OpenEnvServer = {
      id: "openenv_4",
      name: "Delta",
      is_archived: false,
      named_reset_kwargs: [{ name: "Default" }],
    }
    expect(reset_kwargs_for(env, "Default")).toEqual({})
  })
})

describe("openenv_misfit", () => {
  const own = "kiln_tool::openenv::server_1::append_note"
  const other = "kiln_tool::openenv::server_2::append_note"
  const project_tool = "kiln_tool::add_numbers"

  it("fits every run config to an eval that isn't grounded", () => {
    expect(openenv_misfit(null, [])).toBeNull()
    expect(openenv_misfit(undefined, [other])).toBeNull()
  })

  it("fits a run config with no OpenEnv tools, which runs the cases on its own tools", () => {
    expect(openenv_misfit("server_1", [])).toBeNull()
    expect(openenv_misfit("server_1", [project_tool])).toBeNull()
  })

  it("fits the server's tools, with or without project tools", () => {
    expect(openenv_misfit("server_1", [own])).toBeNull()
    expect(openenv_misfit("server_1", [own, project_tool])).toBeNull()
  })

  it("refuses any tool from another server", () => {
    expect(openenv_misfit("server_1", [other])).toBe("other_openenv_server")
    expect(openenv_misfit("server_1", [own, other])).toBe(
      "other_openenv_server",
    )
  })
})

describe("openenv_misfit_note", () => {
  it("names what is missing and where the cases run", () => {
    expect(openenv_misfit_note("other_openenv_server", "World")).toBe(
      "Uses another OpenEnv server. This eval's cases run in World.",
    )
  })
})

describe("skipped_run_configs_message", () => {
  const skipped = (name: string) => ({ id: name, name, reason: "unused" })

  it("names the skipped run configs once, with the one reason", () => {
    expect(skipped_run_configs_message([skipped("A")])).toBe(
      'Skipped "A": it uses tools from another OpenEnv server.',
    )
    expect(skipped_run_configs_message([skipped("A"), skipped("B")])).toBe(
      'Skipped "A" and "B": they use tools from another OpenEnv server.',
    )
    expect(
      skipped_run_configs_message([skipped("A"), skipped("B"), skipped("C")]),
    ).toBe(
      'Skipped "A", "B" and "C": they use tools from another OpenEnv server.',
    )
  })
})

describe("matching_preset_name", () => {
  const server = (
    presets: { name: string; reset_kwargs?: Record<string, unknown> }[],
  ): OpenEnvServer =>
    ({
      id: "s1",
      name: "S",
      named_reset_kwargs: presets,
    }) as unknown as OpenEnvServer

  it("finds the preset with exactly these arguments, in any key order, nested too", () => {
    const s = server([
      { name: "Small", reset_kwargs: { fixture: "small" } },
      {
        name: "Agency",
        reset_kwargs: { startup: { user: "u1", mode: "a" }, fixture: "agency" },
      },
    ])
    expect(
      matching_preset_name(s, {
        fixture: "agency",
        startup: { mode: "a", user: "u1" },
      }),
    ).toBe("Agency")
  })

  it("is null when no preset matches exactly", () => {
    const s = server([{ name: "Agency", reset_kwargs: { fixture: "agency" } }])
    expect(matching_preset_name(s, { fixture: "agency", seed: 1 })).toBeNull()
    expect(matching_preset_name(s, { fixture: "small" })).toBeNull()
  })

  it("matches empty arguments to a preset with none", () => {
    const s = server([{ name: "Default", reset_kwargs: {} }])
    expect(matching_preset_name(s, null)).toBe("Default")
  })

  it("is null with no OpenEnv server or no presets", () => {
    expect(matching_preset_name(null, { a: 1 })).toBeNull()
    expect(matching_preset_name(server([]), { a: 1 })).toBeNull()
  })
})

describe("run_request_error", () => {
  it("shows an OpenEnv refusal as written, keeping its code", () => {
    const error = run_request_error({
      message: {
        message: "The OpenEnv session for this conversation ended.",
        code: "openenv_session_ended",
      },
    })
    expect(error.getMessage()).toBe(
      "The OpenEnv session for this conversation ended.",
    )
    expect(error.getCode()).toBe("openenv_session_ended")
  })

  it("keeps the prefix for other errors", () => {
    expect(run_request_error({ message: "boom" }).getMessage()).toBe(
      "Unexpected error: boom",
    )
    expect(
      run_request_error({
        message: { message: "Model refused", code: "model_error" },
      }).getMessage(),
    ).toBe("Unexpected error: Model refused")
  })
})

describe("has_incomplete_fitting_results", () => {
  const own = "kiln_tool::openenv::server_1::append_note"
  const other = "kiln_tool::openenv::server_2::append_note"
  const run_config = (id: string, tools: string[]) => ({
    id,
    run_config_properties: {
      type: "kiln_agent" as const,
      model_name: "gpt_5_4_nano",
      model_provider_name: "openai" as const,
      prompt_id: "simple_prompt_builder",
      structured_output_mode: "default" as const,
      tools_config: { tools },
    } as RunConfigProperties,
  })

  it("ignores a run config on another OpenEnv server, which Run All skips", () => {
    expect(
      has_incomplete_fitting_results(
        { fits: 1.0, plain: 1.0, foreign: 0 },
        [
          run_config("fits", [own]),
          run_config("plain", []),
          run_config("foreign", [other]),
        ],
        "server_1",
      ),
    ).toBe(false)
  })

  it("reports a fitting run config with results still to come", () => {
    expect(
      has_incomplete_fitting_results(
        { fits: 0.5, foreign: 0 },
        [run_config("fits", [own]), run_config("foreign", [other])],
        "server_1",
      ),
    ).toBe(true)
  })

  it("counts every run config on an eval that isn't grounded", () => {
    expect(
      has_incomplete_fitting_results(
        { a: 1.0, b: 0.2 },
        [run_config("a", [own]), run_config("b", [other])],
        null,
      ),
    ).toBe(true)
  })

  it("counts a run config the table doesn't list, such as a fine-tune's", () => {
    expect(
      has_incomplete_fitting_results({ finetune_rc: 0.5 }, [], "server_1"),
    ).toBe(true)
  })
})

describe("skipped_items_message", () => {
  it("names one skipped input", () => {
    expect(skipped_items_message(["ei_1"])).toBe(
      "Skipped 1 eval input: it has no starting point in this eval's OpenEnv server.",
    )
  })

  it("counts several skipped inputs", () => {
    expect(skipped_items_message(["ei_1", "ei_2"])).toBe(
      "Skipped 2 eval inputs: they have no starting point in this eval's OpenEnv server.",
    )
  })
})
