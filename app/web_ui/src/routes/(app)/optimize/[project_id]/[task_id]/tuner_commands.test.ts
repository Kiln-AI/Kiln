import { describe, expect, it } from "vitest"
import { tuner_commands } from "./tuner_commands"

describe("tuner_commands", () => {
  it("installs the tuner, then starts it on the task", () => {
    expect(tuner_commands("220801663466", "support_agent-v1.2")).toBe(
      "uv tool install harness-tuner\n" +
        "harness-tuner --project-id 220801663466 --task-id support_agent-v1.2",
    )
  })

  it.each([
    ["my task", "'my task'"],
    ["a;rm -rf ~", "'a;rm -rf ~'"],
    ["$(whoami)", "'$(whoami)'"],
    ["`whoami`", "'`whoami`'"],
    ["it's", String.raw`'it'\''s'`],
    ["a\nwhoami", "'a\nwhoami'"],
    ["é", "'é'"],
    ["", "''"],
  ])("quotes %j for the shell", (id, quoted) => {
    expect(tuner_commands(id, "t1")).toContain(` --project-id ${quoted} `)
    expect(tuner_commands("p1", id).endsWith(` --task-id ${quoted}`)).toBe(true)
  })
})
