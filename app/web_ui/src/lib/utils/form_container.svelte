<script lang="ts">
  import { onDestroy, onMount, setContext, tick } from "svelte"
  import { createEventDispatcher } from "svelte"
  import { KilnError } from "./error_handlers"
  import { beforeNavigate } from "$app/navigation"
  import { isMacOS } from "./platform"

  const id = "form_container_" + Math.random().toString(36)

  type FormElementValidator = {
    run_validator: () => void
  }

  const formElements: FormElementValidator[] = []

  function registerFormElement(validator: FormElementValidator) {
    formElements.push(validator)
    return () => {
      const index = formElements.indexOf(validator)
      if (index > -1) {
        formElements.splice(index, 1)
      }
    }
  }

  setContext("form_container", {
    registerFormElement,
  })

  export let primary: boolean = true
  export let submit_label: string = "Submit"
  export let warn_before_unload: boolean = false
  export let error: KilnError | null = null
  export let submitting = false
  export let saved = false
  export let keyboard_submit = true
  export let submit_visible = true
  export let submit_disabled = false
  export let submit_data_tip: string | undefined = undefined
  export let gap: number = 6
  export let focus_on_mount = true
  export let compact_button = false
  export let submitting_status: string = ""
  // Optional class applied to the wrapper around the submit button when the
  // `submit_left` slot is filled. Use this to give the action row a styled
  // footer (e.g. grey background, padding) so it reads as a single unit.
  export let submit_row_class: string = ""
  $: ui_saved_indicator = update_ui_saved_indicator(saved)

  function update_ui_saved_indicator(saved: boolean): boolean {
    // Turn off the UI indicator after a short delay
    if (saved) {
      setTimeout(() => {
        ui_saved_indicator = false
      }, 3000)
    }
    return saved
  }

  let focus_timeout: ReturnType<typeof setTimeout> | undefined
  onDestroy(() => clearTimeout(focus_timeout))

  function focus_field(field: string) {
    clearTimeout(focus_timeout)
    // Async as the forms validation is also trying to set focus and we want to win
    focus_timeout = setTimeout(() => {
      document.getElementById(field)?.focus()
    }, 10)
  }

  async function trigger_validation() {
    formElements.forEach((element) => {
      element.run_validator()
    })
  }

  function first_error() {
    const form = document.getElementById(id)
    if (form) {
      const errorElement = form.querySelector(".input-error, .textarea-error")
      if (errorElement instanceof HTMLElement) {
        return errorElement
      }
    }
    return null
  }

  let has_validation_errors = false

  function focus_first_error() {
    const firstError = first_error()
    if (firstError) {
      focus_field(firstError.id)
    }
    has_validation_errors = firstError !== null
  }

  const dispatch = createEventDispatcher()

  export async function validate_only(): Promise<boolean> {
    await trigger_validation()
    // Flush Svelte DOM updates so error classes (e.g. input-error) are
    // rendered before we query the DOM for validation indicators.
    await tick()
    const firstError = first_error()
    if (firstError) {
      has_validation_errors = true
      focus_field(firstError.id)
      return false
    }
    has_validation_errors = false
    return true
  }

  export async function validate_and_submit() {
    const valid = await validate_only()
    if (valid) {
      // No errors, submit. The wrapper should handle the event
      submitting = true
      dispatch("submit")
    }
  }

  // A closed dialog stays in the page, so its form is still there.
  function in_closed_dialog(form: HTMLElement | null) {
    return form?.closest("dialog")?.open === false
  }

  onMount(() => {
    // focus first form element
    const form = document.getElementById(id)
    if (form && focus_on_mount) {
      const inputs = form.querySelectorAll<HTMLElement>(
        "input, textarea, select",
      )
      Array.from(inputs)
        .find((input) => !in_closed_dialog(input))
        ?.focus()
    }

    // Prevent losing data on refresh/navigation, without confirmation
    window.addEventListener("beforeunload", handleBeforeUnload)
    return () => {
      window.removeEventListener("beforeunload", handleBeforeUnload)
    }
  })
  // Handle browser reload/close: warn if there are unsaved changes
  function handleBeforeUnload(event: BeforeUnloadEvent) {
    // the wrapper should bind something to warn_before_unload
    if (warn_before_unload) {
      event.preventDefault()
    }
  }
  // Handle Svelte navigation: warn if there are unsaved changes
  beforeNavigate((navigation) => {
    // check for same URL. Don't want to warn if just changing query params
    if (
      navigation?.to?.url?.pathname &&
      navigation?.to?.url?.pathname === navigation?.from?.url?.pathname
    ) {
      return
    }
    if (warn_before_unload) {
      if (
        !confirm(
          "You have unsaved changes which will be lost if you leave.\n\n" +
            "Press Cancel to stay, OK to leave.",
        )
      ) {
        navigation.cancel()
      }
    }
  })

  function handleKeydown(event: KeyboardEvent) {
    if (!keyboard_submit || !submit_visible) {
      return
    }
    // Command+Enter (Mac) or Ctrl+Enter (Windows/Linux)
    if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
      const form = document.getElementById(id)
      const behind_dialog =
        !form?.closest("dialog") && document.querySelector("dialog[open]")
      if (in_closed_dialog(form) || behind_dialog) {
        return
      }
      event.preventDefault()
      if (!submitting && !submit_disabled && !event.repeat) {
        validate_and_submit()
      }
    }
  }

  function handleFormSubmit(event: SubmitEvent) {
    // Always prevent native form submission - we handle submission via the custom event dispatch in validate_and_submit()
    // Without this all buttons on the form will submit by default.
    event.preventDefault()
  }
