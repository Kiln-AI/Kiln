<script lang="ts">
  // The screen that sends a build back to planning: every planned item
  // dropped when Kiln checked it against the OpenEnv server, or so many that
  // what's left can't make a useful eval. No reasons list and no review:
  // Refine Plan plans again with the drops in hand. When on_back_to_plan is
  // set, Back to Plan returns to the same plan, to change the generation
  // settings and run it again without paying for a new plan.
  import Intro from "$lib/ui/intro.svelte"
  import ExclaimCircleIcon from "$lib/ui/icons/exclaim_circle_icon.svelte"
  import { drops_refine_text, type PlannedNoun } from "./grounding_flow"

  export let dropped: number
  export let planned: number
  export let noun: PlannedNoun
  // How many cases fit, when known (see drops_refine_text).
  export let fit: number | null = null
  export let on_refine_plan: () => void
  export let on_back_to_plan: (() => void) | null = null

  $: action_buttons = [
    ...(on_back_to_plan
      ? [{ label: "Back to Plan", onClick: on_back_to_plan, is_primary: false }]
      : []),
    { label: "Refine Plan", onClick: on_refine_plan, is_primary: true },
  ]
</script>

<div class="flex justify-center mt-[10vh]">
  <Intro
    title={dropped >= planned || fit === 0
      ? "None of the Plan Fit"
      : "Most of the Plan Didn't Fit"}
    description_paragraphs={[drops_refine_text(dropped, planned, noun, fit)]}
    {action_buttons}
  >
    <div slot="icon" class="h-12 w-12 text-warning">
      <ExclaimCircleIcon />
    </div>
  </Intro>
</div>
