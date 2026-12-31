<script lang="ts">
  import ToolsIcon from "$lib/ui/icons/tools_icon.svelte"
  import Intro from "$lib/ui/intro.svelte"

  export let project_id: string
</script>

<div class="flex flex-col md:flex-row gap-32 justify-center items-center">
  <div class="max-w-[300px] font-light text-sm flex flex-col gap-4">
    <div class="flex justify-center items-center">
      <div class="h-12 w-12">
        <ToolsIcon />
      </div>
    </div>
    <Intro
      title="Add Tools to Your Project"
      description_paragraphs={[
        "Tools let your agent search, run code, and use other services.",
        "Add a search tool, a code tool, a sub-agent, or an MCP server.",
      ]}
      action_buttons={[
        {
          label: "Add Tools",
          href: `/tools/${project_id}/add_tools`,
          is_primary: true,
        },
      ]}
    />
  </div>
</div>
