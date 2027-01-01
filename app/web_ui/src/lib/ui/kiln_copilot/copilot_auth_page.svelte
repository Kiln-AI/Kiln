<script lang="ts">
  import { goto } from "$app/navigation"
  import { onMount } from "svelte"
  import ConnectKilnCopilotSteps from "./connect_kiln_copilot_steps.svelte"
  import AppPage from "../../../routes/(app)/app_page.svelte"
  import { setCopilotConnected } from "$lib/stores/copilot_connection_store"
  import { checkKilnCopilotAvailable } from "$lib/utils/copilot_utils"
  import { server_message } from "$lib/utils/error_handlers"
  import { track_leaving } from "$lib/utils/leaving"

  export let title: string
  export let subtitle: string = ""
  export let docs_link: string
  export let breadcrumbs: Array<{ label: string; href: string }>
  export let success_redirect_url: string

  let connect_success = false
  // Until the already-connected check resolves, render a spinner instead of
  // the connect card — otherwise users who are already connected briefly
  // flash the "Connect Kiln Pro" screen before the redirect fires.
  let checking = true
  let check_error: string | null = null

  const left = track_leaving()

  function proceed() {
    goto(success_redirect_url)
  }

  async function check_connection() {
    checking = true
    check_error = null
    try {
      const connected = await checkKilnCopilotAvailable()
      // The page behind the redirect asks the store, not the server.
      setCopilotConnected(connected)
      if (left()) return
      if (connected) {
        // Already connected — skip the connect screen entirely.
        goto(success_redirect_url, { replaceState: true })
        return
      }
    } catch (e) {
      check_error = server_message(e) ?? "An unknown error occurred."
    }
    checking = false
  }

  onMount(() => {
    // A fresh OAuth callback (?code=...) must be handled by
    // ConnectKilnCopilotSteps — don't short-circuit it.
    const params = new URLSearchParams(window.location.search)
    if (params.has("code")) {
      checking = false
      return
    }
    check_connection()
  })
</script>

<AppPage
  {title}
  {subtitle}
  sub_subtitle="Read the Docs"
  sub_subtitle_link={docs_link}
  {breadcrumbs}
>
  <!-- Centred in a viewport-relative area, so the card sits mid-screen on
    large monitors and still fits above the fold on short windows. -->
  <div class="flex flex-col items-center justify-center min-h-[60vh] py-4">
    {#if checking}
      <span class="loading loading-spinner loading-lg"></span>
    {:else}
      <div
        class="flex flex-col w-full max-w-[400px] border border-base-300 rounded-2xl bg-base-100 px-6 shadow-lg py-8 md:py-12"
      >
        {#if check_error}
          <h1 class="text-xl font-medium flex-none text-center">
            Couldn't Check Your Login
          </h1>
          <p class="text-error text-center mx-8 my-4 text-sm">{check_error}</p>
          <button
            class="btn btn-primary btn-wide mx-auto"
            on:click={check_connection}
          >
            Retry
          </button>
        {:else}
          <ConnectKilnCopilotSteps
            onSuccess={() => (connect_success = true)}
            showCheckmark={connect_success}
          />
          {#if connect_success}
            <button
              class="btn btn-primary mt-4 btn-wide mx-auto"
              on:click={proceed}
            >
              Continue
            </button>
          {/if}
        {/if}
      </div>
    {/if}
  </div>
</AppPage>
