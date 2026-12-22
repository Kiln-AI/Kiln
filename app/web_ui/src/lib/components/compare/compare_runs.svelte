<script context="module" lang="ts">
  import type { EvalRunState } from "$lib/components/run_eval_button.svelte"

  /** One eval on one run config, with the judge that scores it. */
  export type CompareRun = {
    eval_id: string
    run_config_id: string
    eval_config_id: string | null
  }

  /** How each run started from the table is going, by `run_key`. */
  export type RunStates = Record<string, EvalRunState | undefined>

  export function run_key(eval_id: string, run_config_id: string): string {
    return `${eval_id}::${run_config_id}`
  }
</script>

<script lang="ts">
  import { createEventDispatcher, tick } from "svelte"
  import RunEval from "$lib/components/run_eval.svelte"

  export let project_id: string
  export let task_id: string
  export let on_run_complete: (run_config_id: string) => void
  export let states: RunStates = {}

  /** `close` is when the dialog that shows a run closes. */
  const dispatch = createEventDispatcher<{ close: void }>()

  let runs: Record<string, CompareRun> = {}
  let controls: Record<string, RunEval | null> = {}

  /** Asks to start a run, or shows the one that was already started. */
  export async function open(run: CompareRun) {
    const key = run_key(run.eval_id, run.run_config_id)
    runs[key] = run
    await tick()
    controls[key]?.open()
  }
</script>

<!-- Kept apart from the rows, which come and go as sections open and close. -->
{#each Object.entries(runs) as [key, run] (key)}
  <RunEval
    bind:this={controls[key]}
    bind:eval_state={states[key]}
    show_button={false}
    eval_type="run_config"
    {project_id}
    {task_id}
    eval_id={run.eval_id}
    run_config_ids={[run.run_config_id]}
    current_eval_config_id={run.eval_config_id}
    on_run_complete={() => on_run_complete(run.run_config_id)}
    on:close={() => dispatch("close")}
  />
{/each}
