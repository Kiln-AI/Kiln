<script lang="ts">
  import { onDestroy } from "svelte"
  import { goto } from "$app/navigation"
  import { ui_state } from "$lib/stores"
  import Output from "$lib/ui/output.svelte"
  import Warning from "$lib/ui/warning.svelte"
  import { experiment_lineage_link } from "$lib/utils/link_builder"
  import ExperimentGraphic from "./experiment_graphic.svelte"
  import { tuner_commands } from "./tuner_commands"
  import type { EvalStep, TunerReadiness } from "./tuner_readiness"

  export let project_id: string
  export let task_id: string
  /** Null while the evals load. */
  export let readiness: TunerReadiness | null
  /** Whether Experiment Evolution has a line to draw. */
  export let has_evolution: boolean

  // TODO: open Harness Tuner's page on docs.kiln.app once there is one.
  const DOCS_URL =
    "https://github.com/Kiln-AI/Kiln/blob/main/app/harness-tuner/README.md"
  const COPIED_MS = 2000

  type Step = {
    title: string
    text: string
    done: boolean
    /** Set when the step is missing. */
    action?: { label: string; href?: string; on_click?: () => void }
  }

  // Run works on the selected task, which may not be this page's. That's why
  // this isn't a link: one opened in a new tab wouldn't select the task first.
  function run_task() {
    ui_state.update((state) => ({
      ...state,
      current_project_id: project_id,
      current_task_id: task_id,
    }))
    goto("/run")
  }

  function run_config_step({ start_from }: TunerReadiness): Step {
    const title = "Run Configuration"
    return start_from
      ? {
          title,
          text: `Starts from ${start_from.name}, your ${start_from.is_default ? "default" : "newest"}.`,
          done: true,
        }
      : {
          title,
          text: "Run your task once, then save the setup.",
          done: false,
          action: { label: "Run Task", on_click: run_task },
        }
  }

  $: evals_href = `/specs/${project_id}/${task_id}`
  let eval_steps: Record<EvalStep, Omit<Step, "title">>
  $: eval_steps = {
    ready: { text: "Uses the active evals of this task.", done: true },
    no_active_eval: {
      text: "Tells the tuner what good looks like.",
      done: false,
      action: {
        label: "Create Eval",
        href: `${evals_href}/select_template`,
      },
    },
    no_judge: {
      text: "None of your evals has a default judge.",
      done: false,
      action: { label: "Open Evals", href: evals_href },
    },
    unknown: {
      text: "Kiln couldn't check your evals. Harness Tuner checks them when it starts.",
      done: false,
    },
  }

  let steps: Step[]
  $: steps = readiness
    ? [
        run_config_step(readiness),
        { title: "Eval With a Judge", ...eval_steps[readiness.evals] },
      ]
    : []
  $: missing = steps.filter(({ action }) => action)
  $: title = [
    "Ready to Tune",
    "One Step Before You Can Tune",
    "Two Steps Before You Can Tune",
  ][missing.length]

  $: commands = tuner_commands(project_id, task_id)

  let copy_result: "copied" | "refused" | null = null
  let copied_timer: ReturnType<typeof setTimeout> | undefined
  onDestroy(() => clearTimeout(copied_timer))

  async function copy_commands() {
    clearTimeout(copied_timer)
    try {
      await navigator.clipboard.writeText(commands)
      copy_result = "copied"
      copied_timer = setTimeout(() => (copy_result = null), COPIED_MS)
    } catch {
      copy_result = "refused"
    }
  }
</script>

<div class="tuner">
  <div class="columns rounded-lg border">
    <div class="flex flex-col gap-8 p-8">
      <div>
        <h2 class="text-2xl font-medium">Kiln Harness Tuner</h2>
        <p class="mt-2 max-w-md text-base text-gray-500">
          Improves your agent for you. It tunes tools, prompts, skills, model
          and settings together, and checks each change against your evals.
        </p>
      </div>
      <div class="grow flex items-center">
        <ExperimentGraphic />
      </div>
      <div class="flex flex-wrap gap-3">
        <a class="btn btn-mid" href={DOCS_URL} target="_blank">Docs & Demo</a>
        {#if has_evolution}
          <a
            class="btn btn-mid"
            href={experiment_lineage_link(project_id, task_id)}
            >View Experiment Evolution</a
          >
        {/if}
      </div>
    </div>

    <div class="flex flex-col p-8">
      {#if !readiness}
        <div class="grow flex items-center justify-center">
          <div
            class="loading loading-spinner loading-lg"
            role="status"
            aria-label="Checking what's ready"
          ></div>
        </div>
      {:else}
        <h3 class="text-base font-medium">{title}</h3>
        <ol class="mt-4 flex flex-col gap-4">
          {#each steps as step, i}
            <li class="flex items-center gap-3">
              <div
                class="flex size-6 flex-none items-center justify-center rounded-full text-xs {step.done
                  ? 'bg-success text-success-content'
                  : 'border text-gray-500'}"
              >
                {#if step.done}
                  <svg
                    class="size-3.5"
                    viewBox="0 0 24 24"
                    xmlns="http://www.w3.org/2000/svg"
                    stroke-width="3"
                    stroke="currentColor"
                    fill="none"
                    role="img"
                    aria-label="Done"
                  >
                    <path
                      stroke-linecap="round"
                      stroke-linejoin="round"
                      d="M4.5 12.75l6 6 9-13.5"
                    />
                  </svg>
                {:else}
                  {i + 1}
                {/if}
              </div>
              <div class="min-w-0 grow text-sm">
                <div class="font-medium">{step.title}</div>
                <div class="break-words text-gray-500">{step.text}</div>
              </div>
              {#if step.action}
                {@const { label, href, on_click } = step.action}
                {@const button_class = `btn btn-sm flex-none ${step === missing[0] ? "btn-primary" : ""}`}
                {#if href}
                  <a class={button_class} {href}>{label}</a>
                {:else}
                  <button type="button" class={button_class} on:click={on_click}
                    >{label}</button
                  >
                {/if}
              {/if}
            </li>
          {/each}
        </ol>
        <div class="my-5 border-t"></div>
        {#if missing.length > 0}
          <p class="text-sm text-gray-500">
            Then you'll get a command to start tuning this task.
          </p>
        {:else}
          <div class="flex grow flex-col">
            <h4 class="mb-2 text-sm font-medium">Run in Your Terminal</h4>
            <Output raw_output={commands} hide_copy />
          </div>
          {#if copy_result === "refused"}
            <div class="mt-4">
              <Warning
                warning_message="Your browser didn't allow the copy. Select the commands and copy them yourself."
              />
            </div>
          {/if}
          <button
            type="button"
            class="btn btn-mid btn-primary mt-4 w-full"
            on:click={copy_commands}
          >
            {copy_result === "copied" ? "Copied" : "Copy Commands"}
          </button>
          <span class="sr-only" aria-live="polite"
            >{copy_result === "copied"
              ? "Copied"
              : copy_result === "refused"
                ? "Copy failed"
                : ""}</span
          >
        {/if}
      {/if}
    </div>
  </div>
</div>

<style>
  .tuner {
    container-type: inline-size;
  }

  .columns {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
  }

  .columns > :last-child {
    border-top-width: 1px;
  }

  /* What a page 1024px wide has left inside its padding and border. The
     Assistant panel narrows the page, so the window's width doesn't tell. */
  @container (min-width: 926px) {
    .columns {
      grid-template-columns: minmax(0, 5fr) minmax(0, 4fr);
    }

    .columns > :last-child {
      border-top-width: 0;
      border-left-width: 1px;
    }
  }
</style>
