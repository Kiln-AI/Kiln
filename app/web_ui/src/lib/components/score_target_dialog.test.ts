// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { cleanup, fireEvent, render, waitFor } from "@testing-library/svelte"
import type { Eval, EvalOutputScore } from "$lib/types"

const { mock_patch, load_scores } = vi.hoisted(() => ({
  mock_patch: vi.fn(),
  load_scores: vi.fn(),
}))

vi.mock("$lib/api_client", () => ({
  client: { PATCH: mock_patch },
  base_url: "http://localhost:8757",
}))
vi.mock("$lib/api/default_run_config_scores", () => ({
  load_default_run_config_scores: load_scores,
}))

const ScoreTargetDialog = (await import("./score_target_dialog.svelte")).default

const NOTICE =
  "This target was set by a newer version of Kiln, or is not valid."

function score(
  name: string,
  type: EvalOutputScore["type"],
  target: EvalOutputScore["target"] = null,
): EvalOutputScore {
  return { name, type, direction: "higher_is_better", target }
}

const PASS_RATE_72 = { type: "min_pass_rate", value: 0.72 }
const MEAN_4 = { type: "min_mean_score", value: 4 }

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () {
    this.setAttribute("open", "")
  }
  HTMLDialogElement.prototype.close = function () {
    this.removeAttribute("open")
  }
  load_scores.mockResolvedValue(null)
})

afterEach(() => {
  cleanup()
  vi.resetAllMocks()
})

async function open_dialog(
  output_scores: EvalOutputScore[],
  n_test_cases: number | null = 8,
) {
  const saved = vi.fn()
  const view = render(ScoreTargetDialog)
  view.component.$on("saved", (event: CustomEvent) => saved(event.detail))
  const show = (scores: EvalOutputScore[]) =>
    view.component.show(
      "p1",
      "t1",
      { id: "eval1", name: "Reply quality", output_scores: scores } as Eval,
      n_test_cases,
    )
  await show(output_scores)
  const button = (name: string) =>
    view.getByRole("button", { name, hidden: true }) as HTMLButtonElement
  return {
    ...view,
    saved,
    show,
    button,
    value: () => view.getByRole("textbox") as HTMLInputElement,
    slider: () => view.getByRole("slider") as HTMLInputElement,
    is_open: () => view.container.querySelector("dialog[open]") !== null,
  }
}

function sent_targets(): unknown {
  expect(mock_patch).toHaveBeenCalledTimes(1)
  const [path, { params, body }] = mock_patch.mock.calls[0]
  expect(path).toBe(
    "/api/projects/{project_id}/tasks/{task_id}/evals/{eval_id}",
  )
  expect(params.path).toEqual({
    project_id: "p1",
    task_id: "t1",
    eval_id: "eval1",
  })
  return body.output_score_targets
}

