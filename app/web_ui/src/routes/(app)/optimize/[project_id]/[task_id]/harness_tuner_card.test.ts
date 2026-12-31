// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/svelte"
import { tick } from "svelte"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import HarnessTunerCard from "./harness_tuner_card.svelte"
import type { TunerReadiness } from "./tuner_readiness"

const COMMANDS =
  "uv tool install harness-tuner\n" +
  "harness-tuner --project-id p1 --task-id t1"
const V12 = { name: "v12", is_default: true }
const READY: TunerReadiness = {
  start_from: V12,
  evals: "ready",
  needs_judge: null,
}
const NO_JUDGE: TunerReadiness = {
  start_from: V12,
  evals: "no_judge",
  needs_judge: { eval_id: "e1", spec_id: "s1", template: null },
}

const write_text = vi.fn()

function set_clipboard(clipboard: unknown) {
  Object.defineProperty(navigator, "clipboard", {
    value: clipboard,
    configurable: true,
  })
}

beforeEach(() => {
  write_text.mockReset()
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

/** A step's mark, title and text, and its button's label, target and color. */
function step(index: number) {
  const item = screen.getAllByRole("listitem")[index]
  const button = within(item).queryByRole("link")
  const is_done = within(item).queryByRole("img", { name: "Done" }) !== null
  return {
    mark: is_done ? "done" : item.firstElementChild?.textContent?.trim(),
    title: item.querySelector(".font-medium")?.textContent,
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
  title: "Run Config",
  text: "A config to start optimization from.",
  button: ["Create Config", "/run_configs/p1/t1#create", "blue"],
}
const EVAL_DONE = {
  mark: "done",
  title: "Eval",
  text: "Uses the active evals of this task.",
  button: null,
}
const EVAL_UNKNOWN = {
  mark: "2",
  title: "Eval",
  text: "Kiln couldn't check your evals. Harness Tuner checks them when it starts.",
  button: null,
}

/** The titles of the sections that show, from top to bottom. */
const sections = () =>
  screen
    .queryAllByRole("heading", { level: 3 })
    .map(({ textContent }) => textContent)
const copy_button = () =>
  screen.queryByRole("button", { name: /^(Copy Commands|Copied)$/ })
const commands = () => document.querySelector("pre")?.textContent

function expect_commands() {
  expect(sections()).toEqual(["Ready to Tune", "Run in Your Terminal"])
  expect(commands()).toBe(COMMANDS)
  expect(copy_button()).toBeTruthy()
}

function expect_steps_left(title: string) {
  expect(sections()).toEqual([title])
  expect(commands()).toBeUndefined()
  expect(copy_button()).toBeNull()
}

describe("HarnessTunerCard", () => {
  it("shows the commands for a task that's ready", () => {
    render_card()
    expect_commands()
    expect(step(0)).toEqual({
      mark: "done",
      title: "Run Config",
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
    render_card({ ...READY, start_from: null, evals: "no_active_eval" })
    expect_steps_left("Two Steps Before You Can Tune")
    expect(step(0)).toEqual(RUN_CONFIG_MISSING)
    expect(step(1)).toEqual({
      mark: "2",
      title: "Eval",
      text: "Tells the tuner what good looks like.",
      button: ["Create Eval", "/specs/p1/t1/select_template", "grey"],
    })
  })

  it("asks only for a run config when there's an eval", () => {
    render_card({ ...READY, start_from: null })
    expect_steps_left("One Step Before You Can Tune")
    expect(step(0)).toEqual(RUN_CONFIG_MISSING)
    expect(step(1)).toEqual(EVAL_DONE)
  })

  it("asks only for an eval when there's a run config", () => {
    render_card({ ...READY, evals: "no_active_eval" })
    expect_steps_left("One Step Before You Can Tune")
    expect(step(0).mark).toBe("done")
    expect(step(1).button).toEqual([
      "Create Eval",
      "/specs/p1/t1/select_template",
      "blue",
    ])
  })

  it("asks for a default judge when no active eval has one", () => {
    render_card(NO_JUDGE)
    expect_steps_left("One Step Before You Can Tune")
    expect(step(1)).toEqual({
      mark: "2",
      title: "Eval",
      text: "None of your evals has a default judge.",
      button: ["Select Judge", "/specs/p1/t1/s1/e1/eval_configs", "blue"],
    })
  })

  it("opens the judges of an eval without a spec, too", () => {
    render_card({
      ...NO_JUDGE,
      needs_judge: { eval_id: "e1", spec_id: null, template: null },
    })
    expect(step(1).button?.[1]).toBe("/specs/p1/t1/legacy/e1/eval_configs")
  })

  it("shows the commands when the evals couldn't be checked", () => {
    render_card({ ...READY, evals: "unknown" })
    expect_commands()
    expect(step(1)).toEqual(EVAL_UNKNOWN)
  })

  it("still asks for a run config when the evals couldn't be checked", () => {
    render_card({ ...READY, start_from: null, evals: "unknown" })
    expect_steps_left("One Step Before You Can Tune")
    expect(step(0)).toEqual(RUN_CONFIG_MISSING)
    expect(step(1)).toEqual(EVAL_UNKNOWN)
  })

  it("shows a spinner in place of the steps while the evals load", () => {
    render_card(null)
    expect(screen.getByRole("status")).toBeTruthy()
    expect(sections()).toEqual([])
    expect(screen.queryAllByRole("listitem")).toEqual([])
    expect(
      screen.getByRole("heading", { name: "Kiln Harness Tuner" }),
    ).toBeTruthy()
    expect(screen.getByRole("link", { name: "Docs" })).toBeTruthy()
  })

  it("opens the docs in a new window", () => {
    render_card()
    const docs = screen.getByRole("link", { name: "Docs" })
    expect(docs.getAttribute("href")).toBe(
      "https://github.com/Kiln-AI/Kiln/tree/main/app/harness-tuner#readme",
    )
    expect(docs.getAttribute("target")).toBe("_blank")
  })

  it.each<[string, TunerReadiness | null, string[]]>([
    ["it's ready", READY, ["Ready to Tune", "Run in Your Terminal"]],
    ["a step is missing", NO_JUDGE, ["One Step Before You Can Tune"]],
    ["the evals load", null, []],
  ])(
    "ends with Experiment Evolution when %s, if it has something to show",
    async (_, readiness, others) => {
      const { rerender } = render_card(readiness, false)
      const link = () => screen.queryByRole("link", { name: "Open Evolution" })
      expect(sections()).toEqual(others)
      expect(link()).toBeNull()

      rerender({ has_evolution: true })
      await tick()
      expect(sections()).toEqual([...others, "Experiment Evolution"])
      expect(link()?.getAttribute("href")).toBe(
        "/optimize/p1/t1/experiment_evolution",
      )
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
