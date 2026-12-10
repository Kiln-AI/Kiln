<script lang="ts">
  // The failures behind a dataset stop, one expandable row per stage (see
  // group_case_failures). A single group opens on its own. The provider's
  // message is third-party text, so it renders in an Output.
  import Dialog from "$lib/ui/dialog.svelte"
  import Collapse from "$lib/ui/collapse.svelte"
  import Output from "$lib/ui/output.svelte"
  import Warning from "$lib/ui/warning.svelte"
  import type { FailureGroup } from "./plan_flow"

  let dialog: Dialog | null = null
  let groups: FailureGroup[] = []

  export function show(failure_groups: FailureGroup[]): void {
    groups = failure_groups
    dialog?.show()
  }

  function case_label(case_numbers: number[]): string {
    return `${case_numbers.length === 1 ? "Case" : "Cases"} ${case_numbers.join(", ")}`
  }
</script>

<Dialog
  bind:this={dialog}
  title="Error Details"
  width="wide"
  action_buttons={[{ label: "Close", isCancel: true }]}
>
  <div class="flex flex-col gap-4">
    <div class="flex flex-col gap-2">
      {#each groups as group}
        <Collapse
          title={group.title}
          badge={group.badge}
          badge_position="right"
          open={groups.length === 1}
        >
          <div class="flex flex-col gap-4">
            {#each group.errors as error}
              <div class="flex flex-col gap-1">
                {#if error.case_numbers.length > 0}
                  <div class="text-sm text-gray-500">
                    {case_label(error.case_numbers)}
                  </div>
                {/if}
                <Output raw_output={error.message} show_border />
              </div>
            {/each}
          </div>
        </Collapse>
      {/each}
    </div>
    <Warning
      warning_message="Recoverable errors, like rate limits and timeouts, were retried before failing."
      warning_color="gray"
      warning_icon="info"
    />
  </div>
</Dialog>
