<script lang="ts">
  import { createEventDispatcher } from "svelte"
  import type { Task } from "$lib/types"
  import CloseIcon from "$lib/ui/icons/close_icon.svelte"
  import SavedRunConfigsDropdown from "$lib/ui/run_config_component/saved_run_configs_dropdown.svelte"
  import FormElement from "$lib/utils/form_element.svelte"

  export let project_id: string
  /** Null while it loads, when the selector is blank. */
  export let task: Task | null
  export let label: string
  /** Leaves the label to screen readers. */
  export let hide_label: boolean = false
  /** Read once. Remount with a new key to set another value. */
  export let run_config_id: string | null
  export let in_use_run_config_ids: string[]
  export let open_on_mount: boolean = false
  export let removable: boolean = false

  const dispatch = createEventDispatcher<{
    pick: { run_config_id: string }
    create: void
    remove: void
  }>()

  // A no-break space, which keeps the selector as high as with a name in it.
  const BLANK = "\u00a0"
  const CREATE_OPTION = "__create_new_run_config__"

  let picked = run_config_id
  $: on_picked(picked)
  $: select_class = `select-sm ${picked ? "" : "text-gray-500"} ${
    removable ? "relative rounded-r-none focus:z-10" : ""
  }`

  function on_picked(picked: string | null) {
    if (picked === CREATE_OPTION) {
      dispatch("create")
    } else if (picked && picked !== run_config_id) {
      dispatch("pick", { run_config_id: picked })
    }
  }
</script>

<div
  class="flex items-end {removable
    ? 'max-w-56 flex-grow basis-52'
    : 'w-48 min-w-0'}"
>
  <div class="min-w-0 flex-1">
    {#if task}
      <SavedRunConfigsDropdown
        title={label}
        light_label={true}
        {hide_label}
        empty_label="Select run config"
        {project_id}
        current_task={task}
        bind:selected_run_config_id={picked}
        run_page={false}
        auto_select_default={false}
        {in_use_run_config_ids}
        {open_on_mount}
        {select_class}
      />
    {:else}
      <FormElement
        {label}
        light_label={true}
        {hide_label}
        inputType="fancy_select"
        id="run_config"
        value={null}
        empty_label={BLANK}
        {select_class}
      />
    {/if}
  </div>
  {#if removable}
    <div class="tooltip tooltip-bottom" data-tip="Remove candidate">
      <button
        type="button"
        class="btn btn-square btn-sm -ml-px rounded-l-none border-base-content/20 bg-base-100 text-gray-500 shadow-none"
        aria-label={`Remove ${label}`}
        on:click={() => dispatch("remove")}
      >
        <span class="h-4 w-4"><CloseIcon /></span>
      </button>
    </div>
  {/if}
</div>
