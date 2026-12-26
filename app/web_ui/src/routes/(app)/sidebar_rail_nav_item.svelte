<script lang="ts">
  import { ui_state } from "$lib/stores"
  import type { Section } from "$lib/ui/section"
  import { is_open, type SidebarItem } from "$lib/ui/sidebar_nav"
  import SidebarRailItem from "./sidebar_rail_item.svelte"

  export let item: SidebarItem
  export let section: Section
  export let nested: boolean = false

  $: open = is_open(item, section)
</script>

<SidebarRailItem
  href={item.href($ui_state.current_project_id, $ui_state.current_task_id)}
  active={item.sections.includes(section)}
  label={item.label}
  {nested}
>
  <div slot="icon" class="w-full h-full">
    <svelte:component this={item.icon} {...item.icon_props} />
  </div>
</SidebarRailItem>
{#if item.children && open}
  <div
    class="w-10 mx-auto py-1 flex flex-col gap-px rounded-lg border border-base-300"
    role="group"
    aria-label={item.label}
  >
    {#each item.children as child (child.label)}
      <svelte:self item={child} {section} nested />
    {/each}
  </div>
{/if}
