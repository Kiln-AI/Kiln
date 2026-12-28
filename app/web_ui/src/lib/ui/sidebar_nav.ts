import type { ComponentType } from "svelte"
import ChatIcon from "$lib/ui/icons/chat_icon.svelte"
import CubeIcon from "$lib/ui/icons/cube_icon.svelte"
import DatabaseIcon from "$lib/ui/icons/database_icon.svelte"
import EvalIcon from "$lib/ui/icons/eval_icon.svelte"
import FileIcon from "$lib/ui/icons/file_icon.svelte"
import FinetuneIcon from "$lib/ui/icons/finetune_icon.svelte"
import ModelsIcon from "$lib/ui/icons/models_icon.svelte"
import OptimizeIcon from "$lib/ui/icons/optimize_icon.svelte"
import PromptsIcon from "$lib/ui/icons/prompts_icon.svelte"
import RunIcon from "$lib/ui/icons/run_icon.svelte"
import SkillsIcon from "$lib/ui/icons/skills_icon.svelte"
import SubAgentsIcon from "$lib/ui/icons/sub_agents_icon.svelte"
import ToolsIcon from "$lib/ui/icons/tools_icon.svelte"
import { Section } from "$lib/ui/section"
import { run_configs_link, sub_agents_link } from "$lib/utils/link_builder"

export type SidebarItem = {
  label: string
  icon: ComponentType
  icon_props?: Record<string, unknown>
  /** The item is highlighted on the pages of these sections. */
  sections: Section[]
  /** Without a current project or task, the link still opens a page that says so. */
  href: (project_id: string | null, task_id: string | null) => string
  children?: SidebarItem[]
}

/** The items at the top of the wide and the narrow sidebar, in order. */
export const SIDEBAR_ITEMS: SidebarItem[] = [
  {
    label: "Run",
    icon: RunIcon,
    sections: [Section.Run],
    href: () => "/",
  },
  {
    label: "Run Configs",
    icon: CubeIcon,
    sections: [Section.RunConfigs],
    href: (project_id, task_id) =>
      run_configs_link(String(project_id), String(task_id)),
    children: [
      {
        label: "Prompts",
        icon: PromptsIcon,
        sections: [Section.Prompts],
        href: (project_id, task_id) => `/prompts/${project_id}/${task_id}`,
      },
      {
        label: "Models",
        icon: ModelsIcon,
        sections: [Section.Models],
        href: () => "/models",
      },
      {
        label: "Tools",
        icon: ToolsIcon,
        sections: [Section.Tools],
        href: (project_id) => `/tools/${project_id}`,
      },
      {
        label: "Sub-Agents",
        icon: SubAgentsIcon,
        sections: [Section.SubAgents],
        href: (project_id) => sub_agents_link(String(project_id)),
      },
      {
        label: "Skills",
        icon: SkillsIcon,
        sections: [Section.Skills],
        href: (project_id) => `/skills/${project_id}`,
      },
      {
        label: "Docs & Search",
        icon: FileIcon,
        icon_props: { kind: "document" },
        sections: [Section.Documents],
        href: (project_id) => `/docs/${project_id}`,
      },
      {
        label: "Fine Tunes",
        icon: FinetuneIcon,
        sections: [Section.FineTune],
        href: (project_id, task_id) => `/fine_tune/${project_id}/${task_id}`,
      },
    ],
  },
  {
    label: "Evals",
    icon: EvalIcon,
    sections: [Section.Specs],
    href: (project_id, task_id) => `/specs/${project_id}/${task_id}`,
  },
  {
    label: "Optimize",
    icon: OptimizeIcon,
    sections: [Section.Optimize],
    href: (project_id, task_id) => `/optimize/${project_id}/${task_id}`,
  },
  {
    label: "Dataset",
    icon: DatabaseIcon,
    // Synthetic Data has no item of its own. People reach it from Dataset.
    sections: [Section.Dataset, Section.Generate],
    href: (project_id, task_id) => `/dataset/${project_id}/${task_id}`,
  },
]

/** Sits at the bottom of both sidebars, above Settings. */
export const ASSISTANT_ITEM: SidebarItem = {
  label: "Assistant",
  icon: ChatIcon,
  sections: [Section.Assistant],
  href: () => "/assistant",
}

const SECTION_BY_FIRST_SEGMENT = new Map<string, Section>([
  ["assistant", Section.Assistant],
  ["dataset", Section.Dataset],
  ["docs", Section.Documents],
  ["fine_tune", Section.FineTune],
  ["generate", Section.Generate],
  ["models", Section.Models],
  ["optimize", Section.Optimize],
  ["prompts", Section.Prompts],
  ["run", Section.Run],
  ["run_configs", Section.RunConfigs],
  ["settings", Section.Settings],
  ["skills", Section.Skills],
  ["specs", Section.Specs],
  ["sub_agents", Section.SubAgents],
  ["tools", Section.Tools],
])

/** Which section a page is in, by the first segment of its path. */
export function section_of(pathname: string): Section {
  const [, first_segment] = pathname.split("/")
  return SECTION_BY_FIRST_SEGMENT.get(first_segment) ?? Section.None
}

/** Whether the item's children show: on its own pages and on theirs. */
export function is_open(item: SidebarItem, section: Section): boolean {
  const { children } = item
  if (!children) {
    return false
  }
  return [item, ...children].some(({ sections }) => sections.includes(section))
}
