<script lang="ts">
  import { invalidate_eval_tags } from "$lib/stores/eval_tag_store"
  import type { Eval } from "$lib/types"
  import TagPicker from "$lib/ui/tag_picker.svelte"
  import { createKilnError, type KilnError } from "$lib/utils/error_handlers"
  import { updateEvalTags } from "./spec_utils"

  export let project_id: string
  export let task_id: string
  // Null for a spec that has no eval: tags are saved on the eval, so they're
  // read only.
  export let eval_id: string | null
  export let tags: string[]
  export let onUpdate: (updated: Eval) => void

  let error: KilnError | null = null
  // Each save sends the whole list, so a second edit has to wait for the first
  // one's tags. Otherwise it would undo that edit.
  let saving = false

  async function save_tags(new_tags: string[]) {
    if (!eval_id) return
    error = null
    saving = true
    try {
      const updated = await updateEvalTags(
        project_id,
        task_id,
        eval_id,
        new_tags,
      )
      invalidate_eval_tags(task_id)
      onUpdate(updated)
    } catch (e) {
      error = createKilnError(e)
    } finally {
      saving = false
    }
  }
</script>

<div class="flex flex-col gap-4">
  <!-- "Eval Tags", not "Tags": these pages also show the dataset tags that pick
       an eval's items. -->
  <div class="text-xl font-bold">Eval Tags</div>
  {#if error}
    <div class="text-error text-sm">{error.getMessage()}</div>
  {/if}
  <TagPicker
    {tags}
    tag_type="eval"
    {project_id}
    {task_id}
    disabled={!eval_id || saving}
    on:tags_changed={(event) => save_tags(event.detail.current)}
  />
</div>
