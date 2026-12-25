<script lang="ts">
  import AppPage from "../../../../../../../../app_page.svelte"
  import Dialog from "$lib/ui/dialog.svelte"
  import type {
    EvalRunResult,
    Eval,
    EvalConfig,
    EvalRunWithTrace,
    TaskRunConfig,
    Trace,
  } from "$lib/types"
  import ChatTrace from "$lib/ui/trace/chat_trace.svelte"
  import { isKilnAgentRunConfig } from "$lib/types"
  import { client } from "$lib/api_client"
  import { getEvalRunJudgeTrace } from "$lib/api/v2_eval_api"
  import { KilnError, createKilnError } from "$lib/utils/error_handlers"
  import { onMount, tick } from "svelte"
  import { page } from "$app/stores"
  import { replaceState } from "$app/navigation"
  import { string_to_json_key } from "$lib/utils/json_schema_editor/json_schema_templates"
  import { eval_split_filter_id } from "$lib/utils/eval_splits"
  import {
    eval_config_to_ui_name,
    eval_config_to_detailed_ui_name,
    score_display_name,
  } from "$lib/utils/formatters"
  import {
    getV2TypeFromEvalConfig,
    getV2EvalTypeMetadata,
  } from "$lib/utils/eval_types/registry"
  import {
    get_task_composite_id,
    model_info,
    load_model_info,
    model_name,
    provider_name_from_id,
    prompt_name_from_id,
    load_available_models,
  } from "$lib/stores"
  import {
    prompts_by_task_composite_id,
    load_task_prompts,
  } from "$lib/stores/prompts_store"
  import PeekDialog from "$lib/components/peek_dialog.svelte"
  import OutputTypeTablePreview from "$lib/components/output_type_table_preview.svelte"
  import { judge_reasoning } from "$lib/utils/eval_types/judge_reasoning"
  import {
    is_trace_missing,
    parse_conversation,
    TRACE_MISSING_MESSAGE,
  } from "$lib/utils/eval_run_trace"
  import {
    dialog_link_from_hash,
    dialog_link_hash,
    type DialogLink,
    type LinkedDialog,
  } from "./dialog_link"

  import { agentInfo } from "$lib/agent"
  $: project_id = $page.params.project_id!
  $: task_id = $page.params.task_id!
  $: eval_id = $page.params.eval_id!
  $: eval_config_id = $page.params.eval_config_id!
  $: run_config_id = $page.params.run_config_id!
  $: agentInfo.set({
    name: "Eval Run Result",
    description: `Eval run result for eval ID ${eval_id}, eval config ID ${eval_config_id}, run config ID ${run_config_id} in project ID ${project_id}, task ID ${task_id}. Shows individual eval run outputs and scores.`,
  })

  let results: EvalRunResult | null = null
  let results_error: KilnError | null = null
  let results_loading = true
  let peek_dialog: PeekDialog | null = null
  let thinking_dialog: Dialog | null = null
  let displayed_result: EvalRunWithTrace | null = null

  let trace_dialog: Dialog | null = null
  let displayed_trace: Trace | null = null

  let reasoning_dialog: Dialog | null = null
  let displayed_reasoning: string | null = null

  // Keyed on the row object, so a reload of results drops the old entries.
  const parsed_traces = new WeakMap<EvalRunWithTrace, Trace | null>()

  // The row's conversation, or null when it has none we can render as one. Null
  // sends the row down the untouched Input/Output path.
  function parsed_trace(result: EvalRunWithTrace): Trace | null {
    const cached = parsed_traces.get(result)
    if (cached !== undefined) {
      return cached
    }
    const trace = parse_conversation(result)
    parsed_traces.set(result, trace)
    return trace
  }

  // The row's preview text. Falls back to the row's input when the conversation
  // has no plain-text user message; a row with neither renders only the link.
  function first_user_message(trace: Trace, fallback: string | null): string {
    for (const message of trace) {
      if (
        message.role === "user" &&
        "content" in message &&
        typeof message.content === "string" &&
        message.content
      ) {
        return message.content
      }
    }
    return fallback ?? ""
  }

  // Whether any row actually reads as a conversation. The column header and the
  // shared trace dialog both hinge on this, so a page whose rows all fall back
  // to the flat view renders exactly as it always has. `parsed_trace` memoizes
  // per row, so re-running this on a results change is cheap.
  $: has_conversation_row = !!results?.results.some((result) =>
    parsed_trace(result),
  )

  // Nothing from the test set is on the page until the user asks for it.
  let test_set_accepted = false

  // The row dialog the URL asks for. It waits for the test set to be accepted
  // and the results to load, then clears.
  let linked_dialog: DialogLink | null = null

  onMount(() => {
    linked_dialog = dialog_link_from_hash(window.location.hash)
    peek_dialog?.show()
  })

  // A hash change on this page (a pasted link, Back, Forward) does not remount
  // it. The page's own replaceState calls never fire hashchange.
  function follow_dialog_link() {
    linked_dialog = dialog_link_from_hash(window.location.hash)
    if (!linked_dialog) {
      trace_dialog?.close()
      reasoning_dialog?.close()
    }
  }

  $: if (linked_dialog && !results_loading && test_set_accepted) {
    open_linked_dialog(linked_dialog)
  }

  // Shows the dialog the link names and closes the other one.
  async function open_linked_dialog({ dialog, eval_run_id }: DialogLink) {
    linked_dialog = null
    const linked_result = results?.results.find(
      (result) => result.eval_run.id === eval_run_id,
    )
    const trace =
      linked_result && dialog === "trace" ? parsed_trace(linked_result) : null
    const reasoning =
      linked_result && dialog === "reasoning"
        ? judge_reasoning(linked_result.eval_run.intermediate_outputs)
        : null
    if (trace) {
      displayed_trace = trace
      // The trace dialog only mounts once a conversation row exists.
      await tick()
      trace_dialog?.show()
    } else {
      trace_dialog?.close()
    }
    if (reasoning) {
      displayed_reasoning = reasoning
      reasoning_dialog?.show()
    } else {
      reasoning_dialog?.close()
    }
  }

  function open_trace(result: EvalRunWithTrace, trace: Trace) {
    displayed_trace = trace
    trace_dialog?.show()
    write_dialog_link("trace", result)
  }

  function open_reasoning(result: EvalRunWithTrace) {
    displayed_reasoning = judge_reasoning(result.eval_run.intermediate_outputs)
    reasoning_dialog?.show()
    write_dialog_link("reasoning", result)
  }

  function write_dialog_link(dialog: LinkedDialog, result: EvalRunWithTrace) {
    if (result.eval_run.id) {
      replaceState(
        dialog_link_hash({ dialog, eval_run_id: result.eval_run.id }),
        {},
      )
    }
  }

  // A dialog's close event can land after a hash change has already linked the
  // URL to the other dialog. That link names the dialog now showing, so it stays.
  function clear_dialog_link(dialog: LinkedDialog) {
    if (dialog_link_from_hash(window.location.hash)?.dialog === dialog) {
      replaceState(window.location.pathname + window.location.search, {})
    }
  }

  $: if (project_id && task_id && eval_id && eval_config_id && run_config_id) {
    load_all(project_id, task_id, eval_id, eval_config_id, run_config_id)
  }

  async function load_all(
    req_project_id: string,
    req_task_id: string,
    req_eval_id: string,
    req_eval_config_id: string,
    req_run_config_id: string,
  ) {
    await tick()
    load_model_info()
    load_task_prompts(req_project_id, req_task_id)
    load_available_models()
    get_evals(
      req_project_id,
      req_task_id,
      req_eval_id,
      req_eval_config_id,
      req_run_config_id,
    )
  }

  async function get_evals(
    req_project_id: string,
    req_task_id: string,
    req_eval_id: string,
    req_eval_config_id: string,
    req_run_config_id: string,
  ) {
    try {
      results = null
      results_error = null
      results_loading = true
      const { data, error } = await client.GET(
        "/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}/eval_config/{eval_config_id}/run_config/{run_config_id}/results",
        {
          params: {
            path: {
              project_id: req_project_id,
              task_id: req_task_id,
              eval_id: req_eval_id,
              eval_config_id: req_eval_config_id,
              run_config_id: req_run_config_id,
            },
            // This page renders the eval's test split; train and val are not
            // surfaced in the UI.
            query: { split: "test" },
          },
        },
      )
      if (
        req_project_id !== project_id ||
        req_task_id !== task_id ||
        req_eval_id !== eval_id ||
        req_eval_config_id !== eval_config_id ||
        req_run_config_id !== run_config_id
      )
        return
      if (error) {
        throw error
      }
      results = data
    } catch (error) {
      if (
        req_project_id !== project_id ||
        req_task_id !== task_id ||
        req_eval_id !== eval_id ||
        req_eval_config_id !== eval_config_id ||
        req_run_config_id !== run_config_id
      )
        return
      results_error = createKilnError(error)
    } finally {
      if (
        req_project_id === project_id &&
        req_task_id === task_id &&
        req_eval_id === eval_id &&
        req_eval_config_id === eval_config_id &&
        req_run_config_id === run_config_id
      ) {
        results_loading = false
      }
    }
  }

  function get_run_config_properties(
    run_config: TaskRunConfig | null,
    evaluator: Eval | null,
  ): Record<string, string> {
    if (!run_config || !evaluator) {
      return {}
    }
    const base: Record<string, string> = {
      "Run Configuration Name": run_config.name,
    }
    const test_filter_id = eval_split_filter_id(evaluator, "test")
    if (test_filter_id) {
      base["Task Inputs From Dataset"] = test_filter_id
    }
    if (!isKilnAgentRunConfig(run_config.run_config_properties)) {
      return {
        ...base,
        Type: "MCP Tool (No Agent)",
      }
    }

    return {
      ...base,
      Model: model_name(
        run_config.run_config_properties.model_name,
        $model_info,
      ),
      Provider: provider_name_from_id(
        run_config.run_config_properties.model_provider_name,
      ),
      Prompt: prompt_name_from_id(
        run_config.run_config_properties.prompt_id,
        $prompts_by_task_composite_id[
          get_task_composite_id(project_id, task_id)
        ] ?? null,
      ),
    }
  }

  function get_eval_properties(
    evaluator: Eval | null,
    eval_config: EvalConfig | null,
  ): Record<string, string> {
    if (!evaluator || !eval_config) {
      return {}
    }
    if (eval_config.config_type === "v2") {
      return {
        "Judge Name": eval_config.name,
        "Judge Type": eval_config_to_detailed_ui_name(eval_config),
      }
    }
    return {
      "Judge Name": eval_config.name,
      "Judge Algorithm": eval_config_to_ui_name(eval_config.config_type),
      "Judge Model": model_name(
        eval_config.model_name ?? undefined,
        $model_info,
      ),
      "Model Provider": provider_name_from_id(eval_config.model_provider ?? ""),
    }
  }

  $: is_v2_config = results?.eval_config?.config_type === "v2"

  function judge_trace_loader(
    result: EvalRunWithTrace,
  ): (() => Promise<Trace | null>) | null {
    const eval_run_id = result.eval_run.id
    if (!result.has_judge_trace || !eval_run_id) {
      return null
    }
    return () =>
      getEvalRunJudgeTrace(
        project_id,
        task_id,
        eval_id,
        eval_config_id,
        eval_run_id,
      )
  }

  $: score_labels = Object.fromEntries(
    (results?.eval.output_scores || []).map((score) => [
      string_to_json_key(score.name),
      score_display_name(score),
    ]),
  )

  $: v2_result_component = (() => {
    if (!results?.eval_config) return null
    const v2type = getV2TypeFromEvalConfig(results.eval_config)
    if (!v2type) return null
    return getV2EvalTypeMetadata(v2type).resultRendererComponent
  })()
