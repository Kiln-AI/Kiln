<script lang="ts">
  export let title: string = "No Data Available"
  export let message: string | null =
    "Create and run evals to see a comparison chart."
</script>

<div class="flex items-center justify-center h-[300px]">
  <div class="text-center">
    <svg
      class="mx-auto h-12 w-12 text-gray-400 mb-4"
      fill="none"
      stroke="currentColor"
      viewBox="0 0 24 24"
    >
      <path
        stroke-linecap="round"
        stroke-linejoin="round"
        stroke-width="1.2"
        d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z"
      />
    </svg>
    <p class="text-lg font-medium">{title}</p>
    {#if message}
      <p class="mt-1 text-gray-500">{message}</p>
    {/if}
  </div>
</div>
