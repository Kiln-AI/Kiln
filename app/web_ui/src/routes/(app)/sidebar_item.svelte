<script lang="ts">
  import { ui_state } from "$lib/stores"
  import ChevronRightIcon from "$lib/ui/icons/chevron_right_icon.svelte"
  import type { Section } from "$lib/ui/section"
  import { is_open, type SidebarItem } from "$lib/ui/sidebar_nav"

  export let item: SidebarItem
  export let section: Section
  export let nested: boolean = false

  $: active = item.sections.includes(section)
  $: open = is_open(item, section)
</script>

<li class="menu-sm {nested ? 'menu-nested' : ''}">
  <a
    href={item.href($ui_state.current_project_id, $ui_state.current_task_id)}
    class="text-xs {active ? 'active' : ''}"
    aria-current={active ? "page" : undefined}
  >
    <div class="sidebar-icon">
      <svelte:component this={item.icon} {...item.icon_props} />
    </div>
    {item.label}
    {#if item.children && !open}
      <div class="w-3 h-3 text-gray-500" data-testid="folded-arrow">
        <ChevronRightIcon />
      </div>
    {/if}
  </a>
  {#if item.children && open}
    <ul class="pl-1">
      {#each item.children as child (child.label)}
        <svelte:self item={child} {section} nested />
      {/each}
    </ul>
  {/if}
</li>
