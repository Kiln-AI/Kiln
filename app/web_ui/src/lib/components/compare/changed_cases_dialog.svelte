<script lang="ts">
  import { tick } from "svelte"
  import {
    get_changed_case_counts,
    get_changed_cases,
    type ScorePair,
  } from "$lib/api/changed_cases_api"
  import PeekDialog from "$lib/components/peek_dialog.svelte"
  import { create_case_set_runs } from "$lib/stores/case_set_runs"
  import { get_job_errors } from "$lib/stores/jobs_api"
  import { create_latest_loader } from "$lib/stores/latest_loader"
  import type {
    ChangedCase,
    ChangedCaseCounts,
    TaskRunConfig,
  } from "$lib/types"
  import Dialog from "$lib/ui/dialog.svelte"
  import FancySelect from "$lib/ui/fancy_select.svelte"
  import type { OptionGroup } from "$lib/ui/fancy_select_types"
  import Warning from "$lib/ui/warning.svelte"
  import {
    case_set_key,
    case_set_run,
    failed_run_text,
    open_refusals,
    refusal_texts,
    run_problems,
    type CaseSet,
  } from "$lib/utils/compare/case_set_run"
  import {
    case_groups,
    case_set_notice,
    CASE_SET_LABELS,
    case_set_view,
    CASE_SETS,
    n_changed,
    result_text,
    score_text,
    set_note,
    to_run_text,
    unlisted_text,
    type ChangedResult,
  } from "$lib/utils/compare/changed_cases"
  import type { EvalSplitName } from "$lib/utils/eval_splits"
  import CaseDialog from "./case_dialog.svelte"
  import CaseSetNotice from "./case_set_notice.svelte"
  import CaseSetProgress from "./case_set_progress.svelte"
  import ChangeArrow from "./change_arrow.svelte"
  import ChangedCasesTable from "./changed_cases_table.svelte"
  import LoadError from "./load_error.svelte"

  export let project_id: string
  export let task_id: string
  export let run_configs: TaskRunConfig[]
  /** The set shown. Test only after the warning was accepted. */
  export let split: EvalSplitName
  export let test_set_accepted: boolean
  /** The scores on the page are the test set's, so it needs newer ones. */
  export let on_test_set_run: (run_config_ids: string[]) => void

  /** What was clicked, as it was then. */
  let shown: { result: ChangedResult; pair: ScorePair } | null = null
  let is_open = false

  let dialog: Dialog | null = null
  let peek_dialog: PeekDialog | null = null
  let run_dialog: Dialog | null = null
  let case_dialog: CaseDialog | null = null
  let set_picker: FancySelect | null = null

  const all_counts = create_latest_loader<ChangedCaseCounts[]>()
  const cases = create_latest_loader<ChangedCase[]>()
  const runs = create_case_set_runs(project_id, on_set_finished)
  /** The sets whose old counts are out of date, while the counts reload. */
  let finished_splits: EvalSplitName[] = []

  export function show(result: ChangedResult, baseline_id: string) {
    const { row, candidate_id } = result
    if (!row.eval_config_id) return
    const pair: ScorePair = {
      project_id,
      task_id,
      eval_id: row.eval_id,
      eval_config_id: row.eval_config_id,
      score_key: row.score_key,
      baseline_id,
      candidate_id,
    }
    shown = { result, pair }
    is_open = true
    cases_key = null
    runs.watch(CASE_SETS.map((name) => case_set(pair, name)))
    load_counts(pair)
    dialog?.show()
  }

  function on_close() {
    is_open = false
    all_counts.cancel()
    cases.cancel()
  }

  function load_counts(pair: ScorePair, options = {}) {
    all_counts.load((signal) => get_changed_case_counts(pair, signal), options)
  }

  function load_cases(pair: ScorePair, split: EvalSplitName) {
    cases.load((signal) => get_changed_cases(pair, split, signal))
  }

  function case_set(pair: ScorePair, split: EvalSplitName): CaseSet {
    const { score_key: _, ...ids } = pair
    return { ...ids, split }
  }

  function on_set_finished(set: CaseSet) {
    const { baseline_id, candidate_id, split } = set
    if (
      is_open &&
      shown &&
      case_set_key(case_set(shown.pair, split)) === case_set_key(set)
    ) {
      finished_splits = $all_counts.loading
        ? [...finished_splits, split]
        : [split]
      load_counts(shown.pair, { keep_data: true })
    }
    if (split === "test") on_test_set_run([baseline_id, candidate_id])
  }

  $: names = shown
    ? {
        baseline: config_name(run_configs, shown.pair.baseline_id),
        candidate: config_name(run_configs, shown.pair.candidate_id),
      }
    : { baseline: "", candidate: "" }
  // In sentences and column heads, nothing else tells two equal names apart.
  $: distinct_names =
    names.baseline === names.candidate
      ? { ...names, baseline: `${names.baseline} (baseline)` }
      : names

  function config_name(run_configs: TaskRunConfig[], id: string): string {
    return run_configs.find((config) => config.id === id)?.name ?? id
  }

  $: set = shown && case_set(shown.pair, split)
  $: set_counts = counts_of($all_counts.data, split)
  $: launch = set ? $runs.launches[case_set_key(set)] : undefined
  $: run =
    set && set_counts ? case_set_run(set, $runs.jobs, launch, set_counts) : null
  $: view = case_set_view(
    set_counts,
    run,
    $all_counts.loading && finished_splits.includes(split),
  )
  $: name_of = (run_config_id: string) =>
    run_config_id === shown?.pair.baseline_id
      ? distinct_names.baseline
      : distinct_names.candidate
  /** The run configs with cases left to run. */
  $: ids_to_run =
    set && set_counts
      ? [
          ...(set_counts.n_baseline_to_run > 0 ? [set.baseline_id] : []),
          ...(set_counts.n_candidate_to_run > 0 ? [set.candidate_id] : []),
        ]
      : []
  $: refusals = set ? open_refusals(set, $runs.jobs, launch, ids_to_run) : []
  $: run_errors = run?.errors ?? []
  $: could_not_run = view === "not_run" && run_errors.length > 0
  $: problems = [
    // Otherwise the notice says it.
    ...(could_not_run ? [] : run_problems(run_errors)),
    ...refusal_texts(refusals, name_of),
  ]

  // A job says why it stopped, but only how many of its cases failed.
  const case_error = create_latest_loader<string | null>()
  $: unexplained_job_id =
    could_not_run && run_errors.every(({ failure }) => failure === null)
      ? run_errors[0].job_id
      : null
  $: if (unexplained_job_id) load_case_error(unexplained_job_id)

  function load_case_error(job_id: string) {
    case_error.load(async () => {
      const [first] = await get_job_errors(job_id)
      return first?.error_message ?? null
    })
  }

  function counts_of(
    all: ChangedCaseCounts[] | null,
    split: EvalSplitName,
  ): ChangedCaseCounts | null {
    return all?.find((counts) => counts.split === split) ?? null
  }

  // A string, so that a reload that finds the same counts for this set doesn't
  // load its cases again.
  let cases_key: string | null = null
  $: if (shown && view === "changed") {
    show_cases(shown.pair, split, JSON.stringify(set_counts))
  }

  function show_cases(pair: ScorePair, split: EvalSplitName, key: string) {
    if (key === cases_key) return
    cases_key = key
    load_cases(pair, split)
  }

  $: groups =
    shown && $cases.data
      ? case_groups(
          $cases.data,
          shown.result.row.score_type,
          shown.result.change,
        )
      : []
  $: listed_cases = groups.flatMap((group) => group.cases)

  $: set_options = [
    {
      options: CASE_SETS.map((name) => ({
        label: CASE_SET_LABELS[name],
        value: name,
        badge: note_of(name, $all_counts.data, $runs, shown?.pair),
      })),
    },
  ] satisfies OptionGroup[]

  function note_of(
    name: EvalSplitName,
    all: ChangedCaseCounts[] | null,
    { jobs, launches }: typeof $runs,
    pair: ScorePair | undefined,
  ): string | undefined {
    const counts = counts_of(all, name)
    if (!counts || !pair) return undefined
    const set = case_set(pair, name)
    const launch = launches[case_set_key(set)]
    return set_note(counts, case_set_run(set, jobs, launch, counts).status)
  }

  $: other_sets = CASE_SETS.flatMap((name) => {
    const counts = counts_of($all_counts.data, name)
    return name !== split && counts && n_changed(counts) > 0
      ? [{ name, n: n_changed(counts) }]
      : []
  })

  let picked_split = split
  $: picked_split = split

  function choose_set(name: EvalSplitName) {
    // The button that was clicked goes away with the old set.
    set_picker?.focus()
    if (name === "test" && !test_set_accepted) {
      // The dropdown already says Test, which has to be accepted first.
      picked_split = split
      peek_dialog?.show()
    } else {
      split = name
    }
  }

  function accept_test_set() {
    test_set_accepted = true
    split = "test"
  }

  function start_run(): boolean {
    if (set) runs.start(set, ids_to_run)
    return true
  }

  async function on_run_dialog_close() {
    await tick()
    // The button that asked for the run is gone once it starts.
    if (view === "running") set_picker?.focus()
  }

  $: notice =
    set_counts &&
    case_set_notice(
      view,
      set_counts,
      distinct_names,
      could_not_run
        ? failed_run_text(
            run_errors,
            $case_error.data,
            set_counts.dataset_size,
            name_of,
          )
        : null,
    )
  $: can_run =
    ids_to_run.length > 0 && (view === "not_run" || problems.length > 0)
  $: run_label =
    run_errors.length > 0 ? "Run Again" : `Run ${CASE_SET_LABELS[split]} Cases`
