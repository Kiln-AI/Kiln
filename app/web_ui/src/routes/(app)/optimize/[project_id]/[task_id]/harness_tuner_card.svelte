<script lang="ts">
  import { onDestroy } from "svelte"
  import Output from "$lib/ui/output.svelte"
  import SettingsHeader from "$lib/ui/settings_header.svelte"
  import Warning from "$lib/ui/warning.svelte"
  import {
    create_run_config_dialog_link,
    eval_judges_link,
    experiment_lineage_link,
  } from "$lib/utils/link_builder"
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
  // One size for every button here, wide enough for the longest label.
  const BUTTON = "btn btn-sm w-40 flex-none"

  type Step = {
    title: string
    text: string
    done: boolean
    /** Set when the step is missing. */
    action?: { label: string; href: string }
  }

  let run_config_step: Step
  $: run_config_step = {
    title: "Run Config",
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

  let eval_steps: Record<EvalStep, Omit<Step, "title">>
  $: eval_steps = {
    ready: { text: "Uses the active evals of this task.", done: true },
    no_active_eval: {
      text: "Tells the tuner what good looks like.",
      done: false,
      action: {
        label: "Create Eval",
        href: `/specs/${project_id}/${task_id}/select_template`,
      },
    },
    no_judge: {
      text: "None of your evals has a default judge.",
      done: false,
      action: readiness?.needs_judge
        ? {
            label: "Select Judge",
            href: eval_judges_link(project_id, task_id, readiness.needs_judge),
          }
        : undefined,
    },
    unknown: {
      text: "Kiln couldn't check your evals. Harness Tuner checks them when it starts.",
      done: false,
    },
  }

  let steps: Step[]
  $: steps = readiness
    ? [run_config_step, { title: "Eval", ...eval_steps[readiness.evals] }]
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
  <SettingsHeader title="Kiln Harness Tuner" show_divider={false}>
    <svelte:fragment slot="subtitle">
      Automatically optimizes your agent's tools, prompt, skills, model, and
      settings.
      <a class="link" href={DOCS_URL} target="_blank">Docs</a>
    </svelte:fragment>
  </SettingsHeader>
  <div class="divide-y rounded-lg border">
    <div class="flex flex-col gap-4 p-6">
      {#if !readiness}
        <div class="flex justify-center">
          <div
            class="loading loading-spinner loading-lg"
            role="status"
            aria-label="Checking what's ready"
          ></div>
        </div>
      {:else}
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
                <a
                  class="{BUTTON} {step === missing[0] ? 'btn-primary' : ''}"
                  href={step.action.href}>{step.action.label}</a
                >
              {/if}
            </li>
          {/each}
        </ol>
      {/if}
    </div>

    {#if readiness && missing.length === 0}
      <div class="flex flex-col gap-4 p-6">
        <h3 class="text-base font-medium">Run in Your Terminal</h3>
        <div class="flex flex-wrap items-center gap-4">
          <div class="min-w-64 flex-1">
            <Output raw_output={commands} hide_copy />
          </div>
          <button
            type="button"
            class="{BUTTON} btn-primary"
            on:click={copy_commands}
            >{copy_result === "copied" ? "Copied" : "Copy Commands"}</button
          >
          <span class="sr-only" aria-live="polite"
            >{copy_result === "copied"
              ? "Copied"
              : copy_result === "refused"
                ? "Copy failed"
                : ""}</span
          >
        </div>
        {#if copy_result === "refused"}
          <Warning
            warning_message="Your browser didn't allow the copy. Select the commands and copy them yourself."
          />
        {/if}
      </div>
    {/if}

    {#if has_evolution}
      <div class="flex flex-wrap items-center gap-4 p-6">
        <div class="min-w-64 flex-1">
          <h3 class="text-base font-medium">Experiment Evolution</h3>
          <p class="mt-0.5 text-sm text-gray-500">
            Visualize how Harness Tuner experimented and optimized.
          </p>
        </div>
        <a class={BUTTON} href={experiment_lineage_link(project_id, task_id)}
          >Open Evolution</a
        >
      </div>
    {/if}
  </div>
</div>
