<script lang="ts">
  import { onDestroy } from "svelte"
  import Dialog from "./dialog.svelte"
  import { createKilnError } from "$lib/utils/error_handlers"
  import { base_url } from "$lib/api_client"
  import Warning from "./warning.svelte"

  export let name: string
  export let delete_url: string
  export let delete_message: string | undefined = undefined
  export let after_delete: (deleted_url: string) => void = () => {
    // The parent page can override this, but reload the page by default
    window.location.reload()
  }
  // Gets the error when the dialog, which shows it otherwise, was closed meanwhile
  // or asks about another item by now.
  export let on_unseen_error: ((error: unknown) => void) | null = null

  let open = false
  onDestroy(() => (open = false))

  async function delete_item(): Promise<boolean> {
    // The page can move on to another item before the server answers.
    const url = delete_url
    try {
      const response = await fetch(base_url + url, {
        method: "DELETE",
      })
      if (!response.ok) {
        let error_body: unknown
        try {
          error_body = await response.json()
        } catch (_) {
          throw new Error("Failed to delete.")
        }
        throw error_body
      }
      after_delete(url)
      return true
    } catch (e) {
      if (on_unseen_error && (!open || url !== delete_url)) {
        on_unseen_error(e)
        return false
      }
      throw createKilnError(e)
    }
  }

  let dialog: Dialog | null = null
  export function show() {
    open = true
    dialog?.show()
  }

  export function close() {
    dialog?.close()
  }
</script>

<Dialog
  title={"Delete " + name + "?"}
  bind:this={dialog}
  on:close={() => (open = false)}
  action_buttons={[
    {
      label: "Delete",
      asyncAction: delete_item,
      isError: true,
    },
  ]}
>
  <div class="mt-6 flex flex-col gap-4">
    {#if delete_message}
      <p>{delete_message}</p>
    {:else}
      <p>
        Are you sure you want to delete this {name}?
      </p>
    {/if}
    <Warning
      warning_message="This cannot be undone. We suggest backing up your project before deleting."
    />
  </div>
</Dialog>
