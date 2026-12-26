<script lang="ts">
  import { Section } from "$lib/ui/section"
  import { ASSISTANT_ITEM, SIDEBAR_ITEMS } from "$lib/ui/sidebar_nav"
  import SidebarRailItem from "./sidebar_rail_item.svelte"
  import SidebarRailTaskChip from "./sidebar_rail_task_chip.svelte"
  import SidebarRailNavItem from "./sidebar_rail_nav_item.svelte"
  import SidebarRailProgress from "./sidebar_rail_progress.svelte"
  import SidebarRailSettings from "./sidebar_rail_settings.svelte"
  import JobsIcon from "$lib/ui/icons/jobs_icon.svelte"
  import SidebarJobsIndicator from "$lib/components/SidebarJobsIndicator.svelte"
  import { jobs_dialog } from "$lib/stores/jobs_dialog"

  export let section: Section = Section.None
  export let openTaskDialog: () => void
  export let jobs_enabled: boolean = false
</script>

<nav
  class="bg-base-200 text-base-content w-[56px] min-h-full flex flex-col items-stretch pt-1 pb-1 gap-px xl:pt-3 xl:pb-3 xl:gap-1"
  aria-label="Primary"
>
  <div class="flex justify-center mb-3 xl:mb-2">
    <img
      src="/images/animated_logo.svg"
      alt="Kiln"
      class="w-7 h-7"
      aria-hidden="true"
    />
  </div>

  <SidebarRailTaskChip on:open={openTaskDialog} />

  {#each SIDEBAR_ITEMS as item (item.label)}
    <SidebarRailNavItem {item} {section} />
  {/each}

  <div class="flex-1"></div>

  <SidebarRailProgress />

  {#if jobs_enabled}
    <SidebarRailItem on_click={() => jobs_dialog.open()} label="Jobs">
      <div slot="icon" class="w-full h-full relative">
        <JobsIcon />
        <SidebarJobsIndicator variant="rail" />
      </div>
    </SidebarRailItem>
  {/if}

  <SidebarRailNavItem item={ASSISTANT_ITEM} {section} />

  <SidebarRailSettings active={section === Section.Settings} />
</nav>
