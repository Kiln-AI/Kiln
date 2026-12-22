<script lang="ts">
  import Float from "$lib/ui/float.svelte"
  import type { Placement } from "@floating-ui/dom"
  import type { FloatingMenuItem } from "./floating_menu_types"
  import { onDestroy, onMount } from "svelte"

  export let items: FloatingMenuItem[]
  export let placement: Placement = "bottom-end"
  export let width: string = "w-52"
  export let hover: boolean = false
  // Scrolls a list that could be taller than the window.
  export let scrollable: boolean = false

  let isOpen = false
  let wrapperElement: HTMLElement
  let leaveTimeout: ReturnType<typeof setTimeout> | null = null
  let mounted = false

  $: visibleItems = items.filter((item) => !item.hidden)
  $: hasVisibleItems = visibleItems.length > 0

  function toggle() {
    isOpen = !isOpen
  }

  function close() {
    isOpen = false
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

  function getClickToCloseElement(): Document | Element {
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

  let targetCloseElement: Document | Element | null = null
  $: if (mounted) {
    targetCloseElement?.removeEventListener("click", handleCloseElementClick)
    if (isOpen) {
      targetCloseElement = getClickToCloseElement()
      targetCloseElement.addEventListener("click", handleCloseElementClick)
    } else {
      targetCloseElement = null
    }
  }

  onMount(() => {
    mounted = true
  })

  onDestroy(() => {
    targetCloseElement?.removeEventListener("click", handleCloseElementClick)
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
    <div on:click|stopPropagation={toggle}>
      <slot name="trigger" />
    </div>
    {#if isOpen}
      <Float {placement} strategy="fixed">
        <ul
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
                    class={item.active ? "active" : ""}
                    aria-current={item.active ? "true" : undefined}
                    on:click={(e) => handleItemClick(e, item)}
                  >
                    {#if item.note}
                      <span>
                        {item.label}
                        <span
                          class={item.active
                            ? "text-gray-600"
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
