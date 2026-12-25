<script lang="ts">
  import { createEventDispatcher } from "svelte"
  import Collapse from "$lib/ui/collapse.svelte"
  import Dialog from "$lib/ui/dialog.svelte"
  import { client } from "$lib/api_client"
  import {
    load_default_run_config_scores,
    type DefaultRunConfigScores,
  } from "$lib/api/default_run_config_scores"
  import { target_label } from "$lib/utils/compare/target"
  import {
    draft_error,
    draft_target,
    start_target_drafts,
    target_changes,
    type TargetDraft,
  } from "$lib/utils/compare/target_draft"
  import { createKilnError, type KilnError } from "$lib/utils/error_handlers"
  import type { Eval } from "$lib/types"
  import ScoreTargetEditor from "./score_target_editor.svelte"

  const dispatch = createEventDispatcher<{ saved: Eval }>()

  let dialog: Dialog | null = null
  let editor: ScoreTargetEditor | null = null
  let eval_path: {
    project_id: string
    task_id: string
    eval_id: string
  } | null = null
  let eval_name = ""
  let n_test_cases: number | null = null
  let drafts: TargetDraft[] = []
  let open_score_key: string | null = null
  let default_run_config: DefaultRunConfigScores | null = null
  let saving = false
  let error: KilnError | null = null
  // Each show() bumps this; a response from an earlier opening is ignored.
  let show_id = 0

  $: changes = target_changes(drafts)
  $: can_save =
    Object.keys(changes).length > 0 &&
    !drafts.some((draft) => draft_error(draft))
  $: single_draft = drafts.length === 1 ? drafts[0] : null

  /** test_set_size is the number of cases in the eval's test set, or null when unknown. */
  export async function show(
    project_id: string,
    task_id: string,
    evaluator: Eval,
    test_set_size: number | null,
  ) {
    if (!evaluator.id) return
    const this_show_id = ++show_id
    eval_path = { project_id, task_id, eval_id: evaluator.id }
    eval_name = evaluator.name
    n_test_cases = test_set_size
    drafts = start_target_drafts(evaluator.output_scores)
    open_score_key = drafts[0]?.score_key ?? null
    default_run_config = null
    saving = false
    error = null
    dialog?.show()

    try {
      const loaded = await load_default_run_config_scores(
        project_id,
        task_id,
        evaluator.id,
      )
      if (this_show_id === show_id) default_run_config = loaded
    } catch (e) {
      // Only the mark on the slider needs it.
      console.warn("Failed to load the default run config's scores", e)
    }
  }

  async function save() {
    if (!eval_path) return
    const this_show_id = show_id
    saving = true
    error = null
    try {
      const { data, error: patch_error } = await client.PATCH(
        "/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}",
        {
          params: { path: eval_path },
          body: { output_score_targets: changes },
        },
      )
      if (patch_error) throw patch_error
      dispatch("saved", data)
      if (this_show_id === show_id) dialog?.close()
    } catch (e) {
      if (this_show_id === show_id) error = createKilnError(e)
    } finally {
      if (this_show_id === show_id) saving = false
    }
  }

  function mark_of(
    draft: TargetDraft,
    run_config: DefaultRunConfigScores | null,
  ): { name: string; score: number } | null {
    const score = run_config?.scores[draft.score_key]
    return !run_config || score === undefined
      ? null
      : { name: run_config.run_config_name, score }
  }

  function closed_text(draft: TargetDraft): string {
    if (draft.unreadable === "kept") return "Can't be read"
    if (draft_error(draft)) return "Not a valid target"
    const target = draft_target(draft)
    return target ? target_label(target) : "None"
  }

  // The dialog's own handling of a failed action would replace the edits with the error,
  // so the click starts the save and leaves the dialog open.
  function start_save(): boolean {
    save()
    return false
  }
</script>

<Dialog
  bind:this={dialog}
  title="Set target"
  subtitle={eval_name}
  action_buttons={[
    { label: "Cancel", isCancel: true },
    {
      label: "Save",
      isPrimary: true,
      disabled: !can_save,
      loading: saving,
      action: start_save,
    },
  ]}
>
  <p class="text-sm text-gray-500">
    Optional. Set a target if you want Kiln to flag this eval when it is below a
    threshold.
  </p>
  <div class="mt-6">
    {#if single_draft}
      <ScoreTargetEditor
        bind:this={editor}
        bind:draft={drafts[0]}
        {n_test_cases}
        default_run_config={mark_of(single_draft, default_run_config)}
      />
    {:else if drafts.length === 2}
      <div class="flex flex-col gap-6">
        {#each drafts as draft (draft.score_key)}
          <ScoreTargetEditor
            bind:draft
            {n_test_cases}
            default_run_config={mark_of(draft, default_run_config)}
            show_score_name={true}
            show_remove={true}
          />
        {/each}
      </div>
    {:else}
      <div class="flex flex-col gap-2">
        {#each drafts as draft (draft.score_key)}
          {@const is_open = draft.score_key === open_score_key}
          <Collapse
            title={is_open
              ? draft.score_name
              : `${draft.score_name}: ${closed_text(draft)}`}
            open={is_open}
            outlined={true}
            on:change={() =>
              (open_score_key = is_open ? null : draft.score_key)}
          >
            <ScoreTargetEditor
              bind:draft
              {n_test_cases}
              default_run_config={mark_of(draft, default_run_config)}
              show_remove={true}
            />
          </Collapse>
        {/each}
      </div>
    {/if}
  </div>
  {#if error}
    <div class="mt-4 text-sm text-error" role="alert">
      {error.getMessage()}
    </div>
  {/if}
  <svelte:fragment slot="actions_left">
    {#if single_draft && single_draft.unreadable !== "kept" && single_draft.text.trim() !== ""}
      <button
        type="button"
        class="link text-sm text-gray-500"
        on:click={() => editor?.clear()}
      >
        Remove target
      </button>
    {/if}
  </svelte:fragment>
</Dialog>
