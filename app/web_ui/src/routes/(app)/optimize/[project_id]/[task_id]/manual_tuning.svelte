<script lang="ts">
  import SettingsHeader from "$lib/ui/settings_header.svelte"
  import { get_optimizers } from "./optimizers"

  export let project_id: string
  export let task_id: string

  const MAX_SCORE = 5
</script>

<div class="flex flex-col gap-4">
  <SettingsHeader
    title="Manual Tuning"
    subtitle="Improve one part of your agent at a time."
    show_divider={false}
  />
  <div class="cards">
    <div class="grid gap-4">
      {#each get_optimizers(project_id, task_id) as { title, description, metrics, on_click }}
        <!-- Some versions of Safari align a button's children to its start, which
             leaves the score bars no width. `items-stretch` prevents that, and
             `min-w-2` keeps them visible if it doesn't. -->
        <button
          type="button"
          class="flex flex-col items-stretch rounded-lg border p-4 text-left transition-all duration-200 hover:border-primary/50 hover:shadow-md"
          on:click={on_click}
        >
          <span class="text-base font-medium">{title}</span>
          <span class="mb-4 mt-0.5 text-sm text-gray-500">{description}</span>
          <span class="mt-auto flex flex-col gap-2">
            {#each Object.entries(metrics) as [label, score]}
              <span class="flex items-center gap-3">
                <span class="sr-only">{label}: {score} of {MAX_SCORE}.</span>
                <span
                  class="w-24 flex-none text-xs text-gray-500"
                  aria-hidden="true">{label}</span
                >
                <span class="flex grow gap-1.5">
                  {#each { length: MAX_SCORE } as _, i}
                    <span
                      class="h-2 min-w-2 flex-1 rounded-full {i < score
                        ? 'bg-secondary'
                        : 'bg-gray-200'}"
                    ></span>
                  {/each}
                </span>
              </span>
            {/each}
          </span>
        </button>
      {/each}
    </div>
  </div>
</div>

<style>
  .cards {
    container-type: inline-size;
  }

  @container (min-width: 560px) {
    .cards > div {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }
  }

  /* What a page 1024px wide has left inside its padding and border. The
     Assistant panel narrows the page, so the window's width doesn't tell. */
  @container (min-width: 926px) {
    .cards > div {
      grid-template-columns: repeat(4, minmax(0, 1fr));
    }
  }
</style>
