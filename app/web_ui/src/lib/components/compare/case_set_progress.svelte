<script lang="ts">
  import { resume_job } from "$lib/stores/jobs_api"
  import type { CaseSetRun } from "$lib/utils/compare/case_set_run"
  import type { EvalSplitName } from "$lib/utils/eval_splits"
  import { createKilnError, type KilnError } from "$lib/utils/error_handlers"
  import CaseSetNotice from "./case_set_notice.svelte"

  export let split: EvalSplitName
  export let run: CaseSetRun
  export let problems: string[]

  let resuming = false
  let resume_error: KilnError | null = null

  $: is_paused = run.status === "paused"
  $: progress_text = `${run.n_done} of ${run.n_cases} cases done.`

  async function resume() {
    resuming = true
    resume_error = null
    try {
      await Promise.all(run.paused_job_ids.map(resume_job))
    } catch (e) {
      resume_error = createKilnError(e)
    } finally {
      resuming = false
    }
  }
</script>

<CaseSetNotice
  title={is_paused
    ? `The "${split}" set is paused`
    : `Running the "${split}" set`}
  description={is_paused
    ? progress_text
    : `${progress_text} You can close this and come back.`}
  problems={resume_error ? [...problems, resume_error.getMessage()] : problems}
>
  <progress
    class="progress progress-primary h-2 w-72 bg-base-200"
    value={run.n_done}
    max={run.n_cases}
    aria-label="Cases done"
  ></progress>
  {#if is_paused}
    <button
      type="button"
      class="btn btn-mid mt-4 w-56"
      disabled={resuming}
      on:click={resume}
    >
      Resume
    </button>
  {/if}
</CaseSetNotice>
