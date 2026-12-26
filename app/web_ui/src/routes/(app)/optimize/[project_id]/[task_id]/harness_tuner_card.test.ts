// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/svelte"
import { tick } from "svelte"
import { get } from "svelte/store"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { ui_state } from "$lib/stores"
import type { TunerReadiness } from "./tuner_readiness"

const { mock_goto } = vi.hoisted(() => ({ mock_goto: vi.fn() }))
vi.mock("$app/navigation", () => ({ goto: mock_goto }))

const HarnessTunerCard = (await import("./harness_tuner_card.svelte")).default

const COMMANDS =
  "uv tool install harness-tuner\n" +
  "harness-tuner --project-id p1 --task-id t1"
const V12 = { name: "v12", is_default: true }
const READY: TunerReadiness = { start_from: V12, evals: "ready" }

const write_text = vi.fn()

function set_clipboard(clipboard: unknown) {
  Object.defineProperty(navigator, "clipboard", {
    value: clipboard,
    configurable: true,
  })
}

beforeEach(() => {
  write_text.mockReset()
  mock_goto.mockReset()
  set_clipboard({ writeText: write_text })
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
})

function render_card(
  readiness: TunerReadiness | null = READY,
  has_evolution = false,
) {
  return render(HarnessTunerCard, {
    props: { project_id: "p1", task_id: "t1", readiness, has_evolution },
  })
}

/** A step's mark, its text, and its button. Only a link has a place it goes. */
function step(index: number) {
  const item = screen.getAllByRole("listitem")[index]
  const button =
    within(item).queryByRole("link") ?? within(item).queryByRole("button")
  const is_done = within(item).queryByRole("img", { name: "Done" }) !== null
  return {
    mark: is_done ? "done" : item.firstElementChild?.textContent?.trim(),
    text: item.querySelector(".text-gray-500.break-words")?.textContent,
    button: button && [
      button.textContent,
      button.getAttribute("href"),
      button.classList.contains("btn-primary") ? "blue" : "grey",
    ],
  }
}

const RUN_CONFIG_MISSING = {
  mark: "1",
  text: "Run your task once, then save the setup.",
  button: ["Run Task", null, "blue"],
}
const EVAL_DONE = {
  mark: "done",
  text: "Uses the active evals of this task.",
  button: null,
}
const EVAL_UNKNOWN = {
  mark: "2",
  text: "Kiln couldn't check your evals. Harness Tuner checks them when it starts.",
  button: null,
}

const heading = () => screen.getByRole("heading", { level: 3 }).textContent
const copy_button = () =>
  screen.queryByRole("button", { name: /^(Copy Commands|Copied)$/ })
const commands = () => document.querySelector("pre")?.textContent

function expect_commands() {
  expect(heading()).toBe("Ready to Tune")
  expect(commands()).toBe(COMMANDS)
  expect(copy_button()).toBeTruthy()
}

function expect_steps_left(title: string) {
  expect(heading()).toBe(title)
  expect(
    screen.getByText("Then you'll get a command to start tuning this task."),
  ).toBeTruthy()
  expect(commands()).toBeUndefined()
  expect(copy_button()).toBeNull()
}

