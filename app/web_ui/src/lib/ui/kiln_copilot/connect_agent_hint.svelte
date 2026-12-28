<script lang="ts" context="module">
  export const CONNECT_AGENT_HREF = "/settings/connect_agent"
</script>

<script lang="ts">
  import ChevronRightIcon from "$lib/ui/icons/chevron_right_icon.svelte"

  const agents = [
    { name: "Claude", logo: "/images/claude.svg" },
    { name: "Codex", logo: "/images/openai.svg" },
  ]
</script>

<a
  href={CONNECT_AGENT_HREF}
  class="mx-auto flex w-fit flex-wrap items-center justify-center gap-x-2.5 gap-y-1 text-sm text-gray-500 transition-colors hover:text-base-content"
>
  <span class="font-light">Also in</span>
  <span class="flex items-center gap-2.5 font-medium">
    {#each agents as { name, logo }}
      <span class="flex items-center gap-1.5">
        <img class="size-4" src={logo} alt="" />
        {name}
      </span>
    {/each}
    <span class="size-3 flex-none"><ChevronRightIcon /></span>
  </span>
</a>