</script>

<Dialog
  bind:this={dialog}
  title={shown?.result.title ?? ""}
  width="wide"
  scroll_content={true}
  on:close={on_close}
>
  <div slot="subtitle">
    {#if shown}
      {@const { result, pair } = shown}
      {@const is_better = result.change === "better"}
      <span class="mr-1 inline-block align-middle">
        <ChangeArrow change={result.change} />
      </span>
      <span
        class="font-medium {is_better
          ? 'text-compare-better-dark'
          : 'text-compare-worse-dark'}"
        >{is_better ? "Improved" : "Regressed"}</span
      >
      {result_text(result.row, pair.baseline_id, pair.candidate_id)}
    {/if}
  </div>

  {#if shown}
    <div class="flex min-h-0 flex-col gap-6">
      <div class="flex flex-wrap items-center gap-x-4 gap-y-2">
        <div
          class="w-32"
          on:change={() => {
            if (picked_split !== split) choose_set(picked_split)
          }}
        >
          <FancySelect
            bind:this={set_picker}
            aria_label="Set"
            selected_prefix="Set:"
            options={set_options}
            bind:selected={picked_split}
            select_class="select-sm"
          />
        </div>
        {#if set_counts && split !== "test" && (view === "changed" || view === "no_changes")}
          <div class="text-sm">
            {score_text(
              set_counts,
              shown.result.row.score_type,
              distinct_names,
            )}
          </div>
        {/if}
      </div>

      {#if view === "changed" && problems.length > 0}
        <div class="flex items-center justify-between gap-4">
          <!-- Scrolls a very long error, which would push out the cases. -->
          <div
            class="flex max-h-24 flex-col gap-2 overflow-y-auto [overflow-wrap:anywhere]"
          >
            {#each problems as problem}
              <Warning warning_message={problem} />
            {/each}
          </div>
          {#if can_run}
            <button
              type="button"
              class="btn btn-sm"
              on:click={() => run_dialog?.show()}
            >
              {run_label}
            </button>
          {/if}
        </div>
      {/if}

      <!-- Reaches the dialog's edges, for the scrollbar. -->
      <div class="-mx-6 -mb-6 min-h-0 overflow-y-auto px-6 pb-6">
        <div class="flex flex-col gap-6">
          {#if $all_counts.error || (view === "changed" && $cases.error)}
            <div
              class="flex min-h-64 flex-col items-center justify-center gap-4"
            >
              <LoadError
                title="Could not load the cases."
                detail={$all_counts.error ?? $cases.error ?? ""}
                on_retry={() => {
                  if (!shown) return
                  if ($all_counts.error) load_counts(shown.pair)
                  else load_cases(shown.pair, split)
                }}
              />
            </div>
          {:else if view === "loading" || (view === "changed" && !$cases.data)}
            <div class="flex min-h-64 items-center justify-center">
              <div
                class="loading loading-spinner loading-lg"
                role="status"
                aria-label="Loading"
              ></div>
            </div>
          {:else if view === "changed" && set_counts}
            {#each groups as group (group.direction)}
              <ChangedCasesTable
                {group}
                score_type={shown.result.row.score_type}
                names={distinct_names}
                shows_output={listed_cases.some(
                  (listed) => listed.snippet_source === "output",
                )}
                on:open={(event) =>
                  case_dialog?.show(
                    listed_cases,
                    listed_cases.indexOf(group.cases[event.detail.index]),
                  )}
              />
            {/each}
            {#if unlisted_text(set_counts)}
              <div class="text-sm text-gray-500">
                {unlisted_text(set_counts)}
              </div>
            {/if}
          {:else if view === "running" && run}
            {#key split}
              <CaseSetProgress {split} {run} {problems} />
            {/key}
          {:else if notice}
            <CaseSetNotice
              title={notice.title}
              description={notice.description}
              is_error={notice.is_error}
              {problems}
            >
              {#each other_sets as { name, n } (name)}
                <button
                  type="button"
                  class="btn btn-mid w-56"
                  on:click={() => choose_set(name)}
                >
                  Show {CASE_SET_LABELS[name]} Cases - {n}
                </button>
              {/each}
              {#if can_run}
                <button
                  type="button"
                  class="btn btn-mid w-56"
                  on:click={() => run_dialog?.show()}
                >
                  {run_label}
                </button>
              {/if}
            </CaseSetNotice>
          {/if}
        </div>
      </div>
    </div>

    <!-- Inside this dialog, so that the buttons of closed ones can't be
         focused. -->
    <PeekDialog
      bind:this={peek_dialog}
      suggest_train={true}
      on_accept={accept_test_set}
    />

    <Dialog
      bind:this={run_dialog}
      title="Run Eval"
      on:close={on_run_dialog_close}
      action_buttons={[
        { label: "Cancel", isCancel: true },
        { label: "Run Eval", isPrimary: true, action: start_run },
      ]}
    >
      <div class="mt-4 flex flex-col gap-2 font-light">
        <div>Run this eval on the "{split}" set?</div>
        {#if set_counts}
          <div>{to_run_text(set_counts, distinct_names)}</div>
        {/if}
        <Warning
          warning_color="warning"
          warning_message="This may use considerable compute/credits."
          inline={true}
        />
      </div>
    </Dialog>

    <CaseDialog
      bind:this={case_dialog}
      pair={shown.pair}
      score_type={shown.result.row.score_type}
      {names}
      source={`${shown.result.title} · ${CASE_SET_LABELS[split]}`}
    />
  {/if}
</Dialog>
