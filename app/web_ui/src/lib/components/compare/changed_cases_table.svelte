<script lang="ts">
  import { createEventDispatcher } from "svelte"
  import type { TaskOutputRatingType } from "$lib/types"
  import {
    case_result,
    type CaseGroup,
    type SideNames,
  } from "$lib/utils/compare/changed_cases"
  import ChangeArrow from "./change_arrow.svelte"

  export let group: CaseGroup
  export let score_type: TaskOutputRatingType
  export let names: SideNames
  /** Whether the last column has the candidate's output, not its reasoning. */
  export let shows_output: boolean

  const dispatch = createEventDispatcher<{ open: { index: number } }>()

  const head_class = "border-b bg-gray-50 text-sm font-medium text-base-content"
  const name_class = "line-clamp-2 hyphens-auto whitespace-normal break-words"

  // A result needs little room, and so does a name this short above it.
  const MAX_SHORT_NAME_LENGTH = 4
  $: has_short_name = names.candidate.length <= MAX_SHORT_NAME_LENGTH

  $: snippet_heading = shows_output
    ? `Output from ${names.candidate}`
    : `Judge's reasoning for ${names.candidate}`

  function open(event: MouseEvent, index: number) {
    // Focus comes back to this row when the case is closed, wherever on the
    // row the click was.
    const row = event.currentTarget as HTMLElement
    row.querySelector("button")?.focus()
    dispatch("open", { index })
  }
</script>

<section>
  <h4 class="mb-2 font-medium">{group.title}</h4>
  <div class="overflow-x-auto rounded-lg border">
    <!-- Fixed columns, so the two groups line up. -->
    <table class="table min-w-[640px] table-fixed">
      <colgroup>
        <col class={has_short_name ? "w-[38%]" : "w-[33%]"} />
        <col class="w-[7%]" />
        <col class="w-[3%]" />
        <col class={has_short_name ? "w-[7%]" : "w-[12%]"} />
        <col class="w-[41%]" />
        <col class="w-[4%]" />
      </colgroup>
      <!-- The arrow and the chevron have no heading, which leaves more room for
           long names. -->
      <thead>
        <tr>
          <th scope="col" class={head_class}>Case</th>
          <th scope="col" colspan="2" class="{head_class} pl-2 pr-0">
            <div class={name_class} title={names.baseline}>
              {names.baseline}
            </div>
          </th>
          <th scope="col" class="{head_class} pl-2 pr-0">
            <div class={name_class} title={names.candidate}>
              {names.candidate}
            </div>
          </th>
          <th scope="col" colspan="2" class={head_class}>
            <div class={name_class} title={snippet_heading}>
              {snippet_heading}
            </div>
          </th>
        </tr>
      </thead>
      <tbody>
        {#each group.cases as changed_case, index}
          <!-- The keyboard uses the button inside, whose click also lands here. -->
          <!-- svelte-ignore a11y-click-events-have-key-events -->
          <tr
            class="cursor-pointer hover:bg-gray-50"
            on:click={(event) => open(event, index)}
          >
            <td>
              <button
                type="button"
                class="line-clamp-2 w-full break-words text-left"
              >
                {changed_case.input || "No input saved"}
              </button>
            </td>
            <td class="pl-2 pr-0">
              {case_result(score_type, changed_case.baseline_score)}
            </td>
            <td class="px-0">
              <span class="flex justify-center">
                <ChangeArrow change={changed_case.direction} />
              </span>
              <span class="sr-only">{changed_case.direction}</span>
            </td>
            <td class="pl-2 pr-0">
              {case_result(score_type, changed_case.candidate_score)}
            </td>
            <td class="pr-2">
              <div class="line-clamp-2 break-words text-gray-500">
                {changed_case.snippet ?? ""}
              </div>
            </td>
            <td class="pl-0 text-gray-500">
              <svg
                class="ml-auto h-3 w-3"
                viewBox="0 0 12 12"
                fill="none"
                stroke="currentColor"
                stroke-width="1.5"
                stroke-linecap="round"
                stroke-linejoin="round"
                aria-hidden="true"
              >
                <path d="M4 2l4 4-4 4" />
              </svg>
            </td>
          </tr>
        {/each}
      </tbody>
    </table>
  </div>
</section>
