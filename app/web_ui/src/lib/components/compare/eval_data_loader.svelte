<script lang="ts">
  /** The data for what's in the slot is on its way. */
  export let loading: boolean
</script>

<div class="relative min-h-[50vh]">
  <!-- Over the content, not in it: faded content is inert, which would hide the
       status from screen readers. Always there, so that they announce it. -->
  <div class="pointer-events-none absolute inset-0 z-30" role="status">
    {#if loading}
      <!-- Puts the spinner in the middle of the space under the header. When
           the page scrolls, or the space is short, it stays in the window. The
           white behind it keeps it readable over the faded content. -->
      <div class="h-[max(0px,calc(50vh-17rem))]"></div>
      <div
        class="appear sticky bottom-0 top-[calc(50vh-6.5rem)] mx-auto flex w-fit flex-col items-center bg-[radial-gradient(closest-side,theme(colors.base-100)_60%,transparent)] px-28 py-16"
      >
        <span class="loading loading-spinner loading-lg"></span>
        <div class="mt-4 text-lg font-medium">Loading Eval Data</div>
      </div>
    {/if}
  </div>

  <div
    class="flex flex-col gap-6 transition-opacity duration-200 {loading
      ? 'opacity-50 delay-200'
      : ''}"
    inert={loading}
  >
    <slot />
  </div>
</div>

<style>
  /* Waits as long as the fade does, so that a fast load shows neither. */
  .appear {
    animation: appear 200ms 200ms both;
  }

  @keyframes appear {
    from {
      opacity: 0;
    }
  }
</style>