describe("ScoreTargetDialog with one score", () => {
  it.each([
    [score("Correct", "pass_fail", PASS_RATE_72), "Minimum pass rate", "72"],
    [
      score("Correct", "pass_fail_critical", PASS_RATE_72),
      "Minimum pass rate",
      "72",
    ],
    [score("Tone", "five_star", MEAN_4), "Minimum mean score", "4.0"],
  ])("shows the measure and value of %o", async (one, measure, value) => {
    const view = await open_dialog([one])
    expect(view.getByText("Reply quality")).toBeTruthy()
    expect(view.getByText(measure)).toBeTruthy()
    expect(view.value().value).toBe(value)
    expect(view.button("Save").disabled).toBe(true)
  })

  it("sets the value from a marker, the slider and the keyboard", async () => {
    const view = await open_dialog([score("Correct", "pass_fail")])
    expect(view.value().value).toBe("")
    expect(view.slider().getAttribute("aria-valuetext")).toBe("No target")
    expect(view.getByText(/^No target\. Drag the slider/)).toBeTruthy()

    await fireEvent.click(view.button("Almost always 95%"))
    expect(view.value().value).toBe("95")
    expect(view.button("Almost always 95%").getAttribute("aria-pressed")).toBe(
      "true",
    )
    expect(view.getByText("All 8 test-set cases must pass.")).toBeTruthy()

    await fireEvent.input(view.slider(), { target: { value: "72" } })
    expect(view.value().value).toBe("72")
    expect(view.slider().getAttribute("aria-valuetext")).toBe("72%")

    await fireEvent.input(view.value(), { target: { value: "50" } })
    expect(view.slider().value).toBe("50")
    expect(
      view.getByText("At least 4 of the 8 test-set cases must pass."),
    ).toBeTruthy()
    expect(view.button("Save").disabled).toBe(false)
  })

  it("saves the value that a stored one shows as, when its marker is clicked", async () => {
    mock_patch.mockResolvedValue({ data: { id: "eval1" } })
    const view = await open_dialog([
      score("Correct", "pass_fail", { type: "min_pass_rate", value: 0.995 }),
    ])
    expect(view.value().value).toBe("100")
    expect(view.button("Save").disabled).toBe(true)

    await fireEvent.click(view.button("Must pass 100%"))
    await fireEvent.click(view.button("Save"))
    expect(sent_targets()).toEqual({
      correct: { type: "min_pass_rate", value: 1 },
    })
  })

  it("explains a value it can't save, and tidies one it can", async () => {
    const view = await open_dialog([score("Tone", "five_star", MEAN_4)])

    await fireEvent.input(view.value(), { target: { value: "5.5" } })
    expect(
      view.getByText("Enter a number from 1.1 to 5.0, in steps of 0.1."),
    ).toBeTruthy()
    expect(view.value().getAttribute("aria-invalid")).toBe("true")
    expect(view.button("Save").disabled).toBe(true)
    await fireEvent.change(view.value())
    expect(view.value().value).toBe("5.5")

    await fireEvent.input(view.value(), { target: { value: "3" } })
    await fireEvent.change(view.value())
    expect(view.value().value).toBe("3.0")
    expect(view.button("Save").disabled).toBe(false)
  })

  it("has no helper line for a target without a test set", async () => {
    const view = await open_dialog(
      [score("Correct", "pass_fail", PASS_RATE_72)],
      null,
    )
    expect(view.queryByText(/test-set case/)).toBeNull()
  })

  it("removes the target", async () => {
    mock_patch.mockResolvedValue({ data: { id: "eval1" } })
    const view = await open_dialog([
      score("Correct", "pass_fail", PASS_RATE_72),
    ])

    await fireEvent.click(view.button("Remove target"))
    await waitFor(() => expect(document.activeElement).toBe(view.value()))
    expect(view.value().value).toBe("")
    expect(view.queryByText("Remove target")).toBeNull()

    await fireEvent.click(view.button("Save"))
    expect(sent_targets()).toEqual({ correct: null })
  })

  it("closes and passes on the updated eval when it's saved", async () => {
    const updated = { id: "eval1", name: "Reply quality" }
    mock_patch.mockResolvedValue({ data: updated })
    const view = await open_dialog([score("Correct", "pass_fail")])

    await fireEvent.click(view.button("Usually 80%"))
    await fireEvent.click(view.button("Save"))

    await waitFor(() => expect(view.saved).toHaveBeenCalledWith(updated))
    expect(sent_targets()).toEqual({
      correct: { type: "min_pass_rate", value: 0.8 },
    })
    expect(view.is_open()).toBe(false)
  })

  it("stays open with the edit when the save fails", async () => {
    mock_patch.mockResolvedValue({ error: { message: "The disk is full" } })
    const view = await open_dialog([score("Correct", "pass_fail")])

    await fireEvent.click(view.button("Usually 80%"))
    await fireEvent.click(view.button("Save"))

    await waitFor(() => expect(view.getByText(/The disk is full/)).toBeTruthy())
    expect(view.is_open()).toBe(true)
    expect(view.value().value).toBe("80")
    expect(view.button("Save").disabled).toBe(false)
    expect(view.saved).not.toHaveBeenCalled()
  })

  it.each(["Remove target", "Set a new target"])(
    "leaves a target it can't read alone until '%s'",
    async (action) => {
      const view = await open_dialog([
        score("Correct", "pass_fail", { type: "some_future_type", value: 3 }),
      ])
      expect(view.getByText(NOTICE)).toBeTruthy()
      expect(view.queryByRole("slider")).toBeNull()
      expect(view.button("Save").disabled).toBe(true)

      await fireEvent.click(view.button(action))
      expect(view.queryByText(NOTICE)).toBeNull()
      expect(view.value().value).toBe("")
      expect(view.button("Save").disabled).toBe(false)
    },
  )
})

