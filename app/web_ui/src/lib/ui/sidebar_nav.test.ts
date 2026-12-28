import { describe, it, expect } from "vitest"
import { Section } from "$lib/ui/section"
import {
  ASSISTANT_ITEM,
  SIDEBAR_ITEMS,
  is_open,
  section_of,
  type SidebarItem,
} from "$lib/ui/sidebar_nav"

function item_named(label: string): SidebarItem {
  const items = SIDEBAR_ITEMS.flatMap((item) => [
    item,
    ...(item.children ?? []),
  ])
  const item = items.find((candidate) => candidate.label === label)
  if (!item) {
    throw new Error(`No sidebar item named ${label}`)
  }
  return item
}

describe("section_of", () => {
  it.each([
    ["/run", Section.Run],
    ["/run_configs/p1/t1", Section.RunConfigs],
    ["/run_configs/p1/t1/create", Section.RunConfigs],
    ["/prompts/p1/t1", Section.Prompts],
    ["/models", Section.Models],
    ["/tools/p1", Section.Tools],
    ["/sub_agents/p1", Section.SubAgents],
    ["/sub_agents/p1/add", Section.SubAgents],
    ["/skills/p1", Section.Skills],
    ["/docs/library/p1", Section.Documents],
    ["/fine_tune/p1/t1", Section.FineTune],
    ["/specs/p1/t1", Section.Specs],
    ["/specs/p1/t1/compare", Section.Specs],
    ["/optimize/p1/t1", Section.Optimize],
    ["/optimize/p1/t1/experiment_evolution", Section.Optimize],
    ["/dataset/p1/t1", Section.Dataset],
    ["/generate/p1/t1/synth", Section.Generate],
    ["/assistant", Section.Assistant],
    ["/settings/providers", Section.Settings],
  ])("puts %s in its section", (pathname, section) => {
    expect(section_of(pathname)).toBe(section)
  })

  it.each(["/", "", "/jobs", "/runs", "/p1/run", "/constructor"])(
    "puts %j in no section",
    (pathname) => {
      expect(section_of(pathname)).toBe(Section.None)
    },
  )
})

describe("is_open", () => {
  it.each([
    Section.RunConfigs,
    Section.Prompts,
    Section.Models,
    Section.Tools,
    Section.SubAgents,
    Section.Skills,
    Section.Documents,
    Section.FineTune,
  ])(
    "opens Run Configs on its own pages and its children's (%i)",
    (section) => {
      expect(is_open(item_named("Run Configs"), section)).toBe(true)
    },
  )

  it.each([
    Section.Run,
    Section.Specs,
    Section.Optimize,
    Section.Dataset,
    Section.Generate,
    Section.Assistant,
    Section.Settings,
    Section.None,
  ])("closes Run Configs everywhere else (%i)", (section) => {
    expect(is_open(item_named("Run Configs"), section)).toBe(false)
  })

  it("never opens an item without children", () => {
    expect(is_open(item_named("Evals"), Section.Specs)).toBe(false)
  })
})

describe("the items' links", () => {
  it.each([
    ["Run", "/"],
    ["Run Configs", "/run_configs/p1/t1"],
    ["Prompts", "/prompts/p1/t1"],
    ["Models", "/models"],
    ["Tools", "/tools/p1"],
    ["Sub-Agents", "/sub_agents/p1"],
    ["Skills", "/skills/p1"],
    ["Docs & Search", "/docs/p1"],
    ["Fine Tunes", "/fine_tune/p1/t1"],
    ["Evals", "/specs/p1/t1"],
    ["Optimize", "/optimize/p1/t1"],
    ["Dataset", "/dataset/p1/t1"],
  ])("opens %s at %s", (label, href) => {
    expect(item_named(label).href("p1", "t1")).toBe(href)
  })

  it("opens the Assistant", () => {
    expect(ASSISTANT_ITEM.href("p1", "t1")).toBe("/assistant")
  })

  it("puts each item on a page that highlights it", () => {
    const items = SIDEBAR_ITEMS.flatMap((item) => [
      item,
      ...(item.children ?? []),
    ])
    for (const item of [...items, ASSISTANT_ITEM]) {
      const href = item.href("p1", "t1")
      // "/" sends people on to the Run page.
      const pathname = href === "/" ? "/run" : href
      expect(item.sections).toContain(section_of(pathname))
    }
  })
})