describe("HarnessTunerCard", () => {
  it("shows the commands for a task that's ready", () => {
    render_card()
    expect_commands()
    expect(step(0)).toEqual({
      mark: "done",
      text: "Starts from v12, your default.",
      button: null,
    })
    expect(step(1)).toEqual(EVAL_DONE)
  })

  it("says when it starts from the newest run config", () => {
    render_card({ ...READY, start_from: { name: "v13", is_default: false } })
    expect(step(0).text).toBe("Starts from v13, your newest.")
  })

  it("asks for a run config first, and then for an eval", () => {
    render_card({ start_from: null, evals: "no_active_eval" })
    expect_steps_left("Two Steps Before You Can Tune")
    expect(step(0)).toEqual(RUN_CONFIG_MISSING)
    expect(step(1)).toEqual({
      mark: "2",
      text: "Tells the tuner what good looks like.",
      button: ["Create Eval", "/specs/p1/t1/select_template", "grey"],
    })
  })

  it("asks only for a run config when there's an eval", () => {
    render_card({ start_from: null, evals: "ready" })
    expect_steps_left("One Step Before You Can Tune")
    expect(step(0)).toEqual(RUN_CONFIG_MISSING)
    expect(step(1)).toEqual(EVAL_DONE)
  })

  it("asks only for an eval when there's a run config", () => {
    render_card({ start_from: V12, evals: "no_active_eval" })
    expect_steps_left("One Step Before You Can Tune")
    expect(step(0).mark).toBe("done")
    expect(step(1).button).toEqual([
      "Create Eval",
      "/specs/p1/t1/select_template",
      "blue",
    ])
  })

  it("asks for a default judge when no active eval has one", () => {
    render_card({ start_from: V12, evals: "no_judge" })
    expect_steps_left("One Step Before You Can Tune")
    expect(step(1)).toEqual({
      mark: "2",
      text: "None of your evals has a default judge.",
      button: ["Open Evals", "/specs/p1/t1", "blue"],
    })
  })

  it("shows the commands when the evals couldn't be checked", () => {
    render_card({ start_from: V12, evals: "unknown" })
    expect_commands()
    expect(step(1)).toEqual(EVAL_UNKNOWN)
  })

  it("still asks for a run config when the evals couldn't be checked", () => {
    render_card({ start_from: null, evals: "unknown" })
    expect_steps_left("One Step Before You Can Tune")
    expect(step(0)).toEqual(RUN_CONFIG_MISSING)
    expect(step(1)).toEqual(EVAL_UNKNOWN)
  })

  it("shows a spinner in place of the steps while the evals load", () => {
    render_card(null)
    expect(screen.getByRole("status")).toBeTruthy()
    expect(screen.queryByRole("heading", { level: 3 })).toBeNull()
    expect(screen.queryAllByRole("listitem")).toEqual([])
    expect(
      screen.getByRole("heading", { name: "Kiln Harness Tuner" }),
    ).toBeTruthy()
    expect(screen.getByRole("link", { name: "Docs & Demo" })).toBeTruthy()
  })

  it("opens the docs in a new window", () => {
    render_card()
    const docs = screen.getByRole("link", { name: "Docs & Demo" })
    expect(docs.getAttribute("href")).toBe(
      "https://github.com/Kiln-AI/Kiln/blob/main/app/harness-tuner/README.md",
    )
    expect(docs.getAttribute("target")).toBe("_blank")
  })

  it("links to Experiment Evolution only when it has something to show", async () => {
    const { rerender } = render_card(READY, false)
    const link = () =>
      screen.queryByRole("link", { name: "View Experiment Evolution" })
    expect(link()).toBeNull()

    rerender({ has_evolution: true })
    await tick()
    expect(link()?.getAttribute("href")).toBe(
      "/optimize/p1/t1/experiment_evolution",
    )
  })
})

describe("Run Task", () => {
  async function click_run_task(selected: {
    current_project_id: string
    current_task_id: string
  }) {
    ui_state.set({ ...selected, selected_model: "openai/gpt" })
    render_card({ start_from: null, evals: "ready" })
    expect(get(ui_state)).toEqual({ ...selected, selected_model: "openai/gpt" })

    let selected_on_arrival
    mock_goto.mockImplementation(() => (selected_on_arrival = get(ui_state)))
    await fireEvent.click(screen.getByRole("button", { name: "Run Task" }))
    expect(mock_goto.mock.calls).toEqual([["/run"]])
    return selected_on_arrival
  }

  it.each([
    ["another task", "p1", "t2"],
    ["a task of another project", "p2", "t2"],
    ["this page's task", "p1", "t1"],
  ])(
    "opens Run on this page's task when %s is selected",
    async (_, current_project_id, current_task_id) => {
      expect(
        await click_run_task({ current_project_id, current_task_id }),
      ).toEqual({
        current_project_id: "p1",
        current_task_id: "t1",
        selected_model: "openai/gpt",
      })
    },
  )
})

describe("Copy Commands", () => {
  const label = () => copy_button()?.textContent?.trim()
  const refusal = () => screen.queryByText(/didn't allow the copy/)
  const announced = () =>
    copy_button()?.parentElement?.querySelector(":scope > [aria-live=polite]")
      ?.textContent

  async function click_copy() {
    await fireEvent.click(copy_button()!)
    await vi.advanceTimersByTimeAsync(0)
  }

  beforeEach(() => {
    vi.useFakeTimers()
    render_card()
  })

  it("copies both lines, and says so for two seconds", async () => {
    write_text.mockResolvedValue(undefined)
    await click_copy()
    expect(write_text.mock.calls).toEqual([[COMMANDS]])
    expect(label()).toBe("Copied")
    expect(announced()).toBe("Copied")

    await vi.advanceTimersByTimeAsync(1999)
    expect(label()).toBe("Copied")
    await vi.advanceTimersByTimeAsync(1)
    expect(label()).toBe("Copy Commands")
    expect(announced()).toBe("")
  })

  it("starts the two seconds again after another click", async () => {
    write_text.mockResolvedValue(undefined)
    await click_copy()
    await vi.advanceTimersByTimeAsync(1500)
    await click_copy()
    await vi.advanceTimersByTimeAsync(1500)
    expect(label()).toBe("Copied")
  })

  it("says when the browser refuses, until a copy works", async () => {
    write_text.mockRejectedValueOnce(new Error("Write permission denied."))
    await click_copy()
    expect(refusal()).toBeTruthy()
    expect(label()).toBe("Copy Commands")
    expect(announced()).toBe("Copy failed")

    write_text.mockResolvedValue(undefined)
    await click_copy()
    expect(refusal()).toBeNull()
    expect(label()).toBe("Copied")
  })

  it("says so when the browser has no clipboard", async () => {
    set_clipboard(undefined)
    await click_copy()
    expect(refusal()).toBeTruthy()
  })
})