describe("ScoreTargetDialog with several scores", () => {
  it("saves only the scores that changed", async () => {
    mock_patch.mockResolvedValue({ data: { id: "eval1" } })
    const view = await open_dialog([
      score("Correct", "pass_fail", PASS_RATE_72),
      score("Tone", "five_star", MEAN_4),
    ])
    expect(view.getByText("Correct: minimum pass rate")).toBeTruthy()
    expect(view.getByText("Tone: minimum mean score")).toBeTruthy()

    await fireEvent.click(view.button("3.0"))
    await fireEvent.click(view.button("Save"))
    expect(sent_targets()).toEqual({
      tone: { type: "min_mean_score", value: 3 },
    })
  })

  it("doesn't send a target it can't read", async () => {
    mock_patch.mockResolvedValue({ data: { id: "eval1" } })
    const view = await open_dialog([
      score("Correct", "pass_fail", { type: "some_future_type", value: 3 }),
      score("Tone", "five_star", MEAN_4),
    ])
    await fireEvent.click(view.button("Remove target for Tone"))
    await fireEvent.click(view.button("Save"))
    expect(sent_targets()).toEqual({ tone: null })
  })

  it("opens one of three or more at a time, and sums up the others", async () => {
    const view = await open_dialog([
      score("Correct", "pass_fail", PASS_RATE_72),
      score("Tone", "five_star"),
      score("Safe", "pass_fail", { type: "some_future_type" }),
      {
        ...score("Length", "five_star"),
        direction: "informational",
      },
    ])
    const toggles = () =>
      view.getAllByRole("checkbox", { hidden: true }) as HTMLInputElement[]
    expect(toggles().map((toggle) => toggle.checked)).toEqual([
      true,
      false,
      false,
    ])
    expect(view.getByText("Tone: None")).toBeTruthy()
    expect(view.getByText("Safe: Can't be read")).toBeTruthy()

    await fireEvent.click(toggles()[1])
    expect(toggles().map((toggle) => toggle.checked)).toEqual([
      false,
      true,
      false,
    ])
    expect(view.getByText("Correct: Minimum pass rate 72%")).toBeTruthy()

    const [, tone_value] = view.getAllByRole("textbox", { hidden: true })
    await fireEvent.input(tone_value, { target: { value: "9" } })
    await fireEvent.click(toggles()[1])
    expect(toggles().some((toggle) => toggle.checked)).toBe(false)
    expect(view.getByText("Tone: Not a valid target")).toBeTruthy()
    expect(view.button("Save").disabled).toBe(true)
  })
})

describe("the default run config's mark", () => {
  const ONE_SCORE = [score("Correct", "pass_fail", PASS_RATE_72)]

  it("shows its score", async () => {
    load_scores.mockResolvedValue({
      run_config_name: "First agent",
      scores: { correct: 0.625 },
    })
    const view = await open_dialog(ONE_SCORE)
    expect(load_scores).toHaveBeenCalledWith("p1", "t1", "eval1")
    expect(view.getByText("First agent")).toBeTruthy()
    expect(view.getByText("(default) 63%")).toBeTruthy()
    expect(view.getByTestId("score-mark")).toBeTruthy()
  })

  it("isn't there without a complete result for the score", async () => {
    load_scores.mockResolvedValue({
      run_config_name: "First agent",
      scores: { tone: 4 },
    })
    const view = await open_dialog(ONE_SCORE)
    expect(view.queryByTestId("score-mark")).toBeNull()
  })

  it("is only left out when it fails to load", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {})
    load_scores.mockRejectedValue(new Error("Offline"))
    const view = await open_dialog(ONE_SCORE)
    expect(warn).toHaveBeenCalled()
    expect(view.queryByTestId("score-mark")).toBeNull()
    expect(view.queryByText(/Offline/)).toBeNull()
    expect(view.value().value).toBe("72")
  })

  it("doesn't hold up the dialog, or come from an earlier opening", async () => {
    let resolve_first: (value: unknown) => void = () => {}
    load_scores.mockReturnValueOnce(
      new Promise((resolve) => (resolve_first = resolve)),
    )
    const view = render(ScoreTargetDialog)
    const show = () =>
      view.component.show(
        "p1",
        "t1",
        {
          id: "eval1",
          name: "Reply quality",
          output_scores: ONE_SCORE,
        } as Eval,
        8,
      )
    const first = show()
    await waitFor(() =>
      expect((view.getByRole("textbox") as HTMLInputElement).value).toBe("72"),
    )
    await show()
    resolve_first({ run_config_name: "Stale", scores: { correct: 0.1 } })
    await first
    expect(view.queryByText("Stale")).toBeNull()
  })
})
