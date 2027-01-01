<script lang="ts">
  import type { OptionGroup } from "$lib/ui/fancy_select_types"
  import type { Eval, Priority } from "$lib/types"
  import { formatPriority } from "$lib/utils/formatters"
  import { tick } from "svelte"
  import EditableFieldBase from "./editable_field_base.svelte"

  // Priority lives on the eval (the server resolves legacy spec-backed evals
  // on read, so `priority` is always concrete here despite the nullable type).
  export let evaluator: Eval
  export let options: OptionGroup[]
  export let aria_label: string = "Priority"
  /** Once a returned promise settles, the field shows the eval's own priority: the
   *  change may have failed, or the field may have moved on to another eval. */
  export let onUpdate: (
    evaluator: Eval,
    value: Priority,
  ) => void | Promise<void>
  export let compact: boolean = false
  export let onOpen: (() => void) | undefined = undefined

  let baseComponent: EditableFieldBase<Priority>
  let currentValue: Priority = evaluator.priority ?? 1
  let lastSyncedValue: Priority = currentValue

  $: {
    const evaluator_priority = evaluator.priority ?? 1
    if (evaluator_priority !== lastSyncedValue) {
      lastSyncedValue = evaluator_priority
      currentValue = evaluator_priority
      baseComponent?.setPendingComplete()
    }
  }

  $: if (currentValue !== lastSyncedValue && baseComponent) {
    baseComponent.triggerUpdate()
  }

  async function update(target: Eval, value: Priority) {
    const update_ended = onUpdate(target, value)
    if (!update_ended) return
    await update_ended
    await tick()
    currentValue = lastSyncedValue
  }

  export function close() {
    baseComponent?.close()
  }
</script>

<EditableFieldBase
  bind:this={baseComponent}
  {evaluator}
  bind:currentValue
  {options}
  {aria_label}
  formatDisplay={formatPriority}
  onUpdate={update}
  dropdownWidth="w-24"
  {compact}
  {onOpen}
/>
