<script lang="ts">
  import Float from "$lib/ui/float.svelte"
  import type { Placement } from "@floating-ui/dom"
  import type { FloatingMenuItem } from "./floating_menu_types"
  import { onDestroy } from "svelte"

  export let items: FloatingMenuItem[]
  export let placement: Placement = "bottom-end"
  export let width: string = "w-52"
  export let hover: boolean = false
  // Scrolls a list that could be taller than the window.
  export let scrollable: boolean = false
  // Puts every item's note at the end of its row, instead of after its label.
  export let align_notes: boolean = false

  let isOpen = false
  let wrapperElement: HTMLElement
  let triggerElement: HTMLElement
  let leaveTimeout: ReturnType<typeof setTimeout> | null = null

  $: visibleItems = items.filter((item) => !item.hidden)
  $: hasVisibleItems = visibleItems.length > 0

  function toggle() {
    isOpen = !isOpen
  }

  function close() {
    isOpen = false
  }

  // Closes the menu alone. Unhandled, Escape closes the dialog around it.
  function handleKeydown(event: KeyboardEvent) {
    if (event.key === "Escape") {
      event.preventDefault()
      event.stopPropagation()
      // The item with focus goes away with the menu.
      if (wrapperElement?.contains(document.activeElement)) {
        triggerElement?.querySelector<HTMLElement>("button, a")?.focus()
      }
      close()
    }
  }

  function handleItemClick(event: MouseEvent, item: FloatingMenuItem) {
    event.stopPropagation()
    if (item.onclick) {
      item.onclick()
    }
    close()
  }

  function handleMouseEnter() {
    if (!hover) return
    if (leaveTimeout) {
      clearTimeout(leaveTimeout)
      leaveTimeout = null
    }
    isOpen = true
  }

  function handleMouseLeave() {
    if (!hover) return
    leaveTimeout = setTimeout(() => {
      isOpen = false
      leaveTimeout = null
    }, 100)
  }

  function getCloseElement(): Document | Element {
    const topModal = [...document.querySelectorAll("dialog[open]")].pop()
    return topModal ? topModal : document
  }

  function handleCloseElementClick(event: Event) {
    if (
      isOpen &&
      wrapperElement &&
      !wrapperElement.contains(event.target as Node)
    ) {
      close()
    }
  }

  // For the open list. Escape is taken from the whole document, since focus
  // can be outside the menu, and even outside the dialog around it.
  function closeFromOutside(_: HTMLElement) {
    const closeElement = getCloseElement()
    closeElement.addEventListener("click", handleCloseElementClick)
    document.addEventListener("keydown", handleKeydown, true)
    return {
      destroy() {
        closeElement.removeEventListener("click", handleCloseElementClick)
        document.removeEventListener("keydown", handleKeydown, true)
      },
    }
  }

  onDestroy(() => {
    if (leaveTimeout) {
      clearTimeout(leaveTimeout)
    }
  })
</script>

{#if hasVisibleItems}
  <!-- svelte-ignore a11y-no-static-element-interactions -->
  <div
    class="relative inline-block"
    bind:this={wrapperElement}
    on:mouseenter={handleMouseEnter}
    on:mouseleave={handleMouseLeave}
  >
    <!-- svelte-ignore a11y-click-events-have-key-events -->
    <div bind:this={triggerElement} on:click|stopPropagation={toggle}>
      <slot name="trigger" />
    </div>
    {#if isOpen}
      <Float {placement} strategy="fixed">
        <ul
          use:closeFromOutside
          class="menu bg-base-100 rounded-box p-2 shadow z-[1] {width} {scrollable
            ? 'max-h-[60vh] flex-nowrap overflow-y-auto'
            : ''}"
        >
          {#each visibleItems as item}
            {#if item.divider_before}
              <!-- DaisyUI draws an empty menu item as a divider. -->
              <li aria-hidden="true"></li>
            {/if}
            {#if item.header}
              <li class="menu-title">
                <span>{item.label}</span>
              </li>
            {:else}
              <li>
                {#if item.href}
                  <a
                    href={item.href}
                    target={item.target}
                    rel={item.rel}
                    on:click|stopPropagation={() => {
                      item.onclick?.()
                      close()
                    }}
                  >
                    {item.label}
                  </a>
                {:else if item.description}
                  <button
                    type="button"
                    class="flex flex-col items-start gap-0.5"
                    on:click={(e) => handleItemClick(e, item)}
                  >
                    <span>{item.label}</span>
                    <span
                      class="text-xs font-light text-gray-500 whitespace-normal"
                    >
                      {item.description}
                    </span>
                  </button>
                {:else}
                  <button
                    type="button"
                    class="{item.active
                      ? 'active font-medium'
                      : ''} {align_notes ? 'flex' : ''}"
                    aria-current={item.active ? "true" : undefined}
                    on:click={(e) => handleItemClick(e, item)}
                  >
                    {#if item.note}
                      <span
                        class={align_notes
                          ? "flex flex-1 justify-between gap-4"
                          : ""}
                      >
                        {item.label}
                        <span
                          class={item.active
                            ? "font-normal text-gray-600"
                            : "text-gray-500"}>{item.note}</span
                        >
                      </span>
                    {:else}
                      {item.label}
                    {/if}
                  </button>
                {/if}
              </li>
            {/if}
          {/each}
        </ul>
      </Float>
    {/if}
  </div>
{/if}
