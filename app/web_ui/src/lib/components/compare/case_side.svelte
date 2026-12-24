<script lang="ts">
  import type { LoadState } from "$lib/stores/latest_loader"
  import type { EvalRunWithTrace } from "$lib/types"
  import Output from "$lib/ui/output.svelte"
  import ChatTrace from "$lib/ui/trace/chat_trace.svelte"
  import {
    is_trace_missing,
    parse_conversation,
    TRACE_MISSING_MESSAGE,
  } from "$lib/utils/eval_run_trace"
  import { judge_reasoning } from "$lib/utils/eval_types/judge_reasoning"
  import LoadError from "./load_error.svelte"

  export let side: "baseline" | "candidate"
  export let project_id: string
  export let name: string
  /** What this side scored on the case. */
  export let result: string
  export let run: LoadState<EvalRunWithTrace>
  export let on_retry: () => void

  // Beside each other, both sides share the rows of the dialog's grid, so
  // their conversations start at the same height.
  const column_class = {
    baseline: "min-[900px]:col-start-1",
    candidate: "min-[900px]:col-start-2",
  }
  $: column = column_class[side]

  $: conversation = run.data && parse_conversation(run.data)
  $: reasoning =
    run.data && judge_reasoning(run.data.eval_run.intermediate_outputs)
</script>

<section
  class="min-w-0 min-[900px]:contents"
  aria-label={name}
  aria-busy={run.loading}
>
  <!-- Covers every row, because a head can only stay in view within its own
       part of the grid. The first row has the same height. -->
  <div
    class="sticky top-0 z-10 flex h-12 min-w-0 items-center gap-4 self-start border-b bg-base-100 min-[900px]:row-span-3 min-[900px]:row-start-1 {column}"
  >
    <div class="min-w-0 flex-1 truncate" title={name}>
      <span class="font-medium">{name}</span>
      {#if side === "baseline"}
        <span class="text-gray-500">(baseline)</span>
      {/if}
    </div>
    <div class="font-medium">{result}</div>
  </div>

  {#if run.data}
    <div class="min-w-0 min-[900px]:row-start-2 {column}">
      {#if reasoning}
        <div class="pt-4">
          <h4 class="mb-1 text-sm font-medium">Judge's Reasoning</h4>
          <div class="whitespace-pre-wrap break-words text-sm">{reasoning}</div>
        </div>
      {/if}
    </div>
    <div
      class="flex min-w-0 flex-col gap-6 pb-6 pt-6 min-[900px]:row-start-3 {column}"
    >
      {#if is_trace_missing(run.data)}
        <div>
          <h4 class="mb-2 text-sm font-medium">Conversation</h4>
          <div class="text-sm text-gray-500">{TRACE_MISSING_MESSAGE}</div>
        </div>
      {:else if conversation}
        <div>
          <h4 class="mb-2 text-sm font-medium">Conversation</h4>
          <ChatTrace trace={conversation} {project_id} narrow={true} />
        </div>
      {:else}
        {#if run.data.input !== null}
          <div>
            <h4 class="mb-2 text-sm font-medium">Input</h4>
            <Output raw_output={run.data.input} />
          </div>
        {/if}
        <div>
          <h4 class="mb-2 text-sm font-medium">Output</h4>
          <Output raw_output={run.data.output ?? ""} />
        </div>
      {/if}
    </div>
  {:else}
    <div
      class="flex min-w-0 flex-col items-center gap-4 min-[900px]:row-span-2 min-[900px]:row-start-2 {run.error
        ? 'pb-6 pt-4'
        : 'justify-center py-12'} {column}"
    >
      {#if run.error}
        <LoadError
          title="Could not load this conversation."
          detail={run.error}
          {on_retry}
        />
      {:else}
        <div
          class="loading loading-spinner loading-lg"
          role="status"
          aria-label="Loading"
        ></div>
      {/if}
    </div>
  {/if}
</section>