</script>

<AppPage
  title="Eval Results"
  subtitle="Evaluating a task run configuration with a judge."
>
  {#if results_loading}
    <div class="w-full min-h-[50vh] flex justify-center items-center">
      <div class="loading loading-spinner loading-lg"></div>
    </div>
  {:else if results_error}
    <div
      class="w-full min-h-[50vh] flex flex-col justify-center items-center gap-2"
    >
      <div class="font-medium">Error Loading Eval Results</div>
      <div class="text-error text-sm">
        {results_error.getMessage() || "An unknown error occurred"}
      </div>
    </div>
  {:else if results && results.results.length === 0}
    <div
      class="w-full min-h-[50vh] flex flex-col justify-center items-center gap-2"
    >
      <div class="font-medium">Eval Results Empty</div>
      <div class="text-error text-sm">
        No results found for this run config.
      </div>
    </div>
  {:else if results}
    <div class="flex flex-col xl:flex-row gap-8 xl:gap-16 mb-8">
      <div class="grow basis-1/2">
        <div class="text-xl font-bold">Task Run Config</div>
        <div class="text-sm text-gray-500 mb-4">
          How the task outputs were generated.
        </div>
        <div
          class="grid grid-cols-[auto,1fr] gap-y-2 gap-x-4 text-sm 2xl:text-base"
        >
          {#each Object.entries(get_run_config_properties(results.run_config, results.eval)) as [prop_name, prop_value]}
            <div class="flex items-center">{prop_name}</div>
            <div class="flex items-center text-gray-500 overflow-x-hidden">
              {prop_value}
            </div>
          {/each}
        </div>
      </div>
      <div class="grow basis-1/2">
        <div class="text-xl font-bold">Judge</div>
        <div class="text-sm text-gray-500 mb-4">
          The judge used to evaluate the task outputs.
        </div>
        <div
          class="grid grid-cols-[auto,1fr] gap-y-2 gap-x-4 text-sm 2xl:text-base"
        >
          {#each Object.entries(get_eval_properties(results.eval, results.eval_config)) as [prop_name, prop_value]}
            <div class="flex items-center">{prop_name}</div>
            <div class="flex items-center text-gray-500 overflow-x-hidden">
              {prop_value}
            </div>
          {/each}
        </div>
      </div>
    </div>
    <div class="overflow-x-auto rounded-lg border">
      <table class="table">
        <thead>
          <tr>
            {#if has_conversation_row}
              <th>Interaction</th>
            {:else}
              <th>Input & Output</th>
            {/if}
            {#if !is_v2_config}
              <th>Thinking</th>
            {/if}
            {#if is_v2_config && v2_result_component}
              <!-- Without a share of its own, a long interaction takes the
                   whole row and wraps each result line a word at a time. -->
              <th class="w-2/5">Result</th>
            {:else}
              {#each results.eval.output_scores as score}
                <th class="text-center">
                  {score_display_name(score)}
                  {#if score.type}
                    <OutputTypeTablePreview output_score_type={score.type} />
                  {/if}
                </th>
              {/each}
            {/if}
          </tr>
        </thead>
        <tbody>
          {#each test_set_accepted ? results.results : [] as result}
            <!-- A row reads as a conversation when it carries one we can
                 render, whatever the task's turn mode: a single-turn run
                 records a transcript too, tool calls and all. -->
            {@const row_trace = parsed_trace(result)}
            <tr>
              <td>
                {#if row_trace}
                  <!-- The first user message stands in for the row, and the
                       full conversation opens in a dialog. -->
                  <!-- Input, then reference answer, mirroring the flat view's
                       reading order below. -->
                  <div class="min-w-[280px] flex flex-col gap-3">
                    <div class="line-clamp-3 whitespace-pre-line">
                      {first_user_message(row_trace, result.input)}
                    </div>
                    {#if result.eval_run.reference_answer}
                      <div>
                        <div class="font-medium">Reference Answer:</div>
                        <div>
                          {result.eval_run.reference_answer}
                        </div>
                      </div>
                    {/if}
                    <div>
                      <!-- Same quiet-link affordance the builder's claim cards
                           use to open their trace modal. -->
                      <button
                        type="button"
                        class="text-xs text-primary hover:underline"
                        on:click={() => open_trace(result, row_trace)}
                      >
                        View Full Trace
                      </button>
                    </div>
                  </div>
                {:else}
                  <div class="font-medium">Input:</div>
                  <div>
                    <!-- Nullable: a skipped run whose dataset item is gone.
                         Svelte stringifies null to "null". -->
                    {result.input ?? ""}
                  </div>
                  {#if result.eval_run.reference_answer}
                    <div class="font-medium mt-4">Reference Answer:</div>
                    <div>
                      {result.eval_run.reference_answer}
                    </div>
                  {/if}
                  <div class="font-medium mt-4">Output:</div>
                  <div>
                    {#if is_trace_missing(result)}
                      <!-- Said rather than left blank, which would look like
                           an empty output. The input above may still resolve
                           from the dataset item. -->
                      <div class="text-sm text-gray-500">
                        {TRACE_MISSING_MESSAGE}
                      </div>
                    {:else}
                      {result.output ?? ""}
                    {/if}
                  </div>
                {/if}
              </td>
              {#if !is_v2_config}
                <td>
                  {#if result.eval_run.intermediate_outputs?.reasoning || result.eval_run.intermediate_outputs?.chain_of_thought}
                    <div class="max-w-[600px] min-w-[200px]">
                      <div class="max-h-[140px] overflow-y-hidden relative">
                        {result.eval_run.intermediate_outputs?.reasoning ||
                          result.eval_run.intermediate_outputs
                            ?.chain_of_thought ||
                          "N/A"}
                        <div class="absolute bottom-0 left-0 w-full">
                          <div
                            class="h-36 bg-gradient-to-t from-white to-transparent"
                          ></div>
                          <div
                            class="text-center bg-white font-medium font-sm text-gray-500"
                          >
                            <button
                              class="text-gray-500"
                              on:click={() => {
                                displayed_result = result
                                thinking_dialog?.show()
                              }}
                            >
                              See all
                            </button>
                          </div>
                        </div>
                      </div>
                    </div>
                  {:else}
                    N/A
                  {/if}
                </td>
              {/if}
              {#if is_v2_config && v2_result_component}
                <td>
                  <svelte:component
                    this={v2_result_component}
                    scores={result.eval_run.scores}
                    {score_labels}
                    skipped_reason={result.eval_run.skipped_reason ?? null}
                    skipped_detail={result.eval_run.skipped_detail ?? null}
                    eval_config={results.eval_config}
                    intermediate_outputs={result.eval_run
                      .intermediate_outputs ?? null}
                    load_judge_trace={judge_trace_loader(result)}
                    on_view_reasoning={() => open_reasoning(result)}
                  />
                </td>
              {:else}
                {#each results.eval.output_scores as score}
                  {@const score_value =
                    result.eval_run.scores[string_to_json_key(score.name)]}
                  <td class="text-center">
                    {score_value != null ? score_value.toFixed(2) : "N/A"}
                  </td>
                {/each}
              {/if}
            </tr>
          {:else}
            <!-- For someone who cancels with no page to go back to. -->
            <tr>
              <td colspan="100">
                <div class="flex flex-col items-center gap-4 py-12">
                  <div class="font-medium">The test cases are hidden</div>
                  <button
                    type="button"
                    class="btn btn-mid"
                    on:click={() => peek_dialog?.show()}
                  >
                    Show Test Cases
                  </button>
                </div>
              </td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
  {/if}
</AppPage>

<svelte:window on:hashchange={follow_dialog_link} />

<PeekDialog
  bind:this={peek_dialog}
  on_accept={() => (test_set_accepted = true)}
  on_cancel={() => window.history.back()}
/>

<Dialog bind:this={thinking_dialog} title="Thinking Output">
  <div class="font-light text-sm whitespace-pre-wrap">
    {displayed_result?.eval_run.intermediate_outputs?.reasoning ||
      displayed_result?.eval_run.intermediate_outputs?.chain_of_thought ||
      "N/A"}
  </div>
</Dialog>

<!-- One shared dialog for every row's judge reasoning, so the URL can name the
     row it shows. -->
<Dialog
  bind:this={reasoning_dialog}
  title="Judge Reasoning"
  on:close={() => clear_dialog_link("reasoning")}
>
  <div class="font-light text-sm whitespace-pre-wrap">
    {displayed_reasoning}
  </div>
</Dialog>

{#if has_conversation_row}
  <!-- One shared dialog for every row: `displayed_trace` picks the row, and
       every open assigns it fresh. -->
  <Dialog
    bind:this={trace_dialog}
    title="Trace"
    width="extra_wide"
    on:close={() => clear_dialog_link("trace")}
  >
    {#if displayed_trace}
      <ChatTrace trace={displayed_trace} {project_id} />
    {/if}
  </Dialog>
{/if}
