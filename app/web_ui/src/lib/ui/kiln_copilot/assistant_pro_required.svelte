<script lang="ts">
  import Intro from "$lib/ui/intro.svelte"
  import { CONNECT_AGENT_HREF } from "./connect_agent_hint.svelte"

  /** Stacks the two choices at every window width, for the side panel and the dialog. */
  export let compact: boolean = false

  // Narrow enough that both texts take two lines, which lines up the buttons
  // when the choices are side by side.
  const text_class = "mx-auto max-w-56 text-center text-balance"
</script>

<div
  class="flex flex-col overflow-y-auto py-3 {compact
    ? 'flex-1 min-h-0 min-w-0'
    : 'min-h-[60vh]'}"
>
  <div
    class="m-auto grid grid-cols-[minmax(0,300px)] gap-5 {compact
      ? ''
      : 'lg:grid-cols-[minmax(0,300px)_auto_minmax(0,300px)] lg:gap-10'}"
  >
    <Intro
      title="Connect Your Agent"
      action_buttons={[
        {
          label: "Connect MCP",
          href: CONNECT_AGENT_HREF,
          is_primary: true,
          is_outlined: true,
        },
      ]}
    >
      <div slot="icon" class="flex h-10 items-center gap-4">
        <img class="size-8" src="/images/claude.svg" alt="Claude" />
        <img class="size-8" src="/images/openai.svg" alt="Codex" />
        <img class="h-[30px] w-6" src="/images/opencode.svg" alt="OpenCode" />
      </div>
      <p slot="description" class={text_class}>
        Let Claude or Codex optimize agents with Kiln.
      </p>
    </Intro>
    <div
      class="divider my-0 text-sm font-light text-gray-500 {compact
        ? ''
        : 'lg:divider-horizontal lg:mx-0'}"
    >
      or
    </div>
    <Intro
      title="Kiln Assistant"
      action_buttons={[
        {
          label: "Log In to Kiln",
          href: "/assistant/pro_auth",
          is_primary: true,
          is_outlined: true,
        },
      ]}
    >
      <div slot="icon" class="flex h-10 items-center">
        <img class="w-16" src="/images/chat_icon.svg" alt="" />
      </div>
      <p slot="description" class={text_class}>
        Use Kiln's assistant in app, to build and optimize.
      </p>
    </Intro>
  </div>
</div>
