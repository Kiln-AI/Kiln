<script lang="ts">
  import SettingsHeader from "$lib/ui/settings_header.svelte"

  export let title: string
</script>

<section class="flex flex-col gap-4">
  {#if $$slots.subtitle}
    <SettingsHeader {title} show_divider={false}>
      <slot name="subtitle" slot="subtitle" />
    </SettingsHeader>
  {:else}
    <SettingsHeader {title} show_divider={false} />
  {/if}
  <slot />
</section>