</script>

<svelte:window on:keydown={handleKeydown} />

<form class="flex flex-col gap-{gap} w-full" {id} on:submit={handleFormSubmit}>
  <slot />

  <div class="flex flex-col gap-2 {compact_button ? 'items-end' : ''}">
    {#if has_validation_errors}
      <div class="text-sm text-center text-error">
        <button class="link" on:click={() => focus_first_error()}
          >Please correct the errors above</button
        >
      </div>
    {/if}
    {#if error}
      {#each error.getErrorMessages() as error_line}
        <div class="text-sm text-center text-error">
          {error_line}
        </div>
      {/each}
    {/if}
    {#if $$slots.submit_left}
      <!-- Footer-style row: the parent provided content (e.g. compact run
           options tiles) that should sit visually next to the submit button
           on the same horizontal plane. submit_row_class lets the parent
           apply backgrounds/padding to read as a single action bar. -->
      <!-- self-stretch overrides the column's items-end alignment so the
           submit row spans the full width and can host the slot content on
           the left. Errors above remain shrink-to-fit + right-aligned. -->
      <div
        class="flex flex-row flex-wrap items-center gap-3 self-stretch w-full {submit_row_class}"
      >
        <div class="flex-1 min-w-0">
          <slot name="submit_left" />
        </div>
        <div
          class={submit_data_tip ? "tooltip tooltip-top" : ""}
          data-tip={submit_data_tip}
        >
          <button
            type="submit"
            class="relative btn {primary
              ? 'btn-primary'
              : ''} {ui_saved_indicator ? 'btn-success' : ''} {submit_visible
              ? ''
              : 'hidden'} min-w-64 px-12"
            on:click={validate_and_submit}
            disabled={submitting || submit_disabled}
          >
            {#if ui_saved_indicator}
              ✔ Saved
            {:else if !submitting}
              {submit_label}
              <span
                class="absolute opacity-80 right-4 text-xs font-light {keyboard_submit
                  ? ''
                  : 'hidden'}"
              >
                {#if isMacOS()}
                  <span class="tracking-widest">⌘↵</span>
                {:else}
                  <span>ctrl ↵</span>
                {/if}
              </span>
            {:else}
              <span class="loading loading-spinner loading-md"></span>
              {#if submitting_status}
                <span class="truncate max-w-48">{submitting_status}</span>
              {/if}
            {/if}
          </button>
        </div>
      </div>
    {:else}
      <div
        class="{submit_data_tip ? 'tooltip tooltip-top' : ''} {compact_button
          ? ''
          : 'w-full'}"
        data-tip={submit_data_tip}
      >
        <button
          type="submit"
          class="relative btn {primary ? 'btn-primary' : ''} {ui_saved_indicator
            ? 'btn-success'
            : ''} {submit_visible ? '' : 'hidden'} {compact_button
            ? 'min-w-64 px-12'
            : 'w-full'}"
          on:click={validate_and_submit}
          disabled={submitting || submit_disabled}
        >
          {#if ui_saved_indicator}
            ✔ Saved
          {:else if !submitting}
            {submit_label}
            <span
              class="absolute opacity-80 right-4 text-xs font-light {keyboard_submit
                ? ''
                : 'hidden'}"
            >
              {#if isMacOS()}
                <span class="tracking-widest">⌘↵</span>
              {:else}
                <span>ctrl ↵</span>
              {/if}
            </span>
          {:else}
            <span class="loading loading-spinner loading-md"></span>
            {#if submitting_status}
              <span class="truncate max-w-48">{submitting_status}</span>
            {/if}
          {/if}
        </button>
      </div>
    {/if}
  </div>
</form>
