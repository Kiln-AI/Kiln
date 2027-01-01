<script lang="ts">
  import "../../app.css"
  import { current_project, current_task } from "$lib/stores"
  import SelectTasksMenu from "./select_tasks_menu.svelte"
  import { page } from "$app/stores"
  import { update_update_store, update_info } from "$lib/utils/update"
  import { onMount, onDestroy } from "svelte"
  import ProgressWidget from "$lib/ui/progress_widget.svelte"
  import DataGuideProgressWidget from "$lib/ui/data_guide_progress_widget.svelte"
  import { beforeNavigate } from "$app/navigation"
  import { setContext } from "svelte"
  import { writable } from "svelte/store"
  import ChatBar from "./chat_bar.svelte"
  import JobsIcon from "$lib/ui/icons/jobs_icon.svelte"
  import SidebarJobsIndicator from "$lib/components/SidebarJobsIndicator.svelte"
  import JobsDialog from "$lib/components/jobs_dialog.svelte"
  import { jobs_dialog } from "$lib/stores/jobs_dialog"
  import { Section } from "$lib/ui/section"
  import {
    ASSISTANT_ITEM,
    SIDEBAR_ITEMS,
    section_of,
  } from "$lib/ui/sidebar_nav"
  import Dialog from "$lib/ui/dialog.svelte"
  import SidebarItem from "./sidebar_item.svelte"
  import SidebarRail from "./sidebar_rail.svelte"
  import { isLg, isNarrowViewport } from "$lib/stores/viewport"
  import { chatBarExpanded } from "$lib/stores/chat_ui_state"
  import { derived } from "svelte/store"
  import { env } from "$env/dynamic/public"

  export let data: { page_key: string } | undefined = undefined

  // Feature flag: the background Jobs UI (sidebar entry + dialog) only renders
  // when PUBLIC_ENABLE_JOBS is explicitly "true". See .env.example.
  const jobs_enabled = env.PUBLIC_ENABLE_JOBS === "true"

  // Rail-eligibility predicate: lg breakpoint, narrow viewport (< 1550px),
  // and chat bar expanded.
  const isRailEligible = derived(
    [isLg, isNarrowViewport, chatBarExpanded],
    ([$lg, $narrow, $chatOpen]) => $lg && $narrow && $chatOpen,
  )

  // The chat bar hides itself on the /assistant page (chat_bar.svelte
  // early-returns when section === Assistant). When the chat bar isn't
  // visible there is no width pressure on the main column, so we keep the
  // full sidebar on the assistant page even when the other rail-eligibility
  // conditions are true.
  let showRail = false
  $: showRail = $isRailEligible && section !== Section.Assistant

  let justExitedRail = false
  let prevRailActive = false
  let slideInTimeout: ReturnType<typeof setTimeout> | null = null
  $: {
    if (prevRailActive && !showRail) {
      justExitedRail = true
      if (slideInTimeout) clearTimeout(slideInTimeout)
      slideInTimeout = setTimeout(() => {
        justExitedRail = false
        slideInTimeout = null
      }, 250)
    }
    prevRailActive = showRail
  }

  onMount(async () => {
    update_update_store()
  })

  onDestroy(() => {
    if (slideInTimeout) {
      clearTimeout(slideInTimeout)
      slideInTimeout = null
    }
  })

  const lastPageUrlStore = writable<URL | undefined>(undefined)
  setContext("lastPageUrl", lastPageUrlStore)

  const noLayoutBottomPadding = writable(false)
  setContext("noLayoutBottomPadding", noLayoutBottomPadding)

  let section: Section = Section.None
  $: section = section_of($page.url.pathname)

  let taskDialog: Dialog

  beforeNavigate((nav) => {
    lastPageUrlStore.set(nav.from?.url)
  })
</script>

