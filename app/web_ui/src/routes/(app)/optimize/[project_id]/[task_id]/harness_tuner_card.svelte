<script lang="ts">
  import { onDestroy } from "svelte"
  import Output from "$lib/ui/output.svelte"
  import SettingsHeader from "$lib/ui/settings_header.svelte"
  import Warning from "$lib/ui/warning.svelte"
  import {
    create_run_config_dialog_link,
    experiment_lineage_link,
  } from "$lib/utils/link_builder"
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
    "https://github.com/Kiln-AI/Kiln/tree/main/app/harness-tuner#readme"
  const COPIED_MS = 2000

  type Step = {
    title: string
    text: string
    done: boolean
    /** Set when the step is missing. */
    action?: { label: string; href: string }
  }

  let run_config_step: Step
  $: run_config_step = {
    title: "Run Configuration",
    ...(readiness?.start_from
      ? {
          text: `Starts from ${readiness.start_from.name}, your ${readiness.start_from.is_default ? "default" : "newest"}.`,
          done: true,
        }
      : {
          text: "A config to start optimization from.",
          done: false,
          action: {
            label: "Create Config",
            href: create_run_config_dialog_link(project_id, task_id),
          },
        }),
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
        run_config_step,
        { title: "Create Eval", ...eval_steps[readiness.evals] },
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

<div class="flex flex-col gap-4">
  <SettingsHeader
    title="Kiln Harness Tuner"
    subtitle="Automatically optimize your agent."
    show_divider={false}
  />
  <div class="tuner">
    <div class="columns rounded-lg border">
      <div class="flex flex-col gap-6 p-6">
        <p class="text-sm text-gray-500">
          Tunes tools, prompts, skills, model and settings together. Checks each
          change against your evals.
        </p>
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

      <div class="flex flex-col gap-6 p-6">
        {#if !readiness}
          <div class="grow flex items-center justify-center">
            <div
              class="loading loading-spinner loading-lg"
              role="status"
              aria-label="Checking what's ready"
            ></div>
          </div>
        {:else}
          <div class="flex flex-col gap-4">
            <h3 class="text-base font-medium">{title}</h3>
            <ol class="flex flex-col gap-4">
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
                    <!-- As wide as the longest label, so that both are the
                         same size. -->
                    <a
                      class="btn btn-sm min-w-32 flex-none {step === missing[0]
                        ? 'btn-primary'
                        : ''}"
                      href={step.action.href}>{step.action.label}</a
                    >
                  {/if}
                </li>
              {/each}
            </ol>
          </div>
          {#if missing.length === 0}
            <div class="border-t"></div>
            <div class="flex grow flex-col gap-2">
              <h4 class="text-sm font-medium">Run in Your Terminal</h4>
              <Output raw_output={commands} hide_copy />
            </div>
            {#if copy_result === "refused"}
              <Warning
                warning_message="Your browser didn't allow the copy. Select the commands and copy them yourself."
              />
            {/if}
            <button
              type="button"
              class="btn btn-mid btn-primary w-full"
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
