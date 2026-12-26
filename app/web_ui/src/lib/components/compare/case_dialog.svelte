<script lang="ts">
  import {
    get_eval_run_result,
    type ScorePair,
  } from "$lib/api/changed_cases_api"
  import { create_latest_loader } from "$lib/stores/latest_loader"
  import type {
    ChangedCase,
    EvalRunWithTrace,
    TaskOutputRatingType,
  } from "$lib/types"
  import Dialog from "$lib/ui/dialog.svelte"
  import { case_result, type SideNames } from "$lib/utils/compare/changed_cases"
  import CaseSide from "./case_side.svelte"

  export let pair: ScorePair
  export let score_type: TaskOutputRatingType
  export let names: SideNames
  /** Where the cases are from, such as "Follows refund policy · Train". */
  export let source: string

  const baseline_run = create_latest_loader<EvalRunWithTrace>()
  const candidate_run = create_latest_loader<EvalRunWithTrace>()

  let dialog: Dialog | null = null
  let content: HTMLElement | null = null
  let cases: ChangedCase[] = []
  let index = 0

  $: changed_case = cases[index] ?? null
  $: title = changed_case?.input?.trim() || `Case ${index + 1}`

  /** Opens one of `cases`, which Previous and Next then step through. */
  export function show(list: ChangedCase[], start: number) {
    cases = list
    go_to(start)
    dialog?.show()
  }

  function go_to(next: number) {
    index = next
    content?.scrollTo?.({ top: 0 })
    load_baseline(cases[next])
    load_candidate(cases[next])
  }

  function load_baseline({ baseline_eval_run_id }: ChangedCase) {
    baseline_run.load((signal) =>
      get_eval_run_result(pair, baseline_eval_run_id, signal),
    )
  }

  function load_candidate({ candidate_eval_run_id }: ChangedCase) {
    candidate_run.load((signal) =>
      get_eval_run_result(pair, candidate_eval_run_id, signal),
    )
  }

  function step(by: number): boolean {
    go_to(index + by)
    // The dialog stays open.
    return false
  }

  function on_close() {
    baseline_run.cancel()
    candidate_run.cancel()
  }
</script>

<Dialog
  bind:this={dialog}
  {title}
  width="extra_wide"
  scroll_content={true}
  truncate_title={true}
  on:close={on_close}
  action_buttons={[
    {
      label: "Previous",
      disabled: index === 0,
      action: () => step(-1),
    },
    {
      label: "Next",
      disabled: index >= cases.length - 1,
      action: () => step(1),
    },
  ]}
>
  <div slot="subtitle" class="text-gray-500">
    {source} · Case {index + 1} of {cases.length}
  </div>

  <!-- One height for every case, so that Previous and Next stay under the
       pointer. It makes the dialog 960px tall, or less in a shorter window.
       Reaches the dialog's edges, for the scrollbar. -->
  <div
    bind:this={content}
    class="-mx-6 h-[48.75rem] overflow-y-auto border-b px-6"
  >
    <div
      class="min-h-full min-[900px]:grid min-[900px]:grid-cols-2 min-[900px]:grid-rows-[3rem_auto_1fr] min-[900px]:gap-x-9"
    >
      {#if changed_case}
        <CaseSide
          side="baseline"
          project_id={pair.project_id}
          name={names.baseline}
          result={case_result(score_type, changed_case.baseline_score)}
          run={$baseline_run}
          on_retry={() => load_baseline(changed_case)}
        />
        <CaseSide
          side="candidate"
          project_id={pair.project_id}
          name={names.candidate}
          result={case_result(score_type, changed_case.candidate_score)}
          run={$candidate_run}
          on_retry={() => load_candidate(changed_case)}
        />
      {/if}
    </div>
  </div>
</Dialog>