<div class="drawer lg:drawer-open auto-cols-[max-content_minmax(0,1fr)]">
  <input
    id="main-drawer"
    type="checkbox"
    class="drawer-toggle"
    aria-label="Menu"
  />
  <div class="drawer-content flex flex-col lg:mr-4 min-h-screen">
    <div class="flex-none h-12 lg:h-6">
      <div class="flex flex-row h-full items-center">
        <label for="main-drawer" class="drawer-button lg:hidden">
          <svg
            class="size-6 mx-3"
            viewBox="0 0 20 20"
            xmlns="http://www.w3.org/2000/svg"
            fill="none"
          >
            <path
              fill="currentColor"
              fill-rule="evenodd"
              d="M19 4a1 1 0 01-1 1H2a1 1 0 010-2h16a1 1 0 011 1zm0 6a1 1 0 01-1 1H2a1 1 0 110-2h16a1 1 0 011 1zm-1 7a1 1 0 100-2H2a1 1 0 100 2h16z"
            />
          </svg>
        </label>
        <div class="flex-grow"></div>
      </div>
    </div>

    <div class="flex flex-grow flex-row">
      <div
        class="flex-1 min-w-0 min-h-0 flex flex-col rounded-3xl bg-base-100 shadow-md px-4 md:px-12 mb-4 border pt-8 {$noLayoutBottomPadding
          ? ''
          : 'pb-8'}"
      >
        <!-- Not from $page: it changes after the page below has, which would then
             be mounted twice. -->
        {#key data?.page_key}
          <slot />
        {/key}
      </div>
      <ChatBar {section} />
    </div>
  </div>
  <!-- daisyUI gives .drawer-side no z-index, so positioned content (step
       markers, the floating chat button) painted over the open mobile drawer -->
  <div class="drawer-side max-lg:z-[60]" role="navigation">
    <label for="main-drawer" aria-label="Close Menu" class="drawer-overlay"
    ></label>

    {#if showRail}
      <SidebarRail
        {section}
        {jobs_enabled}
        openTaskDialog={() => taskDialog?.show()}
      />
    {:else}
      <ul
        class="sidebar-menu menu bg-base-200 text-base-content w-72 md:w-52 2xl:w-56 p-3 pt-1 lg:pt-3 min-h-full text-xs"
        class:sidebar-slide-in={justExitedRail}
      >
        <li class="hover:bg-transparent flex flex-row justify-end">
          <label
            for="main-drawer"
            class="lg:hidden ml-3 text-2xl cursor-pointer ml-4 pt-[5px]"
          >
            <span aria-hidden="true">&#x2715;</span>
            <span class="sr-only">Close Menu</span>
          </label>
        </li>
        <div class="mb-2 ml-3 mt-1">
          <div class="flex flex-row items-center gap-1.5 mx-[-5px]">
            <img src="/images/animated_logo.svg" alt="Kiln" class="w-7 h-7" />
            <span class="text-xl font-light leading-none">kiln ai</span>
          </div>
        </div>
        <button
          class="text-xs text-left w-full px-3 py-2 hover:bg-stone-200 rounded-md mt-2 mb-4 flex flex-row items-center justify-between"
          on:click={() => taskDialog?.show()}
        >
          <div class="min-w-0 flex-1">
            <div class="truncate font-medium">
              {$current_task?.name || "No task selected"}
            </div>
            <div
              class="truncate text-gray-500 {$current_project?.name
                ? ''
                : 'hidden'}"
            >
              {$current_project?.name}
            </div>
          </div>
          <!-- Uploaded to: SVG Repo, www.svgrepo.com, Generator: SVG Repo Mixer Tools -->
          <svg
            class="h-4 w-4 text-gray-500 shrink-0"
            viewBox="0 0 24 24"
            fill="none"
            xmlns="http://www.w3.org/2000/svg"
          >
            <path
              d="M5.70711 16.1359C5.31659 16.5264 5.31659 17.1596 5.70711 17.5501L10.5993 22.4375C11.3805 23.2179 12.6463 23.2176 13.4271 22.4369L18.3174 17.5465C18.708 17.156 18.708 16.5228 18.3174 16.1323C17.9269 15.7418 17.2937 15.7418 16.9032 16.1323L12.7176 20.3179C12.3271 20.7085 11.6939 20.7085 11.3034 20.3179L7.12132 16.1359C6.7308 15.7454 6.09763 15.7454 5.70711 16.1359Z"
              fill="currentColor"
            />
            <path
              d="M18.3174 7.88675C18.708 7.49623 18.708 6.86307 18.3174 6.47254L13.4252 1.58509C12.644 0.804698 11.3783 0.805008 10.5975 1.58579L5.70711 6.47615C5.31658 6.86667 5.31658 7.49984 5.70711 7.89036C6.09763 8.28089 6.7308 8.28089 7.12132 7.89036L11.307 3.70472C11.6975 3.31419 12.3307 3.31419 12.7212 3.70472L16.9032 7.88675C17.2937 8.27728 17.9269 8.27728 18.3174 7.88675Z"
              fill="currentColor"
            />
          </svg>
        </button>
        {#each SIDEBAR_ITEMS as item (item.label)}
          <SidebarItem {item} {section} />
        {/each}

        <li class="mt-auto pt-2 bg-transparent">
          <DataGuideProgressWidget />
          <ProgressWidget />
        </li>
        {#if $update_info.update_result && $update_info.update_result.has_update}
          <li class="menu-sm mt-2">
            <a
              href="/settings/check_for_update"
              class="px-4 text-xs font-medium"
            >
              <span class="bg-primary rounded-full w-2 h-2 mr-1"></span>App
              Update Available</a
            >
          </li>
        {/if}
        {#if jobs_enabled}
          <li class="menu-sm">
            <button
              type="button"
              class="text-xs text-base-content"
              on:click={() => jobs_dialog.open()}
            >
              <div class="sidebar-icon">
                <JobsIcon />
              </div>
              Jobs
              <SidebarJobsIndicator variant="inline" />
            </button>
          </li>
        {/if}
        <SidebarItem item={ASSISTANT_ITEM} {section} />
        <li class="menu-sm">
          <a
            href="/settings"
            class="text-xs {section == Section.Settings ? 'active' : ''}"
            aria-current={section == Section.Settings ? "page" : undefined}
          >
            <!-- Uploaded to: SVG Repo, www.svgrepo.com, Generator: SVG Repo Mixer Tools. Attribution: https://www.svgrepo.com/svg/524954/settings -->
            <svg
              class="sidebar-icon"
              viewBox="0 0 24 24"
              fill="none"
              xmlns="http://www.w3.org/2000/svg"
            >
              <circle
                cx="12"
                cy="12"
                r="3"
                stroke="currentColor"
                stroke-width="1.5"
              />
              <path
                d="M13.7654 2.15224C13.3978 2 12.9319 2 12 2C11.0681 2 10.6022 2 10.2346 2.15224C9.74457 2.35523 9.35522 2.74458 9.15223 3.23463C9.05957 3.45834 9.0233 3.7185 9.00911 4.09799C8.98826 4.65568 8.70226 5.17189 8.21894 5.45093C7.73564 5.72996 7.14559 5.71954 6.65219 5.45876C6.31645 5.2813 6.07301 5.18262 5.83294 5.15102C5.30704 5.08178 4.77518 5.22429 4.35436 5.5472C4.03874 5.78938 3.80577 6.1929 3.33983 6.99993C2.87389 7.80697 2.64092 8.21048 2.58899 8.60491C2.51976 9.1308 2.66227 9.66266 2.98518 10.0835C3.13256 10.2756 3.3397 10.437 3.66119 10.639C4.1338 10.936 4.43789 11.4419 4.43786 12C4.43783 12.5581 4.13375 13.0639 3.66118 13.3608C3.33965 13.5629 3.13248 13.7244 2.98508 13.9165C2.66217 14.3373 2.51966 14.8691 2.5889 15.395C2.64082 15.7894 2.87379 16.193 3.33973 17C3.80568 17.807 4.03865 18.2106 4.35426 18.4527C4.77508 18.7756 5.30694 18.9181 5.83284 18.8489C6.07289 18.8173 6.31632 18.7186 6.65204 18.5412C7.14547 18.2804 7.73556 18.27 8.2189 18.549C8.70224 18.8281 8.98826 19.3443 9.00911 19.9021C9.02331 20.2815 9.05957 20.5417 9.15223 20.7654C9.35522 21.2554 9.74457 21.6448 10.2346 21.8478C10.6022 22 11.0681 22 12 22C12.9319 22 13.3978 22 13.7654 21.8478C14.2554 21.6448 14.6448 21.2554 14.8477 20.7654C14.9404 20.5417 14.9767 20.2815 14.9909 19.902C15.0117 19.3443 15.2977 18.8281 15.781 18.549C16.2643 18.2699 16.8544 18.2804 17.3479 18.5412C17.6836 18.7186 17.927 18.8172 18.167 18.8488C18.6929 18.9181 19.2248 18.7756 19.6456 18.4527C19.9612 18.2105 20.1942 17.807 20.6601 16.9999C21.1261 16.1929 21.3591 15.7894 21.411 15.395C21.4802 14.8691 21.3377 14.3372 21.0148 13.9164C20.8674 13.7243 20.6602 13.5628 20.3387 13.3608C19.8662 13.0639 19.5621 12.558 19.5621 11.9999C19.5621 11.4418 19.8662 10.9361 20.3387 10.6392C20.6603 10.4371 20.8675 10.2757 21.0149 10.0835C21.3378 9.66273 21.4803 9.13087 21.4111 8.60497C21.3592 8.21055 21.1262 7.80703 20.6602 7C20.1943 6.19297 19.9613 5.78945 19.6457 5.54727C19.2249 5.22436 18.693 5.08185 18.1671 5.15109C17.9271 5.18269 17.6837 5.28136 17.3479 5.4588C16.8545 5.71959 16.2644 5.73002 15.7811 5.45096C15.2977 5.17191 15.0117 4.65566 14.9909 4.09794C14.9767 3.71848 14.9404 3.45833 14.8477 3.23463C14.6448 2.74458 14.2554 2.35523 13.7654 2.15224Z"
                stroke="currentColor"
                stroke-width="1.5"
              />
            </svg>

            Settings</a
          >
        </li>
      </ul>
    {/if}
  </div>
</div>

<Dialog bind:this={taskDialog} title="Select Task" width="wide">
  <SelectTasksMenu on:dismiss={() => taskDialog?.close()} />
</Dialog>

{#if jobs_enabled}
  <JobsDialog />
{/if}

<style>
  :global(ul > li.menu-nested) {
    padding: 0;
  }
  :global(.menu li > ul) {
    margin-inline-start: 1.9em;
  }

  .sidebar-menu :global(li > ul) {
    margin-inline-start: 20.5px;
  }

  .sidebar-menu > :global(li) {
    margin-bottom: 4px;
  }

  .sidebar-menu :global(.sidebar-icon) {
    width: 1.25rem;
    height: 1.25rem;
    margin-right: 0.25rem;
    flex-shrink: 0;
  }

  .sidebar-slide-in {
    animation: sidebar-slide-in 250ms linear;
  }

  @keyframes sidebar-slide-in {
    from {
      transform: translateX(-20px);
      opacity: 0;
    }
    to {
      transform: translateX(0);
      opacity: 1;
    }
  }
</style>
